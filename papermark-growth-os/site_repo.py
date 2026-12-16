"""Website code pipeline: connect a client's site repo (GitHub or GitLab) and its host (Vercel, Netlify, Cloudflare
Pages, Render, or any host that builds from the repo), then ship code edits and blog posts through their own CI/CD.

Every change takes the same road, and nothing reaches the live site any other way:
  branch papermark/<id> -> pull request -> the repo's own checks (CI + the host's preview build) must all pass
  -> optional preview smoke test -> merge (auto for blog posts if the policy allows, otherwise a person approves;
     branch protection is always respected) -> wait for the host's production deploy
  -> smoke-test the live site against a baseline taken just before the merge
  -> failed deploy or a page that broke: host instant rollback + a revert PR, both automatic.
The default branch is never pushed to directly, CI config and secret files can never be edited, an existing post is
never overwritten, and governance "pause publishing" holds every merge.

State lives in the growth store (ws["site_repo"]); tokens live in the keys store (SITE_GIT_TOKEN, SITE_HOST_TOKEN).
A background thread advances in-flight changes every TICK seconds; every step is safe to run twice.
"""

from __future__ import annotations

import copy
import html
import json
import re
import threading
import time
from datetime import UTC, datetime
from urllib.parse import quote, urlsplit

import accounts
import growth_routes as g
import httpx
from fastapi import APIRouter, Body, HTTPException, Request
from sve.net import UnsafeURL, resolve_public, system_resolver

router = APIRouter()
srv = None  # server module, set by server.py
_clock = time.time  # tests move time forward

TICK = 15
CHECK_TIMEOUT = 45 * 60  # CI + preview builds must finish within this
NO_CHECKS_GRACE = 5 * 60  # checks take a moment to register on a new PR
DEPLOY_TIMEOUT = 30 * 60
VERIFY_TIMEOUT = 20 * 60
SETTLE_NO_HOST = 5 * 60  # no host API and nothing specific to look for: give the host this long to deploy
MAX_ERRORS = 8  # consecutive API errors before a step gives up
MAX_FILES, MAX_FILE_BYTES, MAX_CHANGE_BYTES, MAX_ACTIVE = 20, 512 * 1024, 2 * 1024 * 1024, 20
ACTIVE = ("queued", "checks", "awaiting_approval", "merging", "deploying", "verifying", "rolling_back")
PRE_MERGE = ("queued", "checks", "awaiting_approval")
HOSTS = ("vercel", "netlify", "cloudflare", "render", "other")
# Never edited by the pipeline: changing them could switch off the client's own safety net or leak secrets.
PROTECTED = re.compile(r"(^|/)(\.git|\.github|\.gitlab|\.circleci|\.husky)/|^\.gitlab-ci\.yml$|^bitbucket-pipelines\.yml$"
                       r"|(^|/)\.env($|\.)|\.(pem|key|p12|pfx)$|(^|/)id_(rsa|ed25519)|(^|/)CODEOWNERS$", re.I)
BLOG_DIRS = ("src/content/blog", "content/blog", "src/content/posts", "content/posts", "_posts", "posts", "blog",
             "src/pages/blog", "data/blog", "src/data/blog", "content/articles")


class RepoError(Exception):
    """A git provider or host API call failed; the step is retried on the next tick."""


class MergeBlocked(RepoError):
    """The provider refused the merge (branch protection, conflict, head moved): a person must act."""


def _now_iso() -> str:
    return datetime.fromtimestamp(_clock(), UTC).isoformat(timespec="seconds")


def _http(method: str, url: str, headers: dict, what: str, passthru: tuple = (), **kw) -> httpx.Response:
    try:
        r = httpx.request(method, url, headers=headers, timeout=30, **kw)
    except httpx.HTTPError as e:
        raise RepoError(f"{what}: could not reach {urlsplit(url).hostname} ({type(e).__name__})") from e
    if r.status_code < 400 or r.status_code in passthru:
        return r
    if r.status_code == 401:
        raise RepoError(f"{what}: the token was rejected (HTTP 401)")
    if r.status_code == 403:
        raise RepoError(f"{what}: the token lacks permission or hit a rate limit (HTTP 403)")
    raise RepoError(f"{what}: HTTP {r.status_code} {r.text[:200]}")


# ================================================================ git providers


class GitHub:
    def __init__(self, conn: dict, token: str):
        self.repo, self.api = conn["repo"], (conn.get("api_base") or "https://api.github.com").rstrip("/")
        self.h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}

    def _u(self, p: str) -> str:
        return f"{self.api}/repos/{self.repo}{p}"

    def info(self) -> dict:
        j = _http("GET", self._u(""), self.h, "Reading the repo").json()
        return {"default_branch": j["default_branch"], "push": bool((j.get("permissions") or {}).get("push")), "url": j.get("html_url", "")}

    def head(self, branch: str) -> str:
        return _http("GET", self._u(f"/git/ref/heads/{quote(branch)}"), self.h, f"Reading branch {branch}").json()["object"]["sha"]

    def ls(self, d: str, ref: str) -> list[str]:
        r = _http("GET", self._u(f"/contents/{quote(d)}"), self.h, f"Listing {d}", (404,), params={"ref": ref})
        return [x["name"] for x in r.json() if x.get("type") == "file"] if r.status_code == 200 and isinstance(r.json(), list) else []

    def read(self, path: str, ref: str) -> str | None:
        r = _http("GET", self._u(f"/contents/{quote(path)}"), {**self.h, "Accept": "application/vnd.github.raw+json"},
                  f"Reading {path}", (404,), params={"ref": ref})
        return None if r.status_code == 404 else _text(r.content, path)

    def commit(self, branch: str, base: str, files: list[dict], msg: str) -> str:
        # ponytail: every file is written as mode 100644; an executable script would lose its +x bit
        tree = _http("GET", self._u(f"/git/commits/{base}"), self.h, "Reading the base commit").json()["tree"]["sha"]
        entries = [{"path": f["path"], "mode": "100644", "type": "blob", **({"content": f["content"]} if f["content"] is not None else {"sha": None})}
                   for f in files]
        t = _http("POST", self._u("/git/trees"), self.h, "Writing files", json={"base_tree": tree, "tree": entries}).json()["sha"]
        sha = _http("POST", self._u("/git/commits"), self.h, "Committing", json={"message": msg, "tree": t, "parents": [base]}).json()["sha"]
        r = _http("POST", self._u("/git/refs"), self.h, "Creating the branch", (422,), json={"ref": f"refs/heads/{branch}", "sha": sha})
        if r.status_code == 422:  # our own branch from an earlier attempt: point it at the new commit
            _http("PATCH", self._u(f"/git/refs/heads/{quote(branch)}"), self.h, "Updating the branch", json={"sha": sha, "force": True})
        return sha

    def open_pr(self, branch: str, base: str, title: str, body: str) -> dict:
        owner = self.repo.split("/")[0]
        for p in _http("GET", self._u("/pulls"), self.h, "Finding the pull request", params={"head": f"{owner}:{branch}", "state": "open"}).json():
            return {"number": p["number"], "url": p["html_url"]}
        p = _http("POST", self._u("/pulls"), self.h, "Opening the pull request", json={"title": title, "head": branch, "base": base, "body": body}).json()
        return {"number": p["number"], "url": p["html_url"]}

    def pr(self, n: int) -> dict:
        p = _http("GET", self._u(f"/pulls/{n}"), self.h, "Reading the pull request").json()
        return {"state": "merged" if p.get("merged") else p["state"], "head": p["head"]["sha"], "merge_sha": p.get("merge_commit_sha")}

    def checks(self, sha: str) -> list[tuple[str, str]]:
        out = []
        for c in _http("GET", self._u(f"/commits/{sha}/check-runs"), self.h, "Reading checks", params={"per_page": 100}).json().get("check_runs", []):
            ok = c.get("conclusion") in ("success", "neutral", "skipped")
            out.append((c["name"], "pending" if c.get("status") != "completed" else "success" if ok else "failure"))
        for s in _http("GET", self._u(f"/commits/{sha}/status"), self.h, "Reading statuses").json().get("statuses", []):
            out.append((s["context"], {"success": "success", "pending": "pending"}.get(s["state"], "failure")))
        return out

    def preview(self, sha: str) -> str | None:
        """Preview URL from the host's GitHub deployment (Vercel, Netlify and Cloudflare Pages all post one)."""
        for d in _http("GET", self._u("/deployments"), self.h, "Reading deployments", params={"sha": sha, "per_page": 5}).json():
            if d.get("production_environment") or str(d.get("environment", "")).lower() == "production":
                continue
            for s in _http("GET", self._u(f"/deployments/{d['id']}/statuses"), self.h, "Reading deployment status").json():
                if s.get("state") == "success" and s.get("environment_url"):
                    return s["environment_url"]
        return None

    def merge(self, n: int, sha: str, method: str) -> str:
        r = _http("PUT", self._u(f"/pulls/{n}/merge"), self.h, "Merging", (405, 409, 422), json={"sha": sha, "merge_method": method})
        if r.status_code != 200:
            raise MergeBlocked(f"GitHub refused the merge: {(r.json() if r.content else {}).get('message', r.status_code)}")
        return r.json()["sha"]

    def comment(self, n: int, text: str) -> None:
        _http("POST", self._u(f"/issues/{n}/comments"), self.h, "Commenting", json={"body": text})

    def close(self, n: int, branch: str) -> None:
        _http("PATCH", self._u(f"/pulls/{n}"), self.h, "Closing the pull request", json={"state": "closed"})
        _http("DELETE", self._u(f"/git/refs/heads/{quote(branch)}"), self.h, "Deleting the branch", (404, 422))


class GitLab:
    def __init__(self, conn: dict, token: str):
        api = (conn.get("api_base") or "https://gitlab.com/api/v4").rstrip("/")
        self.base, self.h = f"{api}/projects/{quote(conn['repo'], safe='')}", {"PRIVATE-TOKEN": token}

    def info(self) -> dict:
        j = _http("GET", self.base, self.h, "Reading the project").json()
        p = j.get("permissions") or {}
        level = max((p.get("project_access") or {}).get("access_level", 0), (p.get("group_access") or {}).get("access_level", 0))
        return {"default_branch": j["default_branch"], "push": level >= 30, "url": j.get("web_url", "")}

    def head(self, branch: str) -> str:
        return _http("GET", f"{self.base}/repository/branches/{quote(branch, safe='')}", self.h, f"Reading branch {branch}").json()["commit"]["id"]

    def ls(self, d: str, ref: str) -> list[str]:
        r = _http("GET", f"{self.base}/repository/tree", self.h, f"Listing {d}", (404,), params={"path": d, "ref": ref, "per_page": 100})
        return [x["name"] for x in r.json() if x.get("type") == "blob"] if r.status_code == 200 else []

    def read(self, path: str, ref: str) -> str | None:
        r = _http("GET", f"{self.base}/repository/files/{quote(path, safe='')}/raw", self.h, f"Reading {path}", (404,), params={"ref": ref})
        return None if r.status_code == 404 else _text(r.content, path)

    def commit(self, branch: str, base: str, files: list[dict], msg: str) -> str:
        acts = [{"action": "delete" if f["content"] is None else "update" if f["existed"] else "create", "file_path": f["path"],
                 **({"content": f["content"]} if f["content"] is not None else {})} for f in files]
        # start_sha + force: the branch is (re)made from exactly the base we computed the edits against
        return _http("POST", f"{self.base}/repository/commits", self.h, "Committing",
                     json={"branch": branch, "start_sha": base, "commit_message": msg, "actions": acts, "force": True}).json()["id"]

    def open_pr(self, branch: str, base: str, title: str, body: str) -> dict:
        for m in _http("GET", f"{self.base}/merge_requests", self.h, "Finding the merge request", params={"source_branch": branch, "state": "opened"}).json():
            return {"number": m["iid"], "url": m["web_url"]}
        m = _http("POST", f"{self.base}/merge_requests", self.h, "Opening the merge request",
                  json={"source_branch": branch, "target_branch": base, "title": title, "description": body, "remove_source_branch": True}).json()
        return {"number": m["iid"], "url": m["web_url"]}

    def pr(self, n: int) -> dict:
        m = _http("GET", f"{self.base}/merge_requests/{n}", self.h, "Reading the merge request").json()
        st = {"opened": "open", "merged": "merged"}.get(m["state"], "closed")
        return {"state": st, "head": m["sha"], "merge_sha": m.get("squash_commit_sha") or m.get("merge_commit_sha")}

    def checks(self, sha: str) -> list[tuple[str, str]]:
        out = []
        for s in _http("GET", f"{self.base}/repository/commits/{sha}/statuses", self.h, "Reading pipeline statuses", params={"per_page": 100}).json():
            st = s.get("status")
            ok = st in ("success", "skipped") or (st in ("failed", "canceled") and s.get("allow_failure"))
            out.append((s["name"], "success" if ok else "failure" if st in ("failed", "canceled") else "pending"))
        return out

    def preview(self, sha: str) -> str | None:
        return None  # GitLab review apps are not tied to a commit in the API; the host API covers deploys

    def merge(self, n: int, sha: str, method: str) -> str:
        r = _http("PUT", f"{self.base}/merge_requests/{n}/merge", self.h, "Merging", (405, 406, 409, 422),
                  json={"sha": sha, "squash": method == "squash", "should_remove_source_branch": True})
        if r.status_code != 200:
            raise MergeBlocked(f"GitLab refused the merge: {(r.json() if r.content else {}).get('message', r.status_code)}")
        j = r.json()
        return j.get("squash_commit_sha") or j.get("merge_commit_sha") or j["sha"]

    def comment(self, n: int, text: str) -> None:
        _http("POST", f"{self.base}/merge_requests/{n}/notes", self.h, "Commenting", json={"body": text})

    def close(self, n: int, branch: str) -> None:
        _http("PUT", f"{self.base}/merge_requests/{n}", self.h, "Closing the merge request", json={"state_event": "close"})
        _http("DELETE", f"{self.base}/repository/branches/{quote(branch, safe='')}", self.h, "Deleting the branch", (404,))


PROVIDERS = {"github": GitHub, "gitlab": GitLab}


def _text(raw: bytes, path: str) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise RepoError(f"{path} is not a text file; the pipeline only edits text") from e


def git(conn: dict, k: dict):
    if conn.get("auth") == "app":  # GitHub App: a fresh 1-hour token narrowed to this one repo
        import github_app
        try:
            return GitHub(conn, github_app.token(conn["installation_id"], conn["repo"])[0])
        except github_app.AppError as e:
            raise RepoError(str(e)) from e
    if not k.get("SITE_GIT_TOKEN"):
        raise RepoError("The repo token is missing: reconnect the repo")
    return PROVIDERS[conn["provider"]](conn, k["SITE_GIT_TOKEN"])


# ================================================================ hosts: production deploys + instant rollback
# Each returns deploys newest first as {id, sha, state: ready|failed|building}. "other" has no API: the live site is
# checked directly and a bad change is undone with a revert PR alone.


def _host_req(conn: dict, k: dict) -> tuple[str, dict, dict]:
    tok, p = k.get("SITE_HOST_TOKEN", ""), conn.get("host_project", "")
    if not tok or not p:
        raise RepoError("The host token or project is missing: reconnect the host")
    h = {"Authorization": f"Bearer {tok}"}
    if conn["host"] == "vercel":
        return "https://api.vercel.com", h, {"teamId": conn["host_team"]} if conn.get("host_team") else {}
    if conn["host"] == "netlify":
        return "https://api.netlify.com/api/v1", h, {}
    if conn["host"] == "cloudflare":
        acct, name = p.split("/", 1)
        return f"https://api.cloudflare.com/client/v4/accounts/{quote(acct)}/pages/projects/{quote(name)}", h, {}
    return "https://api.render.com/v1", h, {}


def host_deploys(conn: dict, k: dict) -> list[dict]:
    base, h, q = _host_req(conn, k)
    host, p = conn["host"], conn["host_project"]
    if host == "vercel":
        j = _http("GET", f"{base}/v6/deployments", h, "Reading Vercel deployments", params={"projectId": p, "target": "production", "limit": 20, **q}).json()
        st = {"READY": "ready", "ERROR": "failed", "CANCELED": "failed"}
        return [{"id": d["uid"], "sha": next((v for kk, v in (d.get("meta") or {}).items() if kk.endswith("CommitSha")), ""),
                 "state": st.get(d.get("state") or d.get("readyState"), "building")} for d in j.get("deployments", [])]
    if host == "netlify":
        j = _http("GET", f"{base}/sites/{quote(p)}/deploys", h, "Reading Netlify deploys", params={"per_page": 20}).json()
        st = {"ready": "ready", "error": "failed", "rejected": "failed"}
        return [{"id": d["id"], "sha": d.get("commit_ref") or "", "state": st.get(d.get("state"), "building")}
                for d in j if d.get("context") == "production"]
    if host == "cloudflare":
        j = _http("GET", f"{base}/deployments", h, "Reading Cloudflare Pages deployments", params={"env": "production"}).json()
        out = []
        for d in j.get("result") or []:
            s = d.get("latest_stage") or {}
            state = "failed" if s.get("status") in ("failure", "canceled") else "ready" if s.get("name") == "deploy" and s.get("status") == "success" else "building"
            out.append({"id": d["id"], "sha": ((d.get("deployment_trigger") or {}).get("metadata") or {}).get("commit_hash", ""), "state": state})
        return out
    j = _http("GET", f"{base}/services/{quote(p)}/deploys", h, "Reading Render deploys", params={"limit": 20}).json()
    out = []
    for x in j:
        d = x.get("deploy", x)
        s = d.get("status", "")
        out.append({"id": d["id"], "sha": (d.get("commit") or {}).get("id", ""), "live": s == "live",
                    "state": "ready" if s in ("live", "deactivated") else "failed" if s.endswith("failed") or s == "canceled" else "building"})
    return out


def host_live(conn: dict, k: dict) -> str | None:
    """The deploy serving production right now: what a rollback returns to."""
    ds = host_deploys(conn, k)
    if conn["host"] == "render":
        return next((d["id"] for d in ds if d.get("live")), None)
    return next((d["id"] for d in ds if d["state"] == "ready"), None)


def host_rollback(conn: dict, k: dict, deploy_id: str) -> None:
    base, h, q = _host_req(conn, k)
    host, p = conn["host"], conn["host_project"]
    if host == "vercel":
        _http("POST", f"{base}/v1/projects/{quote(p)}/rollback/{quote(deploy_id)}", h, "Vercel rollback", params=q)
    elif host == "netlify":
        _http("POST", f"{base}/sites/{quote(p)}/deploys/{quote(deploy_id)}/restore", h, "Netlify rollback")
    elif host == "cloudflare":
        _http("POST", f"{base}/deployments/{quote(deploy_id)}/rollback", h, "Cloudflare Pages rollback")
    else:
        _http("POST", f"{base}/services/{quote(p)}/rollback", h, "Render rollback", json={"deployId": deploy_id})


# ================================================================ edits: validate, apply


def check_path(p: str) -> str:
    p = str(p or "").strip()
    if (not p or len(p) > 300 or p.startswith("/") or "\\" in p or "\0" in p or ":" in p
            or any(s in ("", ".", "..") for s in p.split("/"))):
        raise HTTPException(422, f"Not a safe repo path: {p[:80]!r}")
    if PROTECTED.search(p):
        raise HTTPException(422, f"{p} is protected: the pipeline never edits CI config, git internals or secret files")
    return p


def apply_edits(read, edits: list) -> list[dict]:
    """[{path, content} | {path, find, replace} | {path, delete: true}] -> [{path, content|None, existed}].
    read(path) gives the file at the base commit or None. A find must match exactly once."""
    if not isinstance(edits, list) or not edits:
        raise HTTPException(422, "Give at least one file edit")
    if len(edits) > MAX_FILES:
        raise HTTPException(422, f"At most {MAX_FILES} files per change")
    out, seen, total = [], set(), 0
    for e in edits:
        if not isinstance(e, dict):
            raise HTTPException(422, "Each edit is an object with a path")
        path = check_path(e.get("path"))
        if path in seen:
            raise HTTPException(422, f"{path} appears twice in one change")
        seen.add(path)
        cur = read(path)
        if e.get("delete"):
            if cur is None:
                raise HTTPException(422, f"{path} does not exist, so it cannot be deleted")
            new = None
        elif "find" in e:
            if cur is None:
                raise HTTPException(422, f"{path} does not exist")
            find, n = str(e["find"]), cur.count(str(e["find"])) if e["find"] else 0
            if n != 1:
                raise HTTPException(422, f"The text to replace must appear exactly once in {path} (found {n})")
            new = cur.replace(find, str(e.get("replace") or ""), 1)
        elif "content" in e:
            new = str(e["content"])
        else:
            raise HTTPException(422, f"{path}: give content, find/replace or delete")
        if new is not None:
            size = len(new.encode())
            if size > MAX_FILE_BYTES:
                raise HTTPException(422, f"{path} would be larger than {MAX_FILE_BYTES // 1024} KB")
            total += size
        if new != cur:
            out.append({"path": path, "content": new, "existed": cur is not None})
    if total > MAX_CHANGE_BYTES:
        raise HTTPException(422, "One change can write at most 2 MB")
    if not out:
        raise HTTPException(422, "Nothing would change: the files already look like this")
    return out


# ================================================================ blog posts as repo files


def _frontmatter(text: str) -> tuple[str, dict]:
    m = re.match(r"^(---|\+\+\+)[ \t]*\r?\n(.*?)\r?\n\1[ \t]*(\r?\n|$)", text or "", re.S)
    if not m:
        return "yaml", {}
    keys = {}
    for line in m[2].splitlines():
        mm = re.match(r"^([A-Za-z_][\w-]*)\s*[:=]\s*(.*)$", line)
        if mm:
            keys[mm[1]] = mm[2].strip()
    return ("toml" if m[1] == "+++" else "yaml"), keys


def detect_blog(gp, ref: str) -> dict | None:
    """Find the folder the site keeps posts in and copy the shape of its newest post's front matter."""
    for d in BLOG_DIRS:
        posts = sorted(n for n in gp.ls(d, ref) if n.endswith((".md", ".mdx")) and not n.startswith(("_", ".")) and n.lower() not in ("readme.md", "index.md", "index.mdx"))
        if posts:
            ext = max(("md", "mdx"), key=lambda x: sum(n.endswith("." + x) for n in posts))
            fm, keys = _frontmatter(gp.read(f"{d}/{posts[-1]}", ref) or "")
            return {"dir": d, "ext": ext, "fm": fm, "keys": keys, "sample": f"{d}/{posts[-1]}", "dated": d.endswith("_posts"),
                    "url": "/" + (d.rsplit("/", 1)[-1].lstrip("_")) + "/{slug}"}
    return None


_F = {"description": ("description", "excerpt", "summary", "metaDescription", "meta_description"),
      "date": ("date", "pubDate", "publishDate", "published", "publishedAt", "date_published"),
      "tags": ("tags", "keywords", "categories"),
      "image": ("image", "cover", "coverImage", "heroImage", "featuredImage", "thumbnail", "cover_image")}
COPY_KEYS = ("layout", "author", "authors", "lang", "type")


def blog_file(blog: dict, d: dict, now: datetime) -> tuple[str, str, str]:
    """(path, file text, URL path) for a draft from blog_routes._clean_draft, shaped like the site's own posts."""
    slug = re.sub(r"[^a-z0-9-]+", "-", str(d.get("slug") or "").lower()).strip("-")[:80]
    if not slug:
        raise HTTPException(422, "The draft needs a URL slug")
    keys, toml = blog.get("keys") or {}, blog.get("fm") == "toml"
    name = lambda f: next((x for x in _F[f] if x in keys), _F[f][0])  # noqa: E731
    raw_date = keys.get(name("date"), "")
    day = now.strftime("%Y-%m-%d")
    date = now.isoformat(timespec="seconds") if "T" in raw_date or re.search(r"\d:\d", raw_date) else day
    js = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731  a JSON string is a valid YAML and TOML string
    tags = d.get("tags") or []
    tag_raw = keys.get(name("tags"))
    fields = [("title", js(d["title"])), (name("description"), js(d.get("meta_description") or d.get("excerpt") or "")),
              (name("date"), js(date) if raw_date[:1] in ("'", '"') else date),  # mirror quoting: some schemas need a real date
              (name("tags"), js(", ".join(tags)) if tag_raw and tag_raw[:1] not in ("[", "") else js(tags))]
    if d.get("cover") and (any(x in keys for x in _F["image"]) or not keys):
        fields.append((name("image"), js(d["cover"])))
    if "slug" in keys:
        fields.append(("slug", js(slug)))
    if "draft" in keys:
        fields.append(("draft", "false"))
    fields += [(c, keys[c]) for c in COPY_KEYS if keys.get(c)]
    sep, fence = (" = ", "+++") if toml else (": ", "---")
    body = str(d.get("markdown") or "").strip()
    faq = [f for f in d.get("faq") or [] if f.get("q") and f.get("a")]
    if faq and not re.search(r"^#+\s*(frequently asked|faq)", body, re.I | re.M):
        body += "\n\n## Frequently asked questions\n\n" + "\n\n".join(f"### {f['q']}\n\n{f['a']}" for f in faq)
    # outside code, < is escaped for every format: Markdown generators pass raw HTML through, and AI-written drafts merge
    # to the live site on green CI, so a <script> in a draft must arrive as text. MDX also reads { as JSX.
    parts = re.split(r"(```.*?```|`[^`\n]*`)", body, flags=re.S)
    mdx = blog.get("ext") == "mdx"
    body = "".join(p if i % 2 else (p.replace("{", "\\{").replace("}", "\\}") if mdx else p).replace("<", "&lt;")
                   for i, p in enumerate(parts))
    text = f"{fence}\n" + "\n".join(f"{k}{sep}{v}" for k, v in fields) + f"\n{fence}\n\n{body}\n"
    fname = f"{day}-{slug}.{blog['ext']}" if blog.get("dated") else f"{slug}.{blog['ext']}"
    parts = {"slug": slug, "yyyy": now.strftime("%Y"), "mm": now.strftime("%m"), "dd": now.strftime("%d")}
    url = re.sub(r"\{(slug|yyyy|mm|dd)\}", lambda m: parts[m[1]], blog.get("url") or "/blog/{slug}")
    return check_path(f"{blog['dir']}/{fname}"), text, url


# ================================================================ live-site smoke tests


def _probe(url: str) -> tuple[int | None, str]:
    r = g._fetcher().follow(url, max_bytes=2_000_000)
    return (None if r.error else r.status), (r.body or b"").decode(r.charset or "utf-8", "replace")


def baseline(site: str) -> dict:
    """Status of the pages that must still work after the change: home, robots, sitemap and up to 5 sitemap pages."""
    out = {}
    for u in (site + "/", site + "/robots.txt", site + "/sitemap.xml"):
        out[u], body = _probe(u)
    if out[site + "/sitemap.xml"] and out[site + "/sitemap.xml"] < 400:
        host = urlsplit(site).hostname
        locs = [u for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", body)[:40] if urlsplit(u).hostname == host and not u.endswith(".xml")]
        for u in list(dict.fromkeys(locs))[:5]:
            out[u] = _probe(u)[0]
    return out


def smoke(site: str, base: dict, verify: list[dict]) -> tuple[list[str], list[str]]:
    """(regressions: pages that worked before and do not now, missing: expected content not live yet)."""
    broke = []
    for u, before in base.items():
        if before and before < 400:
            now = _probe(u)[0]
            if not now or now >= 400:
                broke.append(f"{u} {before} -> {now or 'no response'}")
    missing = []
    for v in verify:
        st, body = _probe(site + v["path"])
        if not st or st >= 400 or (v.get("contains") and v["contains"] not in html.unescape(body)):
            missing.append(f"{v['path']} ({st or 'no response'}{', text not found' if st and st < 400 else ''})")
    return broke, missing


# ================================================================ state


def _sr(ws: dict) -> dict:
    return ws.setdefault("site_repo", {"conn": None, "changes": {}})


def _log(ch: dict, msg: str) -> None:
    if ch["log"] and ch["log"][-1]["msg"] == msg:  # a waiting step says the same thing every tick: keep one line
        ch["log"][-1]["at"] = _now_iso()
        return
    ch["log"].append({"at": _now_iso(), "state": ch["state"], "msg": msg})
    del ch["log"][:-60]


def _set(ch: dict, state: str, msg: str) -> None:
    ch["state"], ch["t_state"] = state, _clock()
    _log(ch, msg)


def _auto(conn: dict, ch: dict) -> bool:
    if ch.get("hold") or ch.get("manual"):
        return False
    return conn.get("auto_merge") == "all" or (conn.get("auto_merge", "content") == "content" and ch["kind"] == "blog")


def _approved(ch: dict) -> bool:
    """A person's approval covers the commit they approved; anything pushed after it needs approving again."""
    return bool(ch.get("approved")) and ch.get("approved_sha") == ch.get("head_sha")


def _moved(ch: dict, head: str) -> None:
    """Someone pushed to the change's branch: their commits need a person's eyes, so auto-merge and any approval stop here."""
    ch.update(head_sha=head, manual=True)
    _log(ch, "New commits were pushed to the branch; this change now needs approval")


def _gate(checks: list[tuple[str, str]]) -> tuple[str, list[str]]:
    if not checks:
        return "none", []
    bad = [n for n, s in checks if s == "failure"]
    if bad:
        return "failed", bad
    wait = [n for n, s in checks if s == "pending"]
    return ("pending", wait) if wait else ("passed", [n for n, _ in checks])


def _paused(key: str) -> bool:
    return bool(g._sve_pauses(key).get("publishing"))


# ---------------------------------------------------------------- steps: each mutates ch; safe to repeat


def _step_queued(key, conn, k, ch):
    gp = git(conn, k)
    head = gp.commit(ch["branch"], ch["base_sha"], ch["files"], f"{ch['title']}\n\nPapermark change {ch['id']}")
    body = (f"{ch['summary']}\n\nFiles: " + ", ".join(f"`{f['path']}`" for f in ch["files"]) +
            f"\n\nOpened by Papermark ({ch['id']}). It merges only after every check on this PR passes"
            f"{'' if _auto(conn, ch) else ' and a person approves it in Papermark'}; after the deploy the live site is "
            "checked and the change is rolled back automatically if anything broke.")
    pr = gp.open_pr(ch["branch"], conn["branch"], ch["title"], body)
    ch.update(head_sha=head, pr=pr["number"], pr_url=pr["url"], t_pr=_clock())
    _set(ch, "checks", f"Pull request #{pr['number']} opened on {ch['branch']}; waiting for the repo's checks")


def _step_checks(key, conn, k, ch):
    gp = git(conn, k)
    pr = gp.pr(ch["pr"])
    if pr["state"] == "merged":
        return _merged(key, conn, k, ch, pr["merge_sha"], "Merged outside Papermark")
    if pr["state"] == "closed":
        return _set(ch, "cancelled", "The pull request was closed outside Papermark")
    if pr["head"] != ch["head_sha"]:
        _moved(ch, pr["head"])
    gate, names = _gate(gp.checks(ch["head_sha"]))
    age = _clock() - ch["t_pr"]
    if gate == "failed":
        gp.comment(ch["pr"], "Papermark will not merge this: failed checks: " + ", ".join(names))
        return _set(ch, "checks_failed", "Checks failed: " + ", ".join(names) + ". Nothing was merged; fix or re-run them, then Retry")
    if gate == "pending":
        if age > CHECK_TIMEOUT:
            return _set(ch, "checks_failed", "Checks still running after 45 minutes: " + ", ".join(names))
        return _log(ch, "Waiting for checks: " + ", ".join(names))
    if gate == "none":
        if age < NO_CHECKS_GRACE:
            return _log(ch, "Waiting for checks to start")
        if not (conn.get("allow_no_checks") or _approved(ch)):
            ch["reason"] = "This repo has no CI or preview build on pull requests, so nothing proved the change builds"
            return _set(ch, "awaiting_approval", ch["reason"] + ". Review the pull request, then approve")
    if gate == "passed" and ch.get("verify"):
        url = gp.preview(ch["head_sha"])
        if url:
            st, body = _probe(url.rstrip("/") + ch["verify"][0]["path"])
            if st in (401, 403):
                _log(ch, f"Preview {url} is password-protected; skipped the preview check")
            elif not st or st >= 400 or (ch["verify"][0].get("contains") and ch["verify"][0]["contains"] not in html.unescape(body)):
                gp.comment(ch["pr"], f"Papermark will not merge this: the preview at {url} did not show the change (HTTP {st}).")
                return _set(ch, "checks_failed", f"The preview build at {url} did not show the change (HTTP {st})")
            else:
                _log(ch, f"Preview checked: {url}")
    if _auto(conn, ch) or _approved(ch):
        return _set(ch, "merging", "All checks passed" if gate == "passed" else "Approved without checks")
    ch["reason"] = ("Checks passed" if gate == "passed" else "No checks ran (allowed by the connection)") + "; waiting for a person to approve the merge"
    _set(ch, "awaiting_approval", ch["reason"])


def _step_awaiting(key, conn, k, ch):
    pr = git(conn, k).pr(ch["pr"])
    if pr["state"] == "merged":
        _merged(key, conn, k, ch, pr["merge_sha"], "Merged outside Papermark")
    elif pr["state"] == "closed":
        _set(ch, "cancelled", "The pull request was closed outside Papermark")


def _step_merging(key, conn, k, ch):
    gp = git(conn, k)
    pr = gp.pr(ch["pr"])
    if pr["state"] == "merged":
        return _merged(key, conn, k, ch, pr["merge_sha"], "Merged")
    if pr["state"] == "closed":
        return _set(ch, "cancelled", "The pull request was closed outside Papermark")
    if _paused(key):
        ch["reason"] = "Publishing is paused by workspace governance"
        return _set(ch, "awaiting_approval", ch["reason"] + "; approve again once it is resumed")
    gate, names = _gate(gp.checks(pr["head"]))  # re-read right before merging: a check may have turned red
    if gate == "failed":
        return _set(ch, "checks_failed", "Checks failed: " + ", ".join(names) + ". Nothing was merged")
    if pr["head"] != ch["head_sha"]:
        _moved(ch, pr["head"])
        return _set(ch, "checks", "New checks are running; the merge waits for them")
    if gate == "pending":
        return _set(ch, "checks", "New checks are running; the merge waits for them")
    if not (_auto(conn, ch) or _approved(ch)):  # e.g. approved, then new commits arrived before the merge
        ch["reason"] = "The pull request changed after it was approved; review it again, then approve"
        return _set(ch, "awaiting_approval", ch["reason"])
    if gate == "none" and not (conn.get("allow_no_checks") or _approved(ch)):
        return _set(ch, "awaiting_approval", "No checks ran; approve to merge anyway")
    if "baseline" not in ch:
        ch["baseline"] = baseline(conn["site_url"])
    if conn["host"] != "other" and "prev_deploy" not in ch:
        ch["prev_deploy"] = host_live(conn, k)
    try:
        sha = gp.merge(ch["pr"], ch["head_sha"], conn.get("merge_method", "squash"))
    except MergeBlocked as e:
        ch["reason"] = f"{e}. Resolve it on the pull request (review, conflicts or branch rules), then approve again"
        return _set(ch, "awaiting_approval", ch["reason"])
    _merged(key, conn, k, ch, sha, "Merged")


def _merged(key, conn, k, ch, sha, how):
    ch.update(merge_sha=sha, t_merged=_clock(), reason="")
    if "baseline" not in ch:
        ch["baseline"] = baseline(conn["site_url"])
    g._sve_audit(key, "repo.merged", {"change": ch["id"], "pr": ch.get("pr_url"), "sha": sha, "files": [f["path"] for f in ch["files"]]})
    _set(ch, "deploying", f"{how} as {str(sha)[:7]}; waiting for the production deploy")


def _step_deploying(key, conn, k, ch):
    if conn["host"] == "other":
        return _set(ch, "verifying", "Checking the live site")
    d = next((d for d in host_deploys(conn, k) if d["sha"] and d["sha"] == ch["merge_sha"]), None)
    if d and d["state"] == "ready":
        ch["t_live"] = _clock()
        return _set(ch, "verifying", f"Production deploy {d['id']} is live; checking the site")
    if d and d["state"] == "failed":
        ch["rb_host"] = False  # a failed build never went live: only the repo needs undoing
        return _set(ch, "rolling_back", f"The production build failed ({d['id']}); the live site still runs the previous build. Reverting the change")
    if _clock() - ch["t_merged"] > DEPLOY_TIMEOUT:
        return _set(ch, "verifying", "The host never reported this deploy; checking the live site directly")
    _log(ch, "Waiting for the production deploy" + (f" ({d['id']} building)" if d else ""))


def _step_verifying(key, conn, k, ch):
    since = ch.get("t_live") or ch["t_merged"]
    if conn["host"] == "other" and not ch.get("verify") and _clock() - ch["t_merged"] < SETTLE_NO_HOST:
        return _log(ch, "Giving the host time to deploy before checking the site")
    broke, missing = smoke(conn["site_url"], ch.get("baseline") or {}, ch.get("verify") or [])
    if broke:
        ch["streak"] = ch.get("streak", 0) + 1
        if ch["streak"] >= 2:  # twice in a row, so one CDN hiccup does not undo good work
            return _set(ch, "rolling_back", "The live site broke after the deploy: " + "; ".join(broke[:5]) + ". Rolling back")
        return _log(ch, "Possible breakage, checking again: " + "; ".join(broke[:5]))
    ch["streak"] = 0
    if missing:
        if _clock() - since > VERIFY_TIMEOUT:
            return _set(ch, "unverified", "The site is healthy, but the change is not visible at " + "; ".join(missing)
                        + ". Check the URL pattern or the page; nothing was rolled back")
        return _log(ch, "Waiting for the change to show: " + "; ".join(missing))
    _set(ch, "done", "Live and verified: every page that worked before still works" + (", and the change is visible" if ch.get("verify") else ""))


def _step_rolling_back(key, conn, k, ch):
    if ch.get("rb_host", True) and conn["host"] != "other" and ch.get("prev_deploy") and not ch.get("host_rolled"):
        host_rollback(conn, k, ch["prev_deploy"])
        ch["host_rolled"] = True
        _log(ch, f"Host rolled back to deploy {ch['prev_deploy']}"
             + ("; Vercel keeps new deploys unpromoted until you promote one" if conn["host"] == "vercel" else ""))
    gp = git(conn, k)
    if not ch.get("revert_pr"):
        head = gp.head(conn["branch"])
        files, changed = [], []
        for f in ch["files"]:
            if gp.read(f["path"], head) != f["content"]:
                changed.append(f["path"])
                continue
            before = gp.read(f["path"], ch["base_sha"])
            files.append({"path": f["path"], "content": before, "existed": f["content"] is not None})
        if changed:
            return _set(ch, "rollback_failed", "Not reverted in the repo: " + ", ".join(changed) + " changed again after this change. "
                        + ("The host is back on the previous deploy. " if ch.get("host_rolled") else "") + "Revert it by hand")
        branch = ch["branch"] + "-revert"
        gp.commit(branch, head, files, f"Revert: {ch['title']}\n\nPapermark rollback of {ch['id']}")
        pr = gp.open_pr(branch, conn["branch"], f"Revert: {ch['title']}", f"Automatic rollback of {ch.get('pr_url')}: {ch['log'][-1]['msg']}")
        ch.update(revert_pr=pr["number"], revert_url=pr["url"], revert_branch=branch)
    pr = gp.pr(ch["revert_pr"])
    if pr["state"] != "merged":
        try:  # restoring known-good files: merged at once, without waiting for CI
            gp.merge(ch["revert_pr"], pr["head"], conn.get("merge_method", "squash"))
        except MergeBlocked as e:
            return _set(ch, "rollback_failed", f"{e}. Merge the revert PR {ch['revert_url']} by hand"
                        + ("; the host is already back on the previous deploy" if ch.get("host_rolled") else ""))
    g._sve_audit(key, "repo.rolled_back", {"change": ch["id"], "revert": ch.get("revert_url"), "host": bool(ch.get("host_rolled"))})
    _set(ch, "rolled_back", f"Rolled back: revert {ch['revert_url']} merged" + (" and the host restored the previous deploy" if ch.get("host_rolled") else ""))


STEPS = {"queued": _step_queued, "checks": _step_checks, "awaiting_approval": _step_awaiting, "merging": _step_merging,
         "deploying": _step_deploying, "verifying": _step_verifying, "rolling_back": _step_rolling_back}
GIVE_UP = {"deploying": "verifying", "rolling_back": "rollback_failed"}  # after MAX_ERRORS; anything else -> failed

_busy: set[str] = set()
_busy_lock = threading.Lock()


def advance(key: str, cid: str) -> dict | None:
    """Run one step of a change. Concurrent callers (thread + request) skip a change already being advanced."""
    # ponytail: in-process lock; two server processes would need a row lock on the change
    with _busy_lock:
        if cid in _busy:
            return None
        _busy.add(cid)
    try:
        sr = _sr(g._read(key))
        ch, conn = sr["changes"].get(cid), sr.get("conn")
        if not ch or ch["state"] not in ACTIVE or not conn:
            return ch
        was, ch = (ch["state"], ch.get("v", 0)), copy.deepcopy(ch)
        try:
            STEPS[ch["state"]](key, conn, g._keys_for_ws(key), ch)
            ch["errors"] = 0
        except Exception as e:  # provider/network trouble, or a bug: retried, then the change stops in a safe state
            if not isinstance(e, RepoError):
                g.log.exception("site repo change %s: step %s crashed", cid, ch["state"])
                e = f"{type(e).__name__}: {e}"
            ch["errors"] = ch.get("errors", 0) + 1
            if ch["errors"] >= MAX_ERRORS:
                _set(ch, GIVE_UP.get(ch["state"], "failed"), f"Gave up after {MAX_ERRORS} attempts: {e}")
            else:
                _log(ch, f"{e} (will retry)")
        ch["t_tick"] = _clock()
        with g._ws(key) as ws:
            changes = _sr(ws)["changes"]
            cur = changes.get(cid)
            if not cur or (cur["state"], cur.get("v", 0)) != was:  # a person acted meanwhile: their action wins
                return cur
            ch["v"] = was[1] + 1
            changes[cid] = ch
        return ch
    finally:
        with _busy_lock:
            _busy.discard(cid)


def tick_all() -> None:
    state = g._load()
    for key, ws in list(state["workspaces"].items()):
        for cid, ch in list(((ws.get("site_repo") or {}).get("changes") or {}).items()):
            if ch["state"] in ACTIVE:
                try:
                    advance(key, cid)
                except Exception:
                    g.log.exception("site repo change %s failed to advance", cid)


def _loop() -> None:
    while True:
        tick_all()
        time.sleep(TICK)


def start() -> None:
    import os
    if os.environ.get("PAPERMARK_SCHEDULER", "1") != "0":
        threading.Thread(target=_loop, daemon=True, name="site-repo").start()


# ================================================================ create a change


def create_change(key: str, kind: str, title: str, edits: list | None = None, verify: list | None = None, *,
                  files: list | None = None, base_sha: str = "", hold: bool = False, summary: str = "") -> dict:
    if _paused(key):
        raise HTTPException(409, "Publishing is paused by workspace governance")
    sr = _sr(g._read(key))
    conn = sr.get("conn")
    if not conn:
        raise HTTPException(409, "Connect the website repo first")
    if sum(c["state"] in ACTIVE for c in sr["changes"].values()) >= MAX_ACTIVE:
        raise HTTPException(429, f"{MAX_ACTIVE} changes are already in flight; let some finish first")
    title = str(title or "").strip()[:120] or "Website update"
    vs = []
    for v in verify or []:
        p = str((v or {}).get("path") or "")
        if not p.startswith("/") or len(p) > 300 or any(c in p for c in " \n\r#"):
            raise HTTPException(422, f"A check path must start with / : {p[:60]!r}")
        vs.append({"path": p, "contains": str(v.get("contains") or "")[:300]})
    try:
        gp = git(conn, g._keys_for_ws(key))
        if files is None:
            base_sha = gp.head(conn["branch"])
            files = apply_edits(lambda p: gp.read(p, base_sha), edits)
    except RepoError as e:
        raise HTTPException(502, str(e)) from e
    cid = g._id("CHG")
    ch = {"id": cid, "kind": kind, "title": title, "summary": summary or title, "files": files, "verify": vs, "hold": hold,
          "branch": f"papermark/{cid.lower()}", "base_sha": base_sha, "state": "queued", "t_state": _clock(), "created_at": _now_iso(),
          "log": [{"at": _now_iso(), "state": "queued", "msg": f"Prepared {len(files)} file change(s) against {base_sha[:7]}"}], "v": 0}
    with g._ws(key) as ws:
        changes = _sr(ws)["changes"]
        changes[cid] = ch
        # ponytail: file contents live in the workspace row; keep the newest 200 finished changes (merges stay in the audit log)
        done = sorted((c for c in changes.values() if c["state"] not in ACTIVE), key=lambda c: c["created_at"])
        for c in done[:-200]:
            del changes[c["id"]]
    return advance(key, cid) or ch  # opens the PR now, so the caller gets its link


def publish_blog(key: str, d: dict, mode: str, remote: str) -> dict:
    """Blog engine destination "repo": the post becomes a file in the site's own posts folder, shipped by the pipeline."""
    if mode == "schedule":
        raise HTTPException(422, "Scheduling is not available for repo publishing: publish now, or save a draft pull request to merge later")
    sr = _sr(g._read(key))
    conn = sr.get("conn")
    if not conn:
        raise HTTPException(409, "Connect the website repo first (Setup → Website code)")
    if not conn.get("blog"):
        raise HTTPException(409, "No blog folder was found in the repo: set the posts folder in Setup → Website code")
    prev = sr["changes"].get(remote) if remote else None
    if prev and prev["state"] in PRE_MERGE:
        cancel(key, remote)  # replaced by this version
    path, text, url = blog_file(conn["blog"], d, datetime.fromtimestamp(_clock(), UTC))
    k = g._keys_for_ws(key)
    try:
        gp = git(conn, k)
        base = gp.head(conn["branch"])
        cur = gp.read(path, base)
    except RepoError as e:
        raise HTTPException(502, str(e)) from e
    ours = prev and any(f["path"] == path for f in prev["files"])
    if cur is not None and not ours:
        raise HTTPException(409, f"{path} already exists in the repo: change the slug so an existing post is not overwritten")
    if cur == text:
        raise HTTPException(422, "This version is already in the repo")
    ch = create_change(key, "blog", f"Blog: {d['title'][:100]}", files=[{"path": path, "content": text, "existed": cur is not None}],
                       base_sha=base, verify=[{"path": url, "contains": d["title"]}], hold=mode == "draft",
                       summary=f"New blog post **{d['title']}**, live at `{url}` once merged and deployed.")
    status = {"done": "published", "awaiting_approval": "awaiting approval"}.get(ch["state"], "in review" if ch["state"] in PRE_MERGE else ch["state"])
    return {"destination": "repo", "remote_id": ch["id"], "url": conn["site_url"] + url, "status": status, "pr_url": ch.get("pr_url")}


def cancel(key: str, cid: str) -> dict:
    with g._ws(key) as ws:
        sr = _sr(ws)
        ch, conn = sr["changes"].get(cid), sr.get("conn")
        if not ch:
            raise HTTPException(404, "No such change")
        if ch["state"] not in PRE_MERGE + ("checks_failed", "failed"):
            raise HTTPException(409, "Only a change that is not merged yet can be cancelled; roll it back instead")
        pr, branch = ch.get("pr"), ch["branch"]
        _set(ch, "cancelled", "Cancelled; the pull request was closed and its branch deleted")
        ch["v"] = ch.get("v", 0) + 1
    if pr and conn:
        try:
            git(conn, g._keys_for_ws(key)).close(pr, branch)
        except RepoError as e:
            with g._ws(key) as ws:
                _log(_sr(ws)["changes"][cid], f"Close the pull request by hand: {e}")
    return _sr(g._read(key))["changes"][cid]


# ================================================================ HTTP API


def _conn_out(conn: dict | None, k: dict) -> dict | None:
    if not conn:
        return None
    return {**conn, "git_token": bool(k.get("SITE_GIT_TOKEN")), "host_token": bool(k.get("SITE_HOST_TOKEN"))}


def _change_out(ch: dict) -> dict:
    return {kk: v for kk, v in ch.items() if kk not in ("files", "baseline")} | {
        "files": [{"path": f["path"], "action": "delete" if f["content"] is None else "update" if f["existed"] else "create"} for f in ch["files"]]}


@router.get("/api/site-repo")
def repo_get(req: Request):
    sr = _sr(g._read(g._key(req)))
    changes = sorted(sr["changes"].values(), key=lambda c: c["created_at"], reverse=True)[:100]
    return {"connection": _conn_out(sr.get("conn"), srv.keys_for(req)), "hosts": HOSTS, "changes": [_change_out(c) for c in changes]}


def _site(u: str) -> str:
    p = urlsplit(str(u or "").strip())
    if p.scheme not in ("http", "https") or not p.hostname:
        raise HTTPException(422, "Site URL must look like https://example.com")
    return f"{p.scheme}://{p.netloc}".rstrip("/")


@router.post("/api/site-repo/connect")
def repo_connect(req: Request, body: dict = Body(...)):
    """{provider, repo, token?, api_base?, branch?, site_url, host, host_project?, host_token?, host_team?,
    auto_merge?, merge_method?, allow_no_checks?, blog_dir?, blog_ext?, blog_url?} -> connection + what was found"""
    key, co_pr = g._key(req), srv.ids(req)
    provider, repo = body.get("provider"), str(body.get("repo") or "").strip().strip("/").removesuffix(".git")
    if provider not in PROVIDERS:
        raise HTTPException(422, "provider must be github or gitlab")
    if not re.fullmatch(r"[\w.-]+(/[\w.-]+)+", repo) or (provider == "github" and repo.count("/") != 1):
        raise HTTPException(422, "repo must be owner/name (GitLab: group/subgroup/name)")
    api_base = str(body.get("api_base") or "").strip().rstrip("/")
    if api_base:
        try:  # the token is sent there: never to a private or internal address
            if not api_base.startswith("https://"):
                raise UnsafeURL("not https")
            resolve_public(urlsplit(api_base).hostname or "", 443, system_resolver)
        except (UnsafeURL, OSError) as e:
            raise HTTPException(422, "A custom API address must be a public https:// address") from e
    host = body.get("host") or "other"
    if host not in HOSTS:
        raise HTTPException(422, "host must be one of " + ", ".join(HOSTS))
    hp = str(body.get("host_project") or "").strip()
    if host != "other" and not hp:
        raise HTTPException(422, "Give the host's project / site / service id")
    if host == "cloudflare" and hp.count("/") != 1:
        raise HTTPException(422, "Cloudflare Pages project as ACCOUNT_ID/PROJECT_NAME")
    policy, method = body.get("auto_merge") or "content", body.get("merge_method") or "squash"
    if policy not in ("content", "all", "none") or method not in ("squash", "merge", "rebase"):
        raise HTTPException(422, "auto_merge must be content|all|none and merge_method squash|merge|rebase")
    k = srv.keys_for(req)
    app_inst = None
    if body.get("auth") == "app":  # only an installation GitHub confirmed for this project's team (github_app.callback)
        import github_app
        mine = {int(i["id"]) for i in (_sr(g._read(key)).get("gh_installations") or [])}
        try:
            app_inst = int(body.get("installation_id") or 0)
        except (TypeError, ValueError):
            app_inst = 0
        if provider != "github" or app_inst not in mine:
            raise HTTPException(403, "Install the Papermark GitHub App on that account first (Connect with GitHub)")
        try:
            app_tok, perms = github_app.token(app_inst, repo)
        except github_app.AppError as e:
            raise HTTPException(400, str(e)) from e
        if miss := github_app.missing_permissions(perms):
            raise HTTPException(400, "The GitHub App needs these permissions (accept them on GitHub): " + ", ".join(miss))
    tokens = {"SITE_GIT_TOKEN": "" if app_inst else str(body.get("token") or "").strip() or k.get("SITE_GIT_TOKEN", ""),
              "SITE_HOST_TOKEN": str(body.get("host_token") or "").strip() or (k.get("SITE_HOST_TOKEN", "") if host != "other" else "")}
    if not tokens["SITE_GIT_TOKEN"] and not app_inst:
        raise HTTPException(422, "Give an access token for the repo, or connect with the GitHub App")
    if host != "other" and not tokens["SITE_HOST_TOKEN"]:
        raise HTTPException(422, "Give an API token for the host")
    conn = {"provider": provider, "repo": repo, "api_base": api_base, "site_url": _site(body.get("site_url")), "host": host,
            "host_project": hp, "host_team": str(body.get("host_team") or "").strip(), "auto_merge": policy, "merge_method": method,
            "allow_no_checks": bool(body.get("allow_no_checks")), "connected_at": _now_iso()}
    if app_inst:
        conn.update(auth="app", installation_id=app_inst, api_base="")
    try:
        gp = GitHub(conn, app_tok) if app_inst else PROVIDERS[provider](conn, tokens["SITE_GIT_TOKEN"])
        info = gp.info()
        if not info["push"] and not app_inst:  # an app token's rights were checked above (repo permissions are per user)
            raise HTTPException(400, "This token can read the repo but cannot push branches: it needs write access to contents and pull requests")
        conn["branch"] = str(body.get("branch") or "").strip() or info["default_branch"]
        conn["repo_url"] = info["url"]
        head = gp.head(conn["branch"])
        found = {"checks": len(gp.checks(head))}
        if host != "other":
            found["live_deploy"] = host_live(conn, tokens)
        if body.get("blog_dir"):
            d = check_path(str(body["blog_dir"]).strip("/"))
            names = sorted(n for n in gp.ls(d, head) if n.endswith((".md", ".mdx")))
            fm, keys = _frontmatter(gp.read(f"{d}/{names[-1]}", head) or "") if names else ("yaml", {})
            conn["blog"] = {"dir": d, "ext": body.get("blog_ext") or (names[-1].rsplit(".", 1)[-1] if names else "md"), "fm": fm, "keys": keys,
                            "dated": d.endswith("_posts"), "url": "/" + d.rsplit("/", 1)[-1].lstrip("_") + "/{slug}", "sample": f"{d}/{names[-1]}" if names else ""}
        else:
            conn["blog"] = detect_blog(gp, head)
    except RepoError as e:
        raise HTTPException(400, str(e)) from e
    if conn["blog"]:
        if body.get("blog_ext") in ("md", "mdx"):
            conn["blog"]["ext"] = body["blog_ext"]
        if body.get("blog_url"):
            u = str(body["blog_url"]).strip()
            if not u.startswith("/") or "{slug}" not in u or re.search(r"\{(?!(slug|yyyy|mm|dd)\})", u) or re.search(r"\s", u):
                raise HTTPException(422, "The post URL pattern must start with / and contain {slug}, e.g. /blog/{slug}")
            conn["blog"]["url"] = u
    s = srv.store()
    level, owner = ("project", srv.pkey(*co_pr)) if co_pr[1] else ("company", co_pr[0])
    if not owner:
        raise HTTPException(400, "no company/project id")
    bucket = s[level].setdefault(owner, {})
    for name, v in tokens.items():
        if v:
            bucket[name] = v
        else:
            bucket.pop(name, None)
    srv.save_store(s)
    with g._ws(key) as ws:
        _sr(ws)["conn"] = conn
    warn = [] if found["checks"] else ["No CI or preview build ran on the latest commit: changes will wait for a person to approve them"]
    if not conn["blog"]:
        warn.append("No posts folder found: set it to publish blog posts here")
    return {"connection": _conn_out(conn, tokens), "found": found, "warnings": warn}


@router.post("/api/site-repo/disconnect")
def repo_disconnect(req: Request):
    key, (co, pr) = g._key(req), srv.ids(req)
    with g._ws(key) as ws:
        sr = _sr(ws)
        if any(c["state"] in ACTIVE and c["state"] not in PRE_MERGE for c in sr["changes"].values()):
            raise HTTPException(409, "A change is merging, deploying or rolling back: wait for it to finish")
        for c in sr["changes"].values():
            if c["state"] in PRE_MERGE:
                _set(c, "cancelled", "Cancelled: the repo was disconnected (its pull request stays open on the repo)")
        sr["conn"] = None
    s = srv.store()
    for name in ("SITE_GIT_TOKEN", "SITE_HOST_TOKEN"):
        s["project" if pr else "company"].get(srv.pkey(co, pr) if pr else co, {}).pop(name, None)
    srv.save_store(s)
    return {"ok": True}


@router.post("/api/site-repo/changes")
def changes_create(req: Request, body: dict = Body(...)):
    """{title, summary?, edits:[{path, content} | {path, find, replace} | {path, delete}], verify?:[{path, contains}]}"""
    ch = create_change(g._key(req), "code", body.get("title"), body.get("edits"), body.get("verify"), summary=str(body.get("summary") or "")[:2000])
    return _change_out(ch)


def _get(key: str, cid: str) -> dict:
    ch = _sr(g._read(key))["changes"].get(cid)
    if not ch:
        raise HTTPException(404, "No such change")
    return ch


@router.get("/api/site-repo/changes/{cid}")
def changes_one(req: Request, cid: str):
    key = g._key(req)
    ch = _get(key, cid)
    if ch["state"] in ACTIVE and _clock() - ch.get("t_tick", 0) > 10:  # also moves on when the background thread is off
        ch = advance(key, cid) or _get(key, cid)
    return _change_out(ch)


def _transition(key: str, cid: str, allowed: tuple, state: str, msg: str, **extra) -> dict:
    with g._ws(key) as ws:
        ch = _sr(ws)["changes"].get(cid)
        if not ch:
            raise HTTPException(404, "No such change")
        if ch["state"] not in allowed:
            raise HTTPException(409, f"Not possible while the change is {ch['state'].replace('_', ' ')}")
        ch.update(extra, v=ch.get("v", 0) + 1, errors=0, reason="")
        _set(ch, state, msg)
    return advance(key, cid) or _get(key, cid)


@router.post("/api/site-repo/changes/{cid}/approve")
def changes_approve(req: Request, cid: str):
    """A person approves the merge. Failed checks still block it; missing checks do not."""
    key = g._key(req)
    if _paused(key):
        raise HTTPException(409, "Publishing is paused by workspace governance")
    who = accounts.current(req).get("email", "operator")
    return _change_out(_transition(key, cid, ("awaiting_approval",), "merging", f"Approved by {who}", approved=True, approved_by=who, approved_sha=_get(key, cid).get("head_sha")))


@router.post("/api/site-repo/changes/{cid}/retry")
def changes_retry(req: Request, cid: str):
    """Re-check a change whose checks failed (after the client fixed or re-ran CI), or retry one that gave up."""
    key = g._key(req)
    ch = _get(key, cid)
    back = "queued" if not ch.get("pr") else "checks" if not ch.get("merge_sha") else None
    if not back:
        raise HTTPException(409, "This change is already merged: roll it back instead")
    return _change_out(_transition(key, cid, ("checks_failed", "failed"), back, "Retrying", t_pr=_clock()))


@router.post("/api/site-repo/changes/{cid}/cancel")
def changes_cancel(req: Request, cid: str):
    return _change_out(cancel(g._key(req), cid))


@router.post("/api/site-repo/changes/{cid}/rollback")
def changes_rollback(req: Request, cid: str):
    """Undo a merged change by hand with a revert PR. The host is not rolled back: later deploys may have shipped other work."""
    return _change_out(_transition(g._key(req), cid, ("done", "unverified", "rollback_failed"), "rolling_back",
                                   "Rollback requested", revert_pr=None, rb_host=False))
