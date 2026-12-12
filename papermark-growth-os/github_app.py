"""Connect a client's GitHub repo by installing the Papermark GitHub App: no tokens to copy, access limited to the repos
the client picks, short-lived (1 hour) tokens, and pull requests authored by the app instead of a person.

One app per Papermark server. Register it once (github.com → Settings → Developer settings → GitHub Apps → New):
  Callback URL and Setup URL: {PUBLIC_URL}/api/site-repo/github/callback   ("Redirect on update" on)
  Repository permissions: Contents RW, Pull requests RW, Checks R, Commit statuses R, Deployments R, Metadata R
  Webhook: off.   Then put in .env (or the host's environment):
  GITHUB_APP_ID, GITHUB_APP_SLUG, GITHUB_APP_CLIENT_ID, GITHUB_APP_CLIENT_SECRET, GITHUB_APP_PRIVATE_KEY (the .pem; "\\n" escapes ok)

Install flow: /install signs a state and sends the browser to GitHub sign-in; /callback learns who the person is and
lists only the installations GitHub says THEY can access. An installation id from the URL alone is never trusted:
anyone could paste another company's id there.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import time
from urllib.parse import urlencode

import growth_routes as g
import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

router = APIRouter()
srv = None  # server module, set by server.py
API = "https://api.github.com"
H = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
STATE_TTL = 15 * 60
NEED = {"contents": "write", "pull_requests": "write"}  # without these nothing can be shipped
_tokens: dict[tuple, tuple[str, float, dict]] = {}  # (installation, repo) -> (token, expires, permissions)
_tok_lock = threading.Lock()


class AppError(Exception):
    pass


def config() -> dict | None:
    k = srv.env_keys()
    c = {n: k.get("GITHUB_APP_" + n.upper(), "").strip() for n in ("id", "slug", "client_id", "client_secret", "private_key")}
    if not all(c.values()):
        return None
    c["private_key"] = c["private_key"].replace("\\n", "\n")
    c["base"] = (k.get("PUBLIC_URL") or "").rstrip("/")
    return c


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def app_jwt(c: dict, now: float | None = None) -> str:
    """RS256 JWT that authenticates as the app itself (valid 10 min; iat backdated for clock drift)."""
    now = int(now or time.time())
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps({"iat": now - 60, "exp": now + 540, "iss": c["id"]}).encode())
    key = serialization.load_pem_private_key(c["private_key"].encode(), password=None)
    sig = key.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{head}.{body}.{_b64(sig)}"


def _call(method: str, url: str, what: str, **kw) -> httpx.Response:
    try:
        return httpx.request(method, url, timeout=30, **kw)
    except httpx.HTTPError as e:
        raise AppError(f"{what}: could not reach GitHub ({type(e).__name__})") from e


def token(installation: int, repo: str | None = None) -> tuple[str, dict]:
    """(installation token, its permissions), cached until 5 minutes before it expires. With repo ("owner/name")
    the token is narrowed to that one repository."""
    c = config()
    if not c:
        raise AppError("The GitHub App is not set up on this Papermark server")
    ck = (int(installation), repo)
    with _tok_lock:
        hit = _tokens.get(ck)
        if hit and hit[1] - 300 > time.time():
            return hit[0], hit[2]
    body = {"repositories": [repo.split("/", 1)[1]]} if repo else {}
    r = _call("POST", f"{API}/app/installations/{int(installation)}/access_tokens", "GitHub App token",
              headers={**H, "Authorization": "Bearer " + app_jwt(c)}, json=body)
    if r.status_code == 404:
        raise AppError("The Papermark GitHub App is no longer installed on that account: install it again")
    if r.status_code == 403:
        raise AppError("The Papermark GitHub App installation is suspended on that account")
    if r.status_code == 422 and repo:
        raise AppError(f"The Papermark GitHub App has no access to {repo}: add the repo in the app's settings on GitHub")
    if r.status_code >= 400:
        raise AppError(f"GitHub App token: HTTP {r.status_code} {r.text[:200]}")
    j = r.json()
    exp = time.time() + 3300  # GitHub tokens live 60 min; expires_at is authoritative but this is safely inside it
    with _tok_lock:
        _tokens[ck] = (j["token"], exp, j.get("permissions") or {})
    return j["token"], j.get("permissions") or {}


def missing_permissions(perms: dict) -> list[str]:
    return [f"{p.replace('_', ' ')}: {lvl}" for p, lvl in NEED.items() if perms.get(p) != lvl]


def repos(installation: int) -> list[str]:
    tok, _ = token(installation)
    out = []
    for page in range(1, 4):  # ponytail: first 300 repos; an agency client with more would need search
        r = _call("GET", f"{API}/installation/repositories", "Listing repos", headers={**H, "Authorization": "Bearer " + tok},
                  params={"per_page": 100, "page": page})
        if r.status_code >= 400:
            raise AppError(f"Listing repos: HTTP {r.status_code}")
        batch = [x["full_name"] for x in r.json().get("repositories", [])]
        out += batch
        if len(batch) < 100:
            break
    return sorted(out, key=str.lower)


# ================================================================ signed state (survives restarts, works across processes)


def _sign(c: dict, data: dict) -> str:
    raw = _b64(json.dumps(data, separators=(",", ":")).encode())
    mac = hmac.new(("papermark-gh-state:" + c["client_secret"]).encode(), raw.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{raw}.{mac}"


def _unsign(c: dict, s: str) -> dict | None:
    raw, _, mac = (s or "").partition(".")
    good = hmac.new(("papermark-gh-state:" + c["client_secret"]).encode(), raw.encode(), hashlib.sha256).hexdigest()[:32]
    if not raw or not hmac.compare_digest(mac, good):
        return None
    d = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    return d if d.get("t", 0) > time.time() else None


def _authorize_url(c: dict, req: Request, state: str) -> str:
    return "https://github.com/login/oauth/authorize?" + urlencode(
        {"client_id": c["client_id"], "state": state, "redirect_uri": _callback(c, req), "allow_signup": "false"})


def _callback(c: dict, req: Request) -> str:
    return (c["base"] or str(req.base_url).rstrip("/")) + "/api/site-repo/github/callback"


def _ws_key(company: str, project: str) -> str:
    return f"{company or 'default'}::{project or 'default'}"


# ================================================================ routes


@router.get("/api/site-repo/github")
def status(req: Request):
    """Is the app set up on this server, and which accounts/repos has this project's team installed it on."""
    c = config()
    if not c:
        return {"configured": False}
    insts = (g._read(g._key(req)).get("site_repo") or {}).get("gh_installations") or []
    out = []
    for i in insts:
        try:
            out.append({**i, "repos": repos(i["id"])})
        except AppError as e:
            out.append({**i, "repos": [], "error": str(e)})
    return {"configured": True, "slug": c["slug"], "manage_url": f"https://github.com/apps/{c['slug']}/installations/new", "installations": out}


@router.get("/api/site-repo/github/install")
def install(req: Request, company: str = "", project: str = "", back: str = ""):
    back = srv._gback(req, back)
    c = config()
    if not c:
        return RedirectResponse(back + "?github=notsetup#setup")
    state = _sign(c, {"k": _ws_key(company, project), "b": back, "t": time.time() + STATE_TTL, "n": 0})
    return RedirectResponse(_authorize_url(c, req, state))


@router.get("/api/site-repo/github/callback")
def callback(req: Request, state: str = "", code: str = "", error: str = "", installation_id: str = "", setup_action: str = ""):
    c = config()
    st = _unsign(c, state) if c else None
    if not st:
        return RedirectResponse("/?github=expired#setup")
    back = st["b"]
    if error:
        return RedirectResponse(back + "?github=cancelled#setup")
    if not code:  # back from the install page: now find out who installed it
        return RedirectResponse(_authorize_url(c, req, state))
    r = _call("POST", "https://github.com/login/oauth/access_token", "GitHub sign-in", headers={"Accept": "application/json"},
              data={"client_id": c["client_id"], "client_secret": c["client_secret"], "code": code, "redirect_uri": _callback(c, req)})
    user_tok = r.json().get("access_token") if r.status_code == 200 else None
    if not user_tok:
        return RedirectResponse(back + "?github=error#setup")
    uh = {**H, "Authorization": "Bearer " + user_tok}
    found = []
    for page in range(1, 4):
        j = _call("GET", f"{API}/user/installations", "Listing installations", headers=uh, params={"per_page": 100, "page": page}).json()
        found += [{"id": i["id"], "account": i["account"]["login"]} for i in j.get("installations", [])]
        if len(j.get("installations", [])) < 100:
            break
    if not found:  # signed in but the app is on none of their accounts yet: install it, then come back here
        if st["n"] >= 2:
            return RedirectResponse(back + "?github=noinstall#setup")
        nxt = _sign(c, {**st, "n": st["n"] + 1})
        return RedirectResponse(f"https://github.com/apps/{c['slug']}/installations/new?" + urlencode({"state": nxt}))
    who = _call("GET", f"{API}/user", "Reading the GitHub user", headers=uh).json().get("login", "")
    at = g._now()
    with g._ws(st["k"]) as ws:
        # what GitHub says this person can access right now replaces the old list
        ws.setdefault("site_repo", {"conn": None, "changes": {}})["gh_installations"] = [{**i, "by": who, "at": at} for i in found]
    return RedirectResponse(back + "?github=ok#setup")
