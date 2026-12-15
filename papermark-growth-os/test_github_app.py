"""GitHub App connection: python -m pytest test_github_app.py -q   (no network: GitHub is a fake that verifies the app JWT)"""

import base64
import json
from urllib.parse import parse_qs, urlsplit

import github_app
import growth_routes as g
import httpx
import pytest
import server
import site_repo as sr
import test_site_repo
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from test_site_repo import DRAFT, KEY, SITE, H, _resp, change

env = test_site_repo.env  # the shared fixture: fake GitHub, Vercel and live site

KEY_PEM = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY_PEM.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
APP = {"GITHUB_APP_ID": "123", "GITHUB_APP_SLUG": "papermark-test", "GITHUB_APP_CLIENT_ID": "Iv1.abc", "GITHUB_APP_CLIENT_SECRET": "shh",
       "GITHUB_APP_PRIVATE_KEY": PEM.replace("\n", "\\n"), "PUBLIC_URL": "https://app.papermark.test"}


def _jwt_ok(auth: str) -> bool:
    head, body, sig = auth.removeprefix("Bearer ").split(".")
    pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
    KEY_PEM.public_key().verify(pad(sig), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())  # raises if forged
    claims = json.loads(pad(body))
    return claims["iss"] == "123" and claims["exp"] - claims["iat"] <= 600


@pytest.fixture
def app(env, monkeypatch):
    monkeypatch.setattr(server, "env_keys", lambda: dict(APP))
    github_app._tokens.clear()
    st = {"installs": [], "perms": {"contents": "write", "pull_requests": "write", "checks": "read"}, "minted": [], "gone": False}
    repo_call = httpx.request

    def request(method, url, headers=None, **kw):
        u = urlsplit(url)
        if u.hostname == "github.com" and u.path == "/login/oauth/access_token":
            ok = kw["data"]["code"] == "good" and kw["data"]["client_secret"] == "shh"
            return _resp(method, url, 200, {"access_token": "ghu_user"} if ok else {"error": "bad_verification_code"})
        if u.path.startswith("/app/installations/"):
            assert _jwt_ok(headers["Authorization"])
            if st["gone"]:
                return _resp(method, url, 404, {"message": "Not Found"})
            st["minted"].append(kw.get("json"))
            return _resp(method, url, 201, {"token": "ghs_inst", "expires_at": "2099-01-01T00:00:00Z", "permissions": st["perms"]})
        if u.path == "/user/installations":
            assert headers["Authorization"] == "Bearer ghu_user"
            return _resp(method, url, 200, {"installations": [{"id": i, "account": {"login": "acme"}} for i in st["installs"]]})
        if u.path == "/user":
            return _resp(method, url, 200, {"login": "jo-at-acme"})
        if u.path == "/installation/repositories":
            assert headers["Authorization"] == "Bearer ghs_inst"
            return _resp(method, url, 200, {"repositories": [{"full_name": "acme/site"}, {"full_name": "acme/Blog"}]})
        if u.hostname == "api.github.com":  # every repo call is made with the app's installation token
            assert headers["Authorization"] == "Bearer ghs_inst", headers["Authorization"]
        return repo_call(method, url, headers=headers, **kw)

    monkeypatch.setattr(httpx, "request", request)
    return st


def _go(c, url):
    r = c.get(url, follow_redirects=False)
    assert r.status_code in (302, 307), r.text
    return r.headers["location"]


def _q(url, k):
    return parse_qs(urlsplit(url).query)[k][0]


def install(env, app):
    loc = _go(env.c, "/api/site-repo/github/install?company=co1&project=p1&back=http://testserver/app")
    assert loc.startswith("https://github.com/login/oauth/authorize?") and _q(loc, "client_id") == "Iv1.abc"
    assert _q(loc, "redirect_uri") == "https://app.papermark.test/api/site-repo/github/callback"
    state = _q(loc, "state")
    # signed in, but the app is on none of their accounts: sent to install it
    loc = _go(env.c, f"/api/site-repo/github/callback?code=good&state={state}")
    assert loc.startswith("https://github.com/apps/papermark-test/installations/new?")
    state2 = _q(loc, "state")
    app["installs"] = [42]
    # GitHub's setup redirect carries installation_id but no proof of who installed it: sign in again
    loc = _go(env.c, f"/api/site-repo/github/callback?installation_id=999&setup_action=install&state={state2}")
    assert loc.startswith("https://github.com/login/oauth/authorize?")
    loc = _go(env.c, f"/api/site-repo/github/callback?code=good&state={state2}")
    assert loc == "http://testserver/app?github=ok#setup"


def test_install_flow_trusts_only_what_github_confirms(env, app):
    assert env.c.get("/api/site-repo/github", headers=H).json()["installations"] == []
    install(env, app)
    insts = sr._sr(g._read(KEY))["gh_installations"]
    assert [(i["id"], i["account"], i["by"]) for i in insts] == [(42, "acme", "jo-at-acme")]  # not the 999 from the URL
    s = env.c.get("/api/site-repo/github", headers=H).json()
    assert s["configured"] and s["installations"][0]["repos"] == ["acme/Blog", "acme/site"]
    assert s["manage_url"] == "https://github.com/apps/papermark-test/installations/new"


def test_connect_with_app_and_ship_a_post(env, app):
    install(env, app)
    r = env.c.post("/api/site-repo/connect", headers=H, json={"provider": "github", "auth": "app", "installation_id": 42, "repo": "acme/site",
                                                             "site_url": SITE, "host": "vercel", "host_project": "prj_1", "host_token": "vc"})
    assert r.status_code == 200, r.text
    assert r.json()["connection"]["auth"] == "app" and "SITE_GIT_TOKEN" not in server.store()["project"]["co1::p1"]
    assert {"repositories": ["site"]} in app["minted"]  # the token is narrowed to the one repo
    pub = env.c.post("/api/blog-engine/publish", headers=H, json={"destination": "repo", "mode": "publish", "draft": DRAFT}).json()
    env.tick(5)
    assert change(env, pub["remote_id"])["state"] == "done" and "src/content/blog/pick-tiles.md" in env.gh.files()
    assert len([m for m in app["minted"] if m == {"repositories": ["site"]}]) == 1  # one token, reused from cache


def test_forged_or_stale_access_is_refused(env, app, monkeypatch):
    install(env, app)
    body = {"provider": "github", "auth": "app", "repo": "acme/site", "site_url": SITE, "host": "other"}
    r = env.c.post("/api/site-repo/connect", headers=H, json={**body, "installation_id": 999})  # someone else's installation
    assert r.status_code == 403
    other = {"X-Company": "co2", "X-Project": "p9"}  # another project never installed it
    assert env.c.post("/api/site-repo/connect", headers=other, json={**body, "installation_id": 42}).status_code == 403
    loc = _go(env.c, "/api/site-repo/github/install?company=co1&project=p1&back=http://testserver/app")
    state = _q(loc, "state")
    raw, mac = state.split(".")
    forged = base64.urlsafe_b64encode(json.dumps({"k": "victim::p", "b": "http://testserver/app", "t": 9e12, "n": 0}).encode()).decode().rstrip("=")
    assert _go(env.c, f"/api/site-repo/github/callback?code=good&state={forged}.{mac}") == "/?github=expired#setup"
    with monkeypatch.context() as m:  # 9e12: long after the state's 15 minutes
        m.setattr(github_app.time, "time", lambda: 9e12)
        assert _go(env.c, f"/api/site-repo/github/callback?code=good&state={state}") == "/?github=expired#setup"
    assert _go(env.c, "/api/site-repo/github/install?back=https://evil.test/x").startswith("https://github.com/login")
    assert github_app._unsign(github_app.config(), _q(_go(env.c, "/api/site-repo/github/install?back=https://evil.test/x"), "state"))["b"] == "/"


def test_missing_permissions_and_uninstall(env, app):
    install(env, app)
    app["perms"] = {"contents": "read", "pull_requests": "write"}
    r = env.c.post("/api/site-repo/connect", headers=H, json={"provider": "github", "auth": "app", "installation_id": 42, "repo": "acme/site",
                                                             "site_url": SITE, "host": "other"})
    assert r.status_code == 400 and "contents: write" in r.json()["detail"]
    app["perms"] = {"contents": "write", "pull_requests": "write"}
    github_app._tokens.clear()
    assert env.c.post("/api/site-repo/connect", headers=H, json={"provider": "github", "auth": "app", "installation_id": 42, "repo": "acme/site",
                                                                "site_url": SITE, "host": "other"}).status_code == 200
    env.gh.check_state = "pending"
    cid = env.c.post("/api/blog-engine/publish", headers=H, json={"destination": "repo", "mode": "publish", "draft": DRAFT}).json()["remote_id"]
    app["gone"] = True  # the client uninstalls the app mid-way
    github_app._tokens.clear()
    env.tick(2)
    ch = change(env, cid)
    assert ch["state"] == "checks" and "no longer installed" in ch["log"][-1]["msg"] and not env.gh.pulls[1]["merged"]


def test_not_configured(env):
    assert env.c.get("/api/site-repo/github", headers=H).json() == {"configured": False}
    assert _go(env.c, "/api/site-repo/github/install?back=http://testserver/app") == "http://testserver/app?github=notsetup#setup"
