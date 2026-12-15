"""Site repo pipeline: python -m pytest test_site_repo.py -q
No network. GitHub, GitLab and Vercel are in-memory fakes; the client's live site is served from whatever commit
the fake host has in production, so a bad deploy really breaks the fake site and a rollback really fixes it."""

import hashlib
import html
import json
import re
from urllib.parse import unquote, urlsplit

import growth_routes as g
import httpx
import pytest
import server
import site_repo as sr
import sve_routes
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sve.net import Fetcher

H = {"X-Company": "co1", "X-Project": "p1"}
KEY = "co1::p1"
SITE = "https://acme.test"
OLD_POST = '---\ntitle: "Old post"\ndescription: "x"\npubDate: 2024-01-02\ntags: ["a"]\nheroImage: "/a.jpg"\nauthor: "Team Acme"\n---\n\nBody\n'
START = {"package.json": "{}", "src/pages/index.astro": "<h1>Home</h1>", "src/content/blog/2024-old-post.md": OLD_POST,
         ".github/workflows/ci.yml": "on: pull_request"}
DRAFT = {"title": "How to pick tiles & grout", "slug": "pick-tiles", "markdown": "Answer first.\n\n## Why\n\nText {x} <y>.",
         "meta_description": "A guide", "tags": ["tiles"], "faq": [{"q": "Is it hard?", "a": "No."}], "excerpt": "", "cover": "", "cover_alt": "",
         "meta_title": "Pick tiles"}


def _sha(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()


def _resp(method, url, code=200, j=None, text=None):
    req = httpx.Request(method, url)
    return httpx.Response(code, text=text, request=req) if text is not None else httpx.Response(code, json=j if j is not None else {}, request=req)


class FakeGitHub:
    def __init__(self):
        self.trees, self.commits, self.refs, self.pulls, self.comments, self.calls = {}, {}, {}, {}, [], []
        self.push, self.check_state, self.merge_code, self.preview = True, "success", 200, None
        t = self._tree(dict(START))
        self.refs["main"] = self._commit(t, [])

    def _tree(self, files):
        s = _sha(files)
        self.trees[s] = files
        return s

    def _commit(self, tree, parents):
        s = _sha([tree, parents, len(self.commits)])
        self.commits[s] = {"tree": tree, "parents": parents}
        return s

    def files(self, ref="main"):
        return self.trees[self.commits[self.refs.get(ref, ref)]["tree"]]

    def push_main(self, path, content):  # someone else changes main
        f = dict(self.files())
        f[path] = content
        self.refs["main"] = self._commit(self._tree(f), [self.refs["main"]])

    def handle(self, method, url, headers=None, json=None, params=None, **kw):
        p = unquote(urlsplit(url).path).removeprefix("/repos/acme/site")
        self.calls.append((method, p))
        if p == "" and method == "GET":
            return _resp(method, url, 200, {"default_branch": "main", "permissions": {"push": self.push}, "html_url": "https://github.com/acme/site"})
        if m := re.fullmatch(r"/git/ref/heads/(.+)", p):
            return _resp(method, url, 200, {"object": {"sha": self.refs[m[1]]}}) if m[1] in self.refs else _resp(method, url, 404)
        if m := re.fullmatch(r"/contents/(.+)", p):
            files = self.files((params or {}).get("ref", "main"))
            if "raw" in (headers or {}).get("Accept", ""):
                return _resp(method, url, 200, text=files[m[1]]) if m[1] in files else _resp(method, url, 404)
            names = [k[len(m[1]) + 1:] for k in files if k.startswith(m[1] + "/") and "/" not in k[len(m[1]) + 1:]]
            return _resp(method, url, 200, [{"name": n, "type": "file"} for n in names]) if names else _resp(method, url, 404)
        if m := re.fullmatch(r"/git/commits/(\w+)", p):
            return _resp(method, url, 200, {"tree": {"sha": self.commits[m[1]]["tree"]}})
        if p == "/git/trees":
            f = dict(self.trees[json["base_tree"]])
            for e in json["tree"]:
                if "content" in e:
                    f[e["path"]] = e["content"]
                else:
                    f.pop(e["path"])
            return _resp(method, url, 201, {"sha": self._tree(f)})
        if p == "/git/commits":
            return _resp(method, url, 201, {"sha": self._commit(json["tree"], json["parents"])})
        if p == "/git/refs":
            b = json["ref"].removeprefix("refs/heads/")
            if b in self.refs:
                return _resp(method, url, 422, {"message": "Reference already exists"})
            self.refs[b] = json["sha"]
            return _resp(method, url, 201, {})
        if m := re.fullmatch(r"/git/refs/heads/(.+)", p):
            if method == "DELETE":
                return _resp(method, url, 204 if self.refs.pop(m[1], None) else 422)
            self.refs[m[1]] = json["sha"]
            return _resp(method, url, 200, {})
        if p == "/pulls" and method == "GET":
            b = params["head"].split(":", 1)[1]
            return _resp(method, url, 200, [self._pr(n) for n, pr in self.pulls.items() if pr["head"] == b and pr["state"] == "open"])
        if p == "/pulls":
            n = len(self.pulls) + 1
            self.pulls[n] = {"head": json["head"], "base": json["base"], "state": "open", "merged": False, "merge_sha": None, "title": json["title"]}
            return _resp(method, url, 201, self._pr(n))
        if m := re.fullmatch(r"/pulls/(\d+)", p):
            if method == "PATCH":
                self.pulls[int(m[1])]["state"] = json["state"]
            return _resp(method, url, 200, self._pr(int(m[1])))
        if m := re.fullmatch(r"/pulls/(\d+)/merge", p):
            pr = self.pulls[int(m[1])]
            if self.merge_code != 200:
                return _resp(method, url, self.merge_code, {"message": "Required status check or review missing"})
            head = self.refs[pr["head"]]
            assert json["sha"] == head, "merge must be pinned to the head that passed checks"
            parent = self.commits[head]["parents"][0]
            ours, base, cur = self.trees[self.commits[head]["tree"]], self.trees[self.commits[parent]["tree"]], dict(self.files(pr["base"]))
            for k in set(ours) | set(base):
                if ours.get(k) != base.get(k):
                    if k in ours:
                        cur[k] = ours[k]
                    else:
                        cur.pop(k, None)
            sha = self._commit(self._tree(cur), [self.refs[pr["base"]]])
            self.refs[pr["base"]] = sha
            pr.update(state="closed", merged=True, merge_sha=sha)
            return _resp(method, url, 200, {"sha": sha, "merged": True})
        if m := re.fullmatch(r"/commits/(\w+)/check-runs", p):
            st = self.check_state
            runs = [] if st == "none" else [{"name": "build", "status": "in_progress" if st == "pending" else "completed",
                                              "conclusion": None if st == "pending" else st}]
            return _resp(method, url, 200, {"check_runs": runs})
        if re.fullmatch(r"/commits/(\w+)/status", p):
            return _resp(method, url, 200, {"statuses": []})
        if p == "/deployments":
            return _resp(method, url, 200, [{"id": 9, "environment": "Preview"}] if self.preview else [])
        if p == "/deployments/9/statuses":
            return _resp(method, url, 200, [{"state": "success", "environment_url": self.preview}])
        if m := re.fullmatch(r"/issues/(\d+)/comments", p):
            self.comments.append((int(m[1]), json["body"]))
            return _resp(method, url, 201, {})
        raise AssertionError(f"unexpected GitHub call {method} {p}")

    def _pr(self, n):
        pr = self.pulls[n]
        return {"number": n, "html_url": f"https://github.com/acme/site/pull/{n}", "state": pr["state"], "merged": pr["merged"],
                "merge_commit_sha": pr["merge_sha"], "head": {"sha": self.refs.get(pr["head"], "")}}


class FakeVercel:
    """Production deploys follow main; a rollback pins the live deploy (as Vercel does)."""

    def __init__(self, gh):
        self.gh, self.deploys, self.next_state, self.pinned, self.rollbacks = gh, [], "READY", None, []
        self._sync()

    def _sync(self):
        sha = self.gh.refs["main"]
        if not any(d["sha"] == sha for d in self.deploys):
            self.deploys.insert(0, {"uid": f"dpl_{len(self.deploys)}", "sha": sha, "state": self.next_state})

    def live_sha(self):
        self._sync()
        if self.pinned:
            return next(d["sha"] for d in self.deploys if d["uid"] == self.pinned)
        return next(d["sha"] for d in self.deploys if d["state"] == "READY")

    def handle(self, method, url, params=None, **kw):
        p = urlsplit(url).path
        self._sync()
        if p == "/v6/deployments":
            assert params["projectId"] == "prj_1" and params["target"] == "production"
            return _resp(method, url, 200, {"deployments": [{"uid": d["uid"], "state": d["state"], "meta": {"githubCommitSha": d["sha"]}} for d in self.deploys]})
        if m := re.fullmatch(r"/v1/projects/prj_1/rollback/(\w+)", p):
            self.rollbacks.append(m[1])
            self.pinned = m[1]
            return _resp(method, url, 201, {})
        raise AssertionError(f"unexpected Vercel call {method} {p}")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(server, "env_keys", lambda: {})
    monkeypatch.setattr(sve_routes, "STATE_FILE", tmp_path / "workspace_state.json")
    monkeypatch.setattr(g, "STATE_FILE", tmp_path / "growth.json")
    clock = {"t": 1_800_000_000.0}
    monkeypatch.setattr(sr, "_clock", lambda: clock["t"])
    gh = FakeGitHub()
    vc = FakeVercel(gh)
    site = {"host": "vercel"}

    def live_files():
        return gh.files(vc.live_sha() if site["host"] == "vercel" else "main")

    def page(request):
        f, path = live_files(), request.url.path
        if path == "/":
            return httpx.Response(500 if "BROKEN" in f["src/pages/index.astro"] else 200, text=f["src/pages/index.astro"])
        if path in ("/robots.txt", "/about"):
            return httpx.Response(200, text="ok")
        if path == "/sitemap.xml":
            return httpx.Response(200, text=f"<urlset><url><loc>{SITE}/about</loc></url></urlset>")
        if (m := re.fullmatch(r"/blog/([\w-]+)", path)) and (src := f.get(f"src/content/blog/{m[1]}.md")):
            return httpx.Response(200, text="<h1>" + html.escape(json.loads(re.search(r"^title: (.*)$", src, re.M)[1])) + "</h1>")
        return httpx.Response(404, text="nope")

    monkeypatch.setattr(g, "_fetcher", lambda: Fetcher(g.UA, resolver=lambda h, p: ["93.184.216.34"], transport=httpx.MockTransport(page)))
    extra = {}

    def request(method, url, **kw):
        host = urlsplit(url).hostname
        if host == "api.github.com":
            return gh.handle(method, url, **kw)
        if host == "api.vercel.com":
            return vc.handle(method, url, **kw)
        if host in extra:
            return extra[host](method, url, **kw)
        raise AssertionError(f"unexpected call to {url}")

    monkeypatch.setattr(httpx, "request", request)
    c = TestClient(server.app)

    def tick(n=1, dt=20):
        for _ in range(n):
            clock["t"] += dt
            sr.tick_all()

    return type("Env", (), {"c": c, "gh": gh, "vc": vc, "site": site, "clock": clock, "tick": staticmethod(tick), "extra": extra})


def connect(e, **over):
    body = {"provider": "github", "repo": "acme/site", "token": "ghp_secret", "site_url": SITE, "host": "vercel",
            "host_project": "prj_1", "host_token": "vc_secret", **over}
    r = e.c.post("/api/site-repo/connect", headers=H, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def change(e, cid):
    return sr._sr(g._read(KEY))["changes"][cid]


def publish(e, mode="publish", **d):
    r = e.c.post("/api/blog-engine/publish", headers=H, json={"destination": "repo", "mode": mode, "draft": {**DRAFT, **d}, "identity": {"name": "Acme"}})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- unit: guards and file shaping


def test_paths_and_edits_are_guarded():
    for bad in ("../x", "/etc/passwd", "a//b", ".github/workflows/ci.yml", ".gitlab-ci.yml", ".env", "config/.env.production",
                "certs/site.key", "a\\b", ".git/config", "C:/x", "docs/CODEOWNERS"):
        with pytest.raises(HTTPException):
            sr.check_path(bad)
    assert sr.check_path("src/pages/index.astro") == "src/pages/index.astro"
    files = {"a.txt": "one two one", "b.txt": "x"}
    read = files.get
    with pytest.raises(Exception, match="exactly once"):
        sr.apply_edits(read, [{"path": "a.txt", "find": "one", "replace": "1"}])
    with pytest.raises(Exception, match="does not exist"):
        sr.apply_edits(read, [{"path": "zz.txt", "delete": True}])
    with pytest.raises(Exception, match="Nothing would change"):
        sr.apply_edits(read, [{"path": "b.txt", "content": "x"}])
    with pytest.raises(Exception, match="twice"):
        sr.apply_edits(read, [{"path": "b.txt", "content": "y"}, {"path": "b.txt", "content": "z"}])
    out = sr.apply_edits(read, [{"path": "a.txt", "find": "two", "replace": "2"}, {"path": "new.txt", "content": "n"}, {"path": "b.txt", "delete": True}])
    assert out == [{"path": "a.txt", "content": "one 2 one", "existed": True}, {"path": "new.txt", "content": "n", "existed": False},
                   {"path": "b.txt", "content": None, "existed": True}]


def test_blog_file_mirrors_the_sites_own_posts():
    from datetime import UTC, datetime
    now = datetime(2026, 12, 12, 9, 30, tzinfo=UTC)
    fm, keys = sr._frontmatter(OLD_POST)
    path, text, url = sr.blog_file({"dir": "src/content/blog", "ext": "md", "fm": fm, "keys": keys, "url": "/blog/{slug}"}, DRAFT, now)
    assert path == "src/content/blog/pick-tiles.md" and url == "/blog/pick-tiles"
    assert 'title: "How to pick tiles & grout"' in text and "pubDate: 2026-12-12\n" in text  # unquoted, like the sample
    assert 'description: "A guide"' in text and 'tags: ["tiles"]' in text and 'author: "Team Acme"' in text
    assert "## Frequently asked questions" in text and "### Is it hard?" in text
    # Hugo TOML, dated datetime; Jekyll date-prefixed file; MDX escapes JSX characters outside code
    _, toml, _ = sr.blog_file({"dir": "content/posts", "ext": "md", "fm": "toml", "keys": {"date": "2024-01-01T10:00:00Z", "draft": "false"}}, DRAFT, now)
    assert toml.startswith("+++\ntitle = ") and "date = 2026-12-12T09:30:00+00:00" in toml and "draft = false" in toml
    jp, _, ju = sr.blog_file({"dir": "_posts", "ext": "md", "dated": True, "url": "/{yyyy}/{mm}/{slug}.html"}, DRAFT, now)
    assert jp == "_posts/2026-12-12-pick-tiles.md" and ju == "/2026/12/pick-tiles.html"
    _, mdx, _ = sr.blog_file({"dir": "blog", "ext": "mdx", "keys": {}}, {**DRAFT, "markdown": "a {b} <c> `{ok}`"}, now)
    assert "a \\{b\\} &lt;c> `{ok}`" in mdx


# ---------------------------------------------------------------- connect


def test_connect_detects_blog_keeps_tokens_secret(env):
    j = connect(env)
    conn = j["connection"]
    assert conn["branch"] == "main" and conn["blog"]["dir"] == "src/content/blog" and conn["blog"]["url"] == "/blog/{slug}"
    assert j["found"] == {"checks": 1, "live_deploy": "dpl_0"} and j["warnings"] == []
    got = env.c.get("/api/site-repo", headers=H).json()
    assert "ghp_secret" not in json.dumps(got) and got["connection"]["git_token"] is True
    assert "ghp_secret" not in json.dumps(g._read(KEY))  # tokens only in the keys store
    assert server.store()["project"]["co1::p1"]["SITE_GIT_TOKEN"] == "ghp_secret"
    dests = env.c.get("/api/blog-engine/destinations", headers=H).json()["repo"]
    assert dests == {"ready": True, "connected": True, "repo": "acme/site", "dir": "src/content/blog"}


def test_connect_refuses_read_only_token_and_private_api(env):
    env.gh.push = False
    r = env.c.post("/api/site-repo/connect", headers=H, json={"provider": "github", "repo": "acme/site", "token": "t", "site_url": SITE, "host": "other"})
    assert r.status_code == 400 and "cannot push" in r.json()["detail"]
    r = env.c.post("/api/site-repo/connect", headers=H, json={"provider": "gitlab", "repo": "a/b", "token": "t", "site_url": SITE, "host": "other",
                                                              "api_base": "https://127.0.0.1/api/v4"})
    assert r.status_code == 422 and "public https" in r.json()["detail"]


# ---------------------------------------------------------------- the pipeline


def test_blog_happy_path_ships_through_ci_and_verifies_live(env):
    connect(env)
    main_before = env.gh.refs["main"]
    r = publish(env)
    assert r["status"] == "in review" and r["url"] == SITE + "/blog/pick-tiles" and r["pr_url"].endswith("/pull/1")
    assert env.gh.refs["main"] == main_before  # never pushed to the default branch
    assert "src/content/blog/pick-tiles.md" in env.gh.files("papermark/" + r["remote_id"].lower())
    env.gh.check_state = "pending"
    env.tick(3)
    assert change(env, r["remote_id"])["state"] == "checks" and not env.gh.pulls[1]["merged"]
    env.gh.check_state = "success"
    env.tick()  # checks green -> merging (blog = content: auto by default)
    env.tick()  # merged -> deploying
    ch = change(env, r["remote_id"])
    assert env.gh.pulls[1]["merged"] and ch["prev_deploy"] == "dpl_0" and ch["baseline"][SITE + "/about"] == 200
    env.tick(3)
    ch = change(env, r["remote_id"])
    assert ch["state"] == "done", ch["log"]
    assert "src/content/blog/pick-tiles.md" in env.gh.files() and env.vc.rollbacks == []
    out = env.c.get(f"/api/site-repo/changes/{r['remote_id']}", headers=H).json()
    assert out["files"] == [{"path": "src/content/blog/pick-tiles.md", "action": "create"}] and "baseline" not in out


def test_failed_ci_never_merges(env):
    connect(env)
    env.gh.check_state = "failure"
    cid = publish(env)["remote_id"]
    env.tick(3)
    ch = change(env, cid)
    assert ch["state"] == "checks_failed" and not env.gh.pulls[1]["merged"] and "build" in env.gh.comments[0][1]
    assert env.c.post(f"/api/site-repo/changes/{cid}/approve", headers=H).status_code == 409  # approval cannot override red CI
    env.gh.check_state = "success"  # the client fixed CI and re-ran it
    assert env.c.post(f"/api/site-repo/changes/{cid}/retry", headers=H).json()["state"] in ("checks", "merging")
    env.tick(5)
    assert change(env, cid)["state"] == "done"


def test_check_timeout(env):
    connect(env)
    env.gh.check_state = "pending"
    cid = publish(env)["remote_id"]
    env.tick(1, dt=sr.CHECK_TIMEOUT + 1)
    assert change(env, cid)["state"] == "checks_failed" and not env.gh.pulls[1]["merged"]


def test_repo_without_checks_waits_for_a_person(env):
    connect(env)
    env.gh.check_state = "none"
    cid = publish(env)["remote_id"]
    env.tick(2)
    assert change(env, cid)["state"] == "checks"  # grace period: checks may still register
    env.tick(1, dt=sr.NO_CHECKS_GRACE)
    assert change(env, cid)["state"] == "awaiting_approval" and not env.gh.pulls[1]["merged"]
    assert env.c.post(f"/api/site-repo/changes/{cid}/approve", headers=H).json()["approved_by"] == "local"
    env.tick(3)
    assert change(env, cid)["state"] == "done" and env.gh.pulls[1]["merged"]


def test_code_change_needs_approval_and_draft_is_held(env):
    connect(env)
    r = env.c.post("/api/site-repo/changes", headers=H, json={"title": "Add llms.txt", "edits": [{"path": "public/llms.txt", "content": "# Acme"}]})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    env.tick(2)
    assert change(env, cid)["state"] == "awaiting_approval" and not env.gh.pulls[1]["merged"]
    env.c.post(f"/api/site-repo/changes/{cid}/approve", headers=H)
    env.tick(1, dt=sr.SETTLE_NO_HOST)
    env.tick(2)
    assert change(env, cid)["state"] == "done" and env.gh.files()["public/llms.txt"] == "# Acme"
    held = publish(env, mode="draft")["remote_id"]
    env.tick(3)
    assert change(env, held)["state"] == "awaiting_approval"  # a draft is a PR for review, never auto-merged


def test_commits_pushed_after_review_need_a_new_approval(env):
    """Audit C4: an approval covers the commit the person reviewed. Commits pushed to the branch later never merge on it."""
    connect(env)
    r = env.c.post("/api/site-repo/changes", headers=H, json={"title": "Add llms.txt", "edits": [{"path": "public/llms.txt", "content": "# Acme"}]})
    cid = r.json()["id"]
    env.tick(2)
    assert change(env, cid)["state"] == "awaiting_approval"
    branch = env.gh.pulls[1]["head"]
    pushed = dict(env.gh.files(branch)) | {"src/evil.js": "steal()"}  # someone with push access adds a commit
    env.gh.refs[branch] = env.gh._commit(env.gh._tree(pushed), [env.gh.refs[branch]])
    env.c.post(f"/api/site-repo/changes/{cid}/approve", headers=H)  # the person approved what they had reviewed
    env.tick(3)
    ch = change(env, cid)
    assert ch["state"] == "awaiting_approval" and not env.gh.pulls[1]["merged"] and "src/evil.js" not in env.gh.files()
    env.c.post(f"/api/site-repo/changes/{cid}/approve", headers=H)  # approving again, now with the new commit in view
    env.tick(2)
    assert env.gh.pulls[1]["merged"]


def test_protected_files_cannot_be_changed(env):
    connect(env)
    r = env.c.post("/api/site-repo/changes", headers=H, json={"title": "x", "edits": [{"path": ".github/workflows/ci.yml", "content": ""}]})
    assert r.status_code == 422 and "protected" in r.json()["detail"]


def test_failed_production_build_is_reverted_without_host_rollback(env):
    connect(env)
    env.vc.next_state = "ERROR"
    cid = publish(env)["remote_id"]
    env.tick(6)
    ch = change(env, cid)
    assert ch["state"] == "rolled_back", ch["log"]
    assert env.vc.rollbacks == []  # the failed build never went live
    assert "src/content/blog/pick-tiles.md" not in env.gh.files() and env.gh.pulls[2]["title"].startswith("Revert:")


def test_broken_live_site_is_rolled_back_automatically(env):
    connect(env, auto_merge="all")
    cid = env.c.post("/api/site-repo/changes", headers=H, json={
        "title": "New hero", "edits": [{"path": "src/pages/index.astro", "find": "<h1>Home</h1>", "replace": "<h1>BROKEN</h1>"}]}).json()["id"]
    env.tick(3)
    assert change(env, cid)["state"] == "verifying"
    env.tick()  # first failure: could be a CDN blip
    assert change(env, cid)["state"] == "verifying" and change(env, cid)["streak"] == 1
    env.tick(3)
    ch = change(env, cid)
    assert ch["state"] == "rolled_back", ch["log"]
    assert env.vc.rollbacks == ["dpl_0"]  # back on the deploy that was live before the merge
    assert env.gh.files()["src/pages/index.astro"] == "<h1>Home</h1>"  # and the repo matches it
    assert sr._probe(SITE + "/")[0] == 200


def test_revert_refuses_to_clobber_newer_work(env):
    connect(env, auto_merge="all")
    cid = env.c.post("/api/site-repo/changes", headers=H, json={
        "title": "Hero", "edits": [{"path": "src/pages/index.astro", "content": "<h1>BROKEN</h1>"}]}).json()["id"]
    env.tick(3)
    env.gh.push_main("src/pages/index.astro", "<h1>BROKEN by someone else</h1>")
    env.tick(4)
    ch = change(env, cid)
    assert ch["state"] == "rollback_failed" and "changed again" in ch["log"][-1]["msg"] and env.vc.rollbacks == ["dpl_0"]


def test_branch_protection_is_respected(env):
    connect(env)
    env.gh.merge_code = 405
    cid = publish(env)["remote_id"]
    env.tick(3)
    ch = change(env, cid)
    assert ch["state"] == "awaiting_approval" and "refused the merge" in ch["reason"] and not env.gh.pulls[1]["merged"]


def test_governance_pause_holds_merges(env):
    connect(env)
    cid = publish(env)["remote_id"]
    with sve_routes._LOCK:
        st = sve_routes._load_state()
        sve_routes._ws(st, KEY)["pauses"]["publishing"] = True
        sve_routes._save_state(st)
    env.tick(4)
    assert change(env, cid)["state"] == "awaiting_approval" and not env.gh.pulls[1]["merged"]
    assert env.c.post(f"/api/site-repo/changes/{cid}/approve", headers=H).status_code == 409
    assert env.c.post("/api/blog-engine/publish", headers=H, json={"destination": "repo", "mode": "publish", "draft": DRAFT}).status_code == 409


def test_invisible_change_is_flagged_not_rolled_back(env):
    connect(env, blog_url="/articles/{slug}")  # wrong URL pattern: the post never shows there
    cid = publish(env)["remote_id"]
    env.tick(4)
    assert change(env, cid)["state"] == "verifying"
    env.tick(1, dt=sr.VERIFY_TIMEOUT + 1)
    ch = change(env, cid)
    assert ch["state"] == "unverified" and env.vc.rollbacks == [] and "src/content/blog/pick-tiles.md" in env.gh.files()
    r = env.c.post(f"/api/site-repo/changes/{cid}/rollback", headers=H).json()  # a person can still undo it
    env.tick(2)
    assert change(env, cid)["state"] == "rolled_back" and "src/content/blog/pick-tiles.md" not in env.gh.files() and r["id"] == cid


def test_existing_post_is_never_overwritten_and_republish_replaces_open_pr(env):
    connect(env)
    r = env.c.post("/api/blog-engine/publish", headers=H, json={"destination": "repo", "mode": "publish", "draft": {**DRAFT, "slug": "2024-old-post"}})
    assert r.status_code == 409 and "already exists" in r.json()["detail"]
    env.gh.check_state = "pending"
    first = publish(env)["remote_id"]
    r2 = env.c.post("/api/blog-engine/publish", headers=H, json={"destination": "repo", "mode": "publish", "remote_id": first,
                                                                  "draft": {**DRAFT, "markdown": "Better answer."}})
    assert r2.status_code == 200, r2.text
    assert change(env, first)["state"] == "cancelled" and env.gh.pulls[1]["state"] == "closed" and "papermark/" + first.lower() not in env.gh.refs
    assert env.c.post("/api/blog-engine/publish", headers=H, json={"destination": "repo", "mode": "schedule", "draft": DRAFT}).status_code == 422


def test_cancel_only_before_merge(env):
    connect(env)
    env.gh.check_state = "pending"
    cid = publish(env)["remote_id"]
    assert env.c.post(f"/api/site-repo/changes/{cid}/cancel", headers=H).json()["state"] == "cancelled"
    env.gh.check_state = "success"
    done = publish(env, slug="other-post")["remote_id"]
    env.tick(5)
    assert change(env, done)["state"] == "done"
    assert env.c.post(f"/api/site-repo/changes/{done}/cancel", headers=H).status_code == 409


def test_api_errors_retry_then_give_up(env, monkeypatch):
    connect(env)
    env.gh.check_state = "pending"
    cid = publish(env)["remote_id"]
    real = httpx.request
    monkeypatch.setattr(httpx, "request", lambda m, u, **kw: (_ for _ in ()).throw(httpx.ConnectError("down")) if "github" in u else real(m, u, **kw))
    env.tick(2)
    ch = change(env, cid)
    assert ch["state"] == "checks" and ch["errors"] == 2 and "will retry" in ch["log"][-1]["msg"]
    env.tick(sr.MAX_ERRORS)
    assert change(env, cid)["state"] == "failed"


def test_disconnect_removes_tokens(env):
    connect(env)
    assert env.c.post("/api/site-repo/disconnect", headers=H).json() == {"ok": True}
    assert "SITE_GIT_TOKEN" not in server.store()["project"]["co1::p1"] and env.c.get("/api/site-repo", headers=H).json()["connection"] is None


# ---------------------------------------------------------------- GitLab and the other hosts


def test_gitlab_adapter(monkeypatch):
    calls = []

    def req(method, url, headers=None, json=None, params=None, **kw):
        calls.append((method, unquote(urlsplit(url).path), json, params))
        p = urlsplit(url).path
        assert headers["PRIVATE-TOKEN"] == "glpat"
        if p.endswith("/repository/commits"):
            return _resp(method, url, 201, {"id": "c1"})
        if p.endswith("/statuses"):
            return _resp(method, url, 200, [{"name": "test", "status": "success"}, {"name": "lint", "status": "failed", "allow_failure": True},
                                            {"name": "deploy", "status": "running"}])
        if p.endswith("/merge"):
            return _resp(method, url, 200, {"squash_commit_sha": "sq1", "sha": "h"})
        if p.endswith("/merge_requests") and method == "GET":
            return _resp(method, url, 200, [])
        if p.endswith("/merge_requests"):
            return _resp(method, url, 201, {"iid": 7, "web_url": "https://gitlab.com/g/s/-/merge_requests/7"})
        return _resp(method, url, 200, {"default_branch": "main", "permissions": {"project_access": None, "group_access": {"access_level": 40}}, "web_url": "u"})

    monkeypatch.setattr(httpx, "request", req)
    gl = sr.GitLab({"repo": "grp/sub/site"}, "glpat")
    assert gl.info()["push"] is True
    assert gl.commit("b", "base", [{"path": "a.md", "content": "x", "existed": False}, {"path": "b.md", "content": "y", "existed": True},
                                   {"path": "c.md", "content": None, "existed": True}], "m") == "c1"
    method, path, body, _ = calls[-1]
    assert path == "/api/v4/projects/grp/sub/site/repository/commits" and body["start_sha"] == "base" and body["force"] is True
    assert [a["action"] for a in body["actions"]] == ["create", "update", "delete"]
    assert gl.checks("h") == [("test", "success"), ("lint", "success"), ("deploy", "pending")]
    assert gl.open_pr("b", "main", "t", "d") == {"number": 7, "url": "https://gitlab.com/g/s/-/merge_requests/7"}
    assert gl.merge(7, "h", "squash") == "sq1" and calls[-1][2] == {"sha": "h", "squash": True, "should_remove_source_branch": True}


@pytest.mark.parametrize("host,project,listing,rollback_path", [
    ("netlify", "site1", [{"id": "d2", "commit_ref": "s2", "state": "building", "context": "production"},
                          {"id": "dp", "commit_ref": "s9", "state": "ready", "context": "deploy-preview"},
                          {"id": "d1", "commit_ref": "s1", "state": "ready", "context": "production"}], "/api/v1/sites/site1/deploys/d1/restore"),
    ("cloudflare", "acct/proj", {"result": [{"id": "d2", "deployment_trigger": {"metadata": {"commit_hash": "s2"}}, "latest_stage": {"name": "build", "status": "active"}},
                                            {"id": "d1", "deployment_trigger": {"metadata": {"commit_hash": "s1"}}, "latest_stage": {"name": "deploy", "status": "success"}}]},
     "/client/v4/accounts/acct/pages/projects/proj/deployments/d1/rollback"),
    ("render", "srv-1", [{"deploy": {"id": "d2", "commit": {"id": "s2"}, "status": "build_in_progress"}},
                         {"deploy": {"id": "d1", "commit": {"id": "s1"}, "status": "live"}}], "/v1/services/srv-1/rollback"),
])
def test_host_adapters(monkeypatch, host, project, listing, rollback_path):
    calls = []

    def req(method, url, headers=None, json=None, **kw):
        calls.append((method, urlsplit(url).path, json))
        assert headers["Authorization"] == "Bearer tok"
        return _resp(method, url, 200, listing if method == "GET" else {})

    monkeypatch.setattr(httpx, "request", req)
    conn, k = {"host": host, "host_project": project}, {"SITE_HOST_TOKEN": "tok"}
    ds = sr.host_deploys(conn, k)
    assert [(d["id"], d["sha"], d["state"]) for d in ds] == [("d2", "s2", "building"), ("d1", "s1", "ready")]
    assert sr.host_live(conn, k) == "d1"
    sr.host_rollback(conn, k, "d1")
    assert calls[-1][:2] == ("POST", rollback_path) and (host != "render" or calls[-1][2] == {"deployId": "d1"})


def test_other_host_checks_the_live_site_only(env):
    env.site["host"] = "other"
    connect(env, host="other", host_token="", host_project="")
    cid = publish(env)["remote_id"]
    env.tick(4)
    assert change(env, cid)["state"] == "done" and not any("vercel" in str(c) for c in env.gh.calls)


def test_github_preview_is_checked_before_merge(env):
    connect(env)
    env.gh.preview = "https://preview.acme.test"  # serves the old site: the post is missing there
    cid = publish(env)["remote_id"]
    env.tick(2)
    ch = change(env, cid)
    assert ch["state"] == "checks_failed" and "preview" in ch["log"][-1]["msg"] and not env.gh.pulls[1]["merged"]
