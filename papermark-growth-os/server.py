"""Papermark local backend: serves the app + Google Search Console, Semrush, Ahrefs, DataForSEO, and ASV (sve) engine.

Run:  ..\\.venv\\Scripts\\python server.py   ->  http://127.0.0.1:8787
Server-wide keys can go in .env next to this file (same names as the app's API keys page).
Free audit at /audit uses PSI_KEY for shared PageSpeed quota. Set FREE_AUDIT_SIGNING_KEY for deployments that share reports.
"""
import base64, csv, io, json, os, re, secrets, threading, time
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlsplit

import accounts
import db
import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from starlette.datastructures import Headers
from sve.net import UnsafeURL, resolve_public, system_resolver

HERE = Path(__file__).parent
KEYS_FILE = HERE / "data" / "keys.json"  # ponytail: plain JSON on this machine; move to a secret store if it ever leaves localhost
ONBOARD_MAP = {"semrush": "SEMRUSH_KEY", "ahrefs": "AHREFS_KEY", "gsc": "GSC_SITE", "ga4": "GA4_PROPERTY"}

def env_keys():
    """Server-wide settings: the process environment (how hosts like Render pass them), with .env filling in anything it
    doesn't set. An empty variable counts as not set."""
    out = {}
    f = HERE / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"')
    return out | {k: v for k, v in os.environ.items() if v}

def pkey(co, pr):
    """A project's key bucket. Project ids are only unique within a company, so the bucket carries both."""
    return f"{co}::{pr}"

def store():
    if db.enabled():
        s = db.load("keys", KEYS_FILE) or {"company": {}, "project": {}}
    else:
        s = json.loads(KEYS_FILE.read_text(encoding="utf-8")) if KEYS_FILE.exists() else {"company": {}, "project": {}}
    if any("::" not in p for p in s["project"]):
        _migrate_keys(s)
    return s

def _migrate_keys(s):
    """Buckets saved before 2026-12-15 sit under the bare project id, which two companies could share. Each moves to
    company::project for every company that has that project id (each read it before), or to ::id if none does."""
    owners = {}
    for a in (state_get()["root"] or {}).get("agencies") or []:
        for p in a.get("projects") or []:
            owners.setdefault(p.get("id"), []).append(a.get("id"))
    for pr in [p for p in s["project"] if "::" not in p]:
        keys = s["project"].pop(pr)
        for co in owners.get(pr) or [""]:
            s["project"][pkey(co, pr)] = {**keys, **s["project"].get(pkey(co, pr), {})}
    save_store(s)

def save_store(s):
    if db.enabled():
        return db.save("keys", s)
    KEYS_FILE.parent.mkdir(exist_ok=True)
    KEYS_FILE.write_text(json.dumps(s, indent=1), encoding="utf-8")

def ids(req: Request):
    return req.headers.get("x-company", ""), req.headers.get("x-project", "")

WP_LOGIN = ("WP_URL", "WP_USER", "WP_APP_PASSWORD")

def merged_keys(co, pr):
    """Project keys override company keys, which override server (.env) keys. A WordPress login is one unit, taken whole
    from the most specific level that sets WP_URL: a project's (client-settable) address never gets the agency's password."""
    s = store()
    levels = [env_keys(), s["company"].get(co, {}), s["project"].get(pkey(co, pr), {})]
    k = {n: v for lv in levels for n, v in lv.items() if n not in WP_LOGIN}
    wp = next((lv for lv in reversed(levels) if lv.get("WP_URL")), {})
    return k | {n: wp[n] for n in WP_LOGIN if wp.get(n)}

def keys_for(req: Request):
    return merged_keys(*ids(req))

def wp_base(k):
    """The WordPress site to call, only if it is an https address on the public internet: WP_URL is client-settable, and
    the server sends a login there. ponytail: checked at call time; httpx resolves again (DNS rebinding window), pin
    the IP with sve's AdapterHTTP if that matters."""
    base = need(k, "WP_URL").strip().rstrip("/")
    p = urlsplit(base)
    try:
        if p.scheme != "https" or not p.hostname or p.username or p.password:
            raise UnsafeURL("not https")
        resolve_public(p.hostname, p.port or 443, system_resolver)
    except (UnsafeURL, OSError):
        raise HTTPException(400, "WP_URL must be the https address of a public WordPress site") from None
    return base

def client_keys(req: Request):
    """A client login's keys: only their project's own, never the company's or the server's."""
    return store()["project"].get(pkey(*ids(req)), {})

def need(k, name):
    if not k.get(name):
        raise HTTPException(400, f"{name} is not set — add it in API keys")
    return k[name]

def country(k):
    return (k.get("SEO_COUNTRY") or "au").lower()  # AU site by default

app = FastAPI()

# ---------------- keys ----------------
def mask(k, v):
    return v if k in ("GSC_SITE", "GA4_PROPERTY", "GOOGLE_EMAIL", "WP_URL", "SEO_COUNTRY", "DATAFORSEO_LOCATIONS") else "…" + v[-4:]

@app.get("/api/keys/status")
def keys_status(req: Request):
    co, pr = ids(req)
    s = store()
    if accounts.current(req)["role"] == "client":  # a client sees only the tools they connected, never ours
        return {"company": {}, "project": {k: mask(k, v) for k, v in s["project"].get(pkey(co, pr), {}).items()}, "server": []}
    return {
        "company": {k: mask(k, v) for k, v in s["company"].get(co, {}).items()},
        "project": {k: mask(k, v) for k, v in s["project"].get(pkey(co, pr), {}).items()},
        "server": sorted(k for k, v in env_keys().items() if v and k.endswith(("_KEY", "_SITE", "_ACCOUNT", "_PROPERTY", "_COUNTRY"))),
    }

@app.post("/api/keys")
async def keys_save(req: Request):
    body = await req.json()
    co, pr = ids(req)
    if "level" in body:
        level, keys = body["level"], body.get("keys") or {}
    else:  # onboarding form: {project, keys:{semrush, ahrefs, gsc, ...}}
        level, pr = "project", body.get("project") or pr
        keys = {ONBOARD_MAP[k]: v for k, v in (body.get("keys") or {}).items() if k in ONBOARD_MAP and v}
    if accounts.current(req)["role"] == "client":  # only the project in the (already checked) X-Project header
        level, pr = "project", ids(req)[1]
        if bad := sorted(set(keys) - accounts.CLIENT_KEYS):
            raise HTTPException(403, "Not available on a client login: " + ", ".join(bad))
        # a new site address with the old login would send that login (maybe the agency's) to the new address
        if keys.get("WP_URL") and str(keys["WP_URL"]).strip() != client_keys(req).get("WP_URL") and not (keys.get("WP_USER") and keys.get("WP_APP_PASSWORD")):
            raise HTTPException(422, "Enter the username and application password again when you change the site address")
    owner = co if level == "company" else pr and pkey(co, pr)
    if not owner:
        raise HTTPException(400, "no company/project id")
    if keys.get("GSC_SERVICE_ACCOUNT"):
        google_credentials(keys["GSC_SERVICE_ACCOUNT"])
    s = store()
    bucket = s["company" if level == "company" else "project"].setdefault(owner, {})
    for k, v in keys.items():
        if v:
            bucket[k] = str(v).strip()
        else:
            bucket.pop(k, None)
    save_store(s)
    return {"ok": True}

# ---------------- workspace state: companies, projects, tasks (the browser keeps a copy; this is the source of truth) ----------------
STATE_FILE = HERE / "data" / "workspace_root.json"
STATE_MAX = 50 * 1024 * 1024  # with DATABASE_URL each project is its own row; without it, one JSON file

@app.get("/api/state")
def state_get(req: Request = None):
    if req is not None:  # a client sees only their own projects
        j, user = state_get(), accounts.current(req)
        return {**j, "root": accounts.scope_root(j["root"], user), "role": user["role"]}
    if db.enabled():
        root = db.load("root", STATE_FILE)
        return {"root": root, "savedAt": (root or {}).get("savedAt", 0)}
    if not STATE_FILE.exists():
        return {"root": None, "savedAt": 0}
    root = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"root": root, "savedAt": root.get("savedAt", 0)}

def _dupes(root):
    """Company ids, and company::project ids, used more than once: each keys a workspace, its keys and a client's access."""
    seen, out = set(), set()
    for a in (root or {}).get("agencies") or []:
        for k in [str(a.get("id"))] + [f"{a.get('id')}::{p.get('id')}" for p in a.get("projects") or []]:
            (out if k in seen else seen).add(k)
    return out

@app.post("/api/state")
async def state_put(req: Request):
    """Saves one tab's changes, project by project (see _merge). The server sets savedAt and each project's rev."""
    raw = await req.body()
    if len(raw) > STATE_MAX:
        raise HTTPException(413, "Workspace is larger than 50 MB")
    root = json.loads(raw)
    if not isinstance(root, dict) or not isinstance(root.get("agencies"), list):
        raise HTTPException(422, "Not a workspace")
    return await run_in_threadpool(_state_write, root, accounts.current(req))

_state_lock = threading.Lock()  # ponytail: one process (the scheduler already needs that); a second needs a DB row lock here
_STATE_SKIP = ("agencies", "cur", "savedAt", "metaRev", "changes")

def _meta(root):
    """The company-level part of a workspace: everything but the projects, savedAt and this browser's place (cur)."""
    return ({k: v for k, v in root.items() if k not in _STATE_SKIP},
            [{k: v for k, v in a.items() if k != "projects"} for a in root.get("agencies") or []])

def _merge(stored, posted, user, now):
    """Apply one tab's changes to the stored workspace. posted["changes"] says what the tab changed since it last loaded or
    saved: {"projects": ["AG::P", ...] changed or new, "deleted": {"AG::P": rev}, "meta": bool}; a page that doesn't say
    counts as having changed everything. Each project carries rev, the savedAt of the save that last changed it: a change to
    a project someone else changed since this tab loaded it is refused and reported, never written over their work. People
    on different projects never clash, and the stale copies of projects a tab didn't touch are ignored.
    Company-level fields (names, members, plans) are one unit with metaRev. Returns (root, revs of accepted, conflicts)."""
    pk = lambda a, p: f"{a.get('id')}::{p.get('id')}"  # noqa: E731
    sent = {pk(a, p): (a.get("id"), p) for a in posted["agencies"] for p in a.get("projects") or []}
    ch = posted.get("changes") if isinstance(posted.get("changes"), dict) else {"projects": list(sent), "meta": True}
    changed, deleted, meta = [k for k in ch.get("projects") or [] if k in sent], dict(ch.get("deleted") or {}), bool(ch.get("meta"))
    if user["role"] == "client":  # only their own projects, never company settings or deletions
        changed, deleted, meta = [k for k in changed if k in set(user["projects"])], {}, False
    if not stored:
        if user["role"] == "client":
            raise HTTPException(403, "Nothing to save into yet")
        stored, changed, meta = {"agencies": []}, list(sent), True
    conflicts, revs = [], {}
    if meta and _meta(posted) != _meta(stored):
        if posted.get("metaRev", 0) != stored.get("metaRev", 0):
            conflicts.append("company settings")
        else:
            have = {a.get("id"): a.get("projects") or [] for a in stored["agencies"]}
            stored = {**_meta(posted)[0], "metaRev": now, "agencies": [
                {**a, "projects": have.get(a.get("id"), [])} for a in _meta(posted)[1]]}
    where, first = {}, {}  # project key -> its company; company id -> the first company with it (ids may repeat in old data)
    for a in stored["agencies"]:
        first.setdefault(a.get("id"), a)
        for x in a.get("projects") or []:
            where.setdefault(pk(a, x), a)
    for k in changed:
        aid, p = sent[k]
        a = where.get(k) or first.get(aid)
        if a is None:  # its company was removed, or this tab's new company was refused above
            conflicts.append(k)
            continue
        ps = a.setdefault("projects", [])
        i = next((i for i, x in enumerate(ps) if pk(a, x) == k), None)
        if i is None:
            ps.append({**p, "rev": now})
        elif {**p, "rev": 0} == {**ps[i], "rev": 0}:
            revs[k] = ps[i].get("rev", 0)
            continue
        elif p.get("rev", 0) == ps[i].get("rev", 0):
            ps[i] = {**p, "rev": now}
        else:
            conflicts.append(k)
            continue
        revs[k] = now
    for k, rev in deleted.items():
        a = where.get(k) or {}
        ps = a.get("projects") or []
        i = next((i for i, x in enumerate(ps) if pk(a, x) == k), None)
        if i is not None and ps[i].get("rev", 0) == rev:
            ps.pop(i)
        elif i is not None:
            conflicts.append(k)  # changed by someone else since this tab saw it: kept
    cur = stored.get("cur") if user["role"] == "client" else posted.get("cur", stored.get("cur"))
    return {**stored, "cur": cur, "savedAt": now}, revs, conflicts

def _state_write(posted, user):
    with _state_lock:  # read, merge and write are one step, so two tabs can't both change the same project version
        current = state_get()
        stored, at = current.get("root"), current.get("savedAt") or 0
        old_dupes = _dupes(stored)
        now = max(int(time.time() * 1000), at + 1)
        root, revs, conflicts = _merge(stored, posted, user, now)
        if new := _dupes(root) - old_dupes:  # ones already stored don't block saving everything else
            raise HTTPException(422, f"Two companies or projects share an id ({', '.join(sorted(new))}). Reload the page and create it again.")
        raw = json.dumps(root).encode()
        if db.enabled():
            db.save("root", root)
        else:
            STATE_FILE.parent.mkdir(exist_ok=True)
            if STATE_FILE.exists():
                STATE_FILE.replace(STATE_FILE.with_suffix(".bak.json"))  # one previous copy to recover from a bad save
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_bytes(raw)
            tmp.replace(STATE_FILE)
        return {"ok": True, "savedAt": now, "metaRev": root.get("metaRev", 0), "revs": revs, "conflicts": conflicts, "bytes": len(raw)}

@app.get("/api/ai-context")
def ai_context(req: Request):
    """Prompt-ready project grounding (brand facts, banned claims, keywords, posts, latest audits). Needs DATABASE_URL."""
    if not db.enabled():
        raise HTTPException(501, "Set DATABASE_URL to use the database")
    return db.ai_context(sve_routes._ws_key(req))

@app.post("/api/keys/test")
async def keys_test(req: Request):
    prov = (await req.json()).get("provider", "")
    if accounts.current(req)["role"] == "client":  # the client's own tools only: never the agency's or the server's keys
        if prov not in accounts.CLIENT_TOOLS:
            return {"ok": False, "error": f"no test for {prov}"}
        k = {n: v for n, v in client_keys(req).items() if n in accounts.CLIENT_KEYS}
    else:
        k = keys_for(req)
    try:
        if prov == "semrush":
            r = httpx.get("https://www.semrush.com/users/countapiunits.html", params={"key": need(k, "SEMRUSH_KEY")}, timeout=20)
            r.raise_for_status()
            return {"ok": True, "model": f"{r.text.strip()} API units left · database {country(k)}"}
        if prov == "ahrefs":
            r = httpx.get("https://api.ahrefs.com/v3/subscription-info/limits-and-usage", headers=ahrefs_h(k), timeout=20)
            r.raise_for_status()
            return {"ok": True, "model": f"connected · country {country(k)}"}
        if prov == "gsc":
            site = need(k, "GSC_SITE")
            end = date.today() - timedelta(days=3)
            await run_in_threadpool(gsc_query, k, end - timedelta(days=6), end, [], row_limit=1)
            return {"ok": True, "model": f"{site} · country {country(k)}"}
        if prov == "dataforseo":
            login, pw = need(k, "DATAFORSEO_LOGIN"), need(k, "DATAFORSEO_PASSWORD")
            r = httpx.get("https://api.dataforseo.com/v3/appendix/user_data", auth=(login, pw), timeout=20)
            r.raise_for_status()
            return {"ok": True, "model": f"connected · {login}"}
        if prov == "moz":
            aid, sec = need(k, "MOZ_ACCESS_ID"), need(k, "MOZ_SECRET")
            r = httpx.post("https://lsapi.seomoz.com/v2/url_metrics", auth=(aid, sec), json={"targets": ["example.com"]}, timeout=20)
            r.raise_for_status()
            return {"ok": True, "model": "Moz v2 connected"}
        if prov == "bing":
            key = need(k, "BING_API_KEY")
            r = httpx.get("https://ssl.bing.com/webmaster/api.svc/json/GetUserSites", params={"apikey": key}, timeout=20)
            r.raise_for_status()
            return {"ok": True, "model": "Bing Webmaster connected"}
        if prov == "wordpress":
            wp_url = wp_base(k)
            wp_user, wp_pass = need(k, "WP_USER"), need(k, "WP_APP_PASSWORD")
            r = httpx.get(f"{wp_url}/wp-json/wp/v2/users/me", auth=(wp_user, wp_pass), timeout=20)
            r.raise_for_status()
            return {"ok": True, "model": f"WP user: {r.json().get('name', wp_user)}"}
        if (res := growth_routes.provider_test(k, prov)) is not None:
            return res
        return {"ok": False, "error": f"no test for {prov}"}
    except HTTPException as e:
        return {"ok": False, "error": e.detail}
    except httpx.HTTPStatusError as e:
        return {"ok": False, "error": f"HTTP {e.response.status_code}: {e.response.text[:150]}"}
    except httpx.RequestError:
        return {"ok": False, "error": "Could not reach the provider. Try again."}

# ---------------- Google Search Console ----------------
_tok = {}

def google_credentials(raw):
    try:
        account = json.loads(raw)
        email = account["client_email"].strip()
        key = serialization.load_pem_private_key(account["private_key"].encode(), None)
        if email and isinstance(key, rsa.RSAPrivateKey):
            return email, key
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    raise HTTPException(400, "Use the Google Cloud service account JSON file containing client_email and an RSA private_key.")

def google_ready(k):
    return bool(k.get("GOOGLE_REFRESH_TOKEN") or k.get("GSC_SERVICE_ACCOUNT"))

def gtoken(k):
    """Access token for Search Console + GA4: from the project's Google sign-in (Setup → Connect), else a service account."""
    raw = k.get("GOOGLE_REFRESH_TOKEN") or k.get("GSC_SERVICE_ACCOUNT")
    if not raw:
        raise HTTPException(400, "Google isn't connected. Click Connect on Google Search Console in Setup & Connections.")
    credential_id = sha256(raw.encode()).digest()
    hit = _tok.get(credential_id)
    if hit and hit[1] > time.time() + 60:
        return hit[0]
    if k.get("GOOGLE_REFRESH_TOKEN"):
        env = env_keys()
        r = httpx.post("https://oauth2.googleapis.com/token", timeout=20, data={
            "grant_type": "refresh_token", "refresh_token": raw,
            "client_id": env.get("GOOGLE_CLIENT_ID", ""), "client_secret": env.get("GOOGLE_CLIENT_SECRET", "")})
        if r.status_code != 200:
            raise HTTPException(401, "Google access expired or was removed. Click Connect on Google Search Console in Setup & Connections again.")
        token = r.json()["access_token"]
        _tok[credential_id] = (token, time.time() + r.json().get("expires_in", 3600))
        return token
    email, key = google_credentials(raw)
    b64 = lambda d: base64.urlsafe_b64encode(d).rstrip(b"=")
    now = int(time.time())
    claims = {"iss": email,
              "scope": "https://www.googleapis.com/auth/webmasters.readonly https://www.googleapis.com/auth/analytics.readonly",
              "aud": "https://oauth2.googleapis.com/token", "iat": now, "exp": now + 3600}
    msg = b64(b'{"alg":"RS256","typ":"JWT"}') + b"." + b64(json.dumps(claims).encode())
    jwt = msg + b"." + b64(key.sign(msg, padding.PKCS1v15(), hashes.SHA256()))
    r = httpx.post("https://oauth2.googleapis.com/token", timeout=20,
                   data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": jwt.decode()})
    if r.status_code != 200:
        raise HTTPException(502, f"Google rejected the service account credentials (HTTP {r.status_code}). Check that the account and key are active.")
    token = r.json()["access_token"]
    _tok[credential_id] = (token, now + r.json().get("expires_in", 3600))
    return token

def gpost(k, url, body):
    r = httpx.post(url, json=body, headers={"Authorization": "Bearer " + gtoken(k)}, timeout=60)
    if r.status_code != 200:
        if r.status_code in (403, 404) and "searchAnalytics" in url:
            raise HTTPException(502, "Check that the Search Console API is enabled, the property identifier matches exactly, and the connected Google account has access to that property.")
        raise HTTPException(502, f"Search Console HTTP {r.status_code}: {r.text[:200]}")
    return r.json()

def gsc_query(k, start, end, dims, filters=(), *, row_limit=5000):
    site = need(k, "GSC_SITE")
    f = list(filters)
    if "country" not in dims and country(k) != "all":
        f.append({"dimension": "country", "expression": {"au": "aus"}.get(country(k), country(k))})
    body = {"startDate": str(start), "endDate": str(end), "dimensions": dims, "rowLimit": row_limit}
    if f:
        body["dimensionFilterGroups"] = [{"filters": f}]
    url = f"https://www.googleapis.com/webmasters/v3/sites/{quote(site, safe='')}/searchAnalytics/query"
    return gpost(k, url, body).get("rows", [])

def windows(days):
    end = date.today() - timedelta(days=3)  # GSC data lags ~2-3 days
    start = end - timedelta(days=days - 1)
    return (start, end), (start - timedelta(days=days), start - timedelta(days=1))

@app.get("/api/gsc/compare")
def gsc_compare(req: Request, dimension: str = "query", days: int = 28):
    k = keys_for(req)
    cur, prev = windows(days)
    a = {r["keys"][0]: r for r in gsc_query(k, *cur, [dimension])}
    b = {r["keys"][0]: r for r in gsc_query(k, *prev, [dimension])}
    g = lambda r, f, m=1: round(r[f] * m, 2) if r else None
    rows = [{"key": key,
             "clicks": g(a.get(key), "clicks") or 0, "clicks_prev": g(b.get(key), "clicks") or 0,
             "impressions": g(a.get(key), "impressions") or 0, "impressions_prev": g(b.get(key), "impressions") or 0,
             "position": g(a.get(key), "position"), "position_prev": g(b.get(key), "position"),
             "ctr": g(a.get(key), "ctr", 100), "ctr_prev": g(b.get(key), "ctr", 100)}
            for key in a.keys() | b.keys()]
    rows.sort(key=lambda r: -(r["clicks"] + r["clicks_prev"]))
    return {"current": [str(d) for d in cur], "previous": [str(d) for d in prev], "rows": rows}

@app.get("/api/gsc/page")
def gsc_page(req: Request, url: str):
    k = keys_for(req)
    (s, e), _ = windows(28)
    rows = gsc_query(k, s, e, ["page"], [{"dimension": "page", "operator": "equals", "expression": url}])
    r = rows[0] if rows else {"impressions": 0, "clicks": 0, "position": 0}
    return {"impressions": r["impressions"], "clicks": r["clicks"], "position": r["position"],
            "range": f"{s} → {e} · {country(k).upper()} searches"}

@app.get("/api/gsc/inspect")
def gsc_inspect(req: Request, url: str):
    k = keys_for(req)
    j = gpost(k, "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect",
              {"inspectionUrl": url, "siteUrl": need(k, "GSC_SITE")})
    return j.get("inspectionResult", {}).get("indexStatusResult", {})

# ---------------- Semrush / Ahrefs ----------------
def semrush(k, url, params):
    r = httpx.get(url, params={"key": need(k, "SEMRUSH_KEY"), **params}, timeout=60)
    if r.status_code != 200 or r.text.startswith("ERROR"):
        if "NOTHING FOUND" in r.text:
            return []
        raise HTTPException(502, f"Semrush: {r.text[:200]}")
    return list(csv.DictReader(io.StringIO(r.text), delimiter=";"))

def ahrefs_h(k):
    return {"Authorization": "Bearer " + need(k, "AHREFS_KEY"), "Accept": "application/json"}

def ahrefs(k, path, params):
    r = httpx.get("https://api.ahrefs.com/v3/site-explorer/" + path, params=params, headers=ahrefs_h(k), timeout=60)
    if r.status_code != 200:
        raise HTTPException(502, f"Ahrefs HTTP {r.status_code}: {r.text[:200]}")
    return r.json()

def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None

@app.get("/api/backlinks/refdomains")
def refdomains(req: Request, target: str, provider: str = "semrush", newest: bool = False):
    """Referring domains with first-seen date; newest=1 sorts newest first (competitor watch: new backlinks)."""
    k = keys_for(req)
    if provider == "semrush":
        rows = semrush(k, "https://api.semrush.com/analytics/v1/", {
            "type": "backlinks_refdomains", "target": target, "target_type": "root_domain",
            "export_columns": "domain_ascore,domain,first_seen", "display_limit": 500,
            **({"display_sort": "first_seen_desc"} if newest else {})})
        return {"rows": [{"domain": r.get("domain"), "authority": num(r.get("domain_ascore")),
                          "first_seen": date.fromtimestamp(int(r["first_seen"])).isoformat() if (r.get("first_seen") or "").isdigit() else ""}
                         for r in rows]}
    if provider == "ahrefs":
        j = ahrefs(k, "refdomains", {"target": target, "mode": "subdomains", "select": "domain,domain_rating,first_seen",
                                     "order_by": "first_seen:desc" if newest else "domain_rating:desc", "limit": 500})
        return {"rows": [{"domain": r["domain"], "authority": r.get("domain_rating"), "first_seen": (r.get("first_seen") or "")[:10]}
                         for r in j.get("refdomains", [])]}
    raise HTTPException(400, f"{provider} is not connected in this backend (Semrush or Ahrefs)")

@app.get("/api/positions")
def positions(req: Request, target: str, provider: str = "semrush"):
    """Organic rankings in the AU database (or SEO_COUNTRY)."""
    k = keys_for(req)
    if provider == "semrush":
        rows = semrush(k, "https://api.semrush.com/", {
            "type": "domain_organic", "domain": target, "database": country(k), "display_limit": 500,
            "display_sort": "tr_desc", "export_columns": "Ph,Po,Pp,Ur,Nq"})
        return {"rows": [{"keyword": r.get("Keyword"), "position": num(r.get("Position")),
                          # Semrush gives previous 0 when it wasn't in the top 100 → 101, so "new to top 10" is visible on first sync
                          "previous": num(r.get("Previous Position")) or 101, "url": r.get("Url"),
                          "volume": num(r.get("Search Volume"))} for r in rows]}
    if provider == "ahrefs":
        j = ahrefs(k, "organic-keywords", {
            "target": target, "mode": "subdomains", "country": country(k), "date": str(date.today()),
            "select": "keyword,best_position,best_position_url,volume", "order_by": "volume:desc", "limit": 500})
        return {"rows": [{"keyword": r["keyword"], "position": r.get("best_position"), "previous": None,
                          "url": r.get("best_position_url"), "volume": r.get("volume")} for r in j.get("keywords", [])]}
    raise HTTPException(400, f"{provider} is not connected in this backend (Semrush or Ahrefs)")

import sys  # noqa: E402

import aeo_routes  # noqa: E402  crawl, sitemap, status, images, PSI, GA4 and the AEO toolkit (reuses the sve engine)
import sve_routes  # noqa: E402  full ASV (sve) feature parity routes
import blog_routes  # noqa: E402  hosted blogs: free subdomain, custom domain, SEO + speed defaults
import rank_routes  # noqa: E402  rank tracker, backlink + index monitoring, live reports
import growth_routes  # noqa: E402  AI providers, server audit, benchmarks, reports, alerts, scheduler, push, billing records

aeo_routes.srv = sys.modules[__name__]  # key lookup + Google token helpers, without a circular import
sve_routes.srv = sys.modules[__name__]
growth_routes.srv = sys.modules[__name__]
rank_routes.srv = sys.modules[__name__]
blog_routes.srv = sys.modules[__name__]
app.include_router(aeo_routes.router)
app.include_router(sve_routes.router)
app.include_router(growth_routes.router)
app.include_router(rank_routes.router)
app.include_router(blog_routes.router)
import onboard_routes  # noqa: E402  onboarding autofill: site + connected tools -> LLM -> every setup field

onboard_routes.srv = sys.modules[__name__]
app.include_router(onboard_routes.router)
accounts.srv = sys.modules[__name__]
app.include_router(accounts.router)  # per-person logins, client scoping, invites
import free_audit_routes  # noqa: E402  public pre-purchase health check at /audit

app.include_router(free_audit_routes.router)
import site_repo  # noqa: E402  client website repo + host: changes ship through their CI/CD, verified, auto-rollback

site_repo.srv = sys.modules[__name__]
app.include_router(site_repo.router)
import github_app  # noqa: E402  repo access by installing the Papermark GitHub App instead of pasting a token

github_app.srv = sys.modules[__name__]
app.include_router(github_app.router)

# ---------------- Connect Google (Search Console + GA4) with one click ----------------
# The client signs in with Google; we keep a read-only refresh token per project and pick the property matching the site.
# Setup once per server (.env): GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and {PUBLIC_URL or this server}/api/google/callback
# as an authorised redirect URI on that OAuth client, with the Search Console + Analytics Data/Admin APIs enabled.
import free_audit_google as fg  # noqa: E402

GOOGLE_SCOPES = "openid email https://www.googleapis.com/auth/webmasters.readonly https://www.googleapis.com/auth/analytics.readonly"
_gpending = {}  # ponytail: in-memory sign-in state (10 min), same single-process limit as the free audit

def _gcfg(req: Request):
    k = env_keys()
    base = (k.get("PUBLIC_URL") or str(req.base_url)).rstrip("/")
    return k.get("GOOGLE_CLIENT_ID"), k.get("GOOGLE_CLIENT_SECRET"), base + "/api/google/callback"

def _gback(req: Request, back: str):
    """Only send the browser back to this server's host (the app may run on another local port)."""
    ok = fg.host_of(back) and fg.host_of(back) in {fg.host_of(str(req.base_url)), fg.host_of(env_keys().get("PUBLIC_URL", ""))}
    return (back if ok else "/").split("#")[0].split("?")[0]

@app.get("/api/google/connect")
def google_connect(req: Request, company: str = "", project: str = "", domain: str = "", back: str = ""):
    cid, _, redirect = _gcfg(req)
    back = _gback(req, back)
    if not cid:
        return RedirectResponse(back + "?google=notsetup#setup")
    if not project:
        return RedirectResponse(back + "?google=error#setup")
    nonce = secrets.token_urlsafe(24)
    now = time.time()
    for n in [n for n, v in _gpending.items() if v["exp"] < now]:
        _gpending.pop(n)
    # the user rides in the nonce: a link started by one login and consented to by another person is refused at the callback
    _gpending[nonce] = {"exp": now + 600, "company": company, "project": project, "domain": fg.host_of(domain), "back": back,
                        "user": accounts.current(req)["email"]}
    q = {"client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": GOOGLE_SCOPES, "state": nonce,
         "access_type": "offline", "prompt": "consent select_account", "include_granted_scopes": "true"}
    return RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + fg.urlencode(q))

@app.get("/api/google/callback")
def google_callback(req: Request, state: str = "", code: str = "", error: str = ""):
    p = _gpending.pop(state, None)
    if not p or p["exp"] < time.time() or p.get("user") != accounts.current(req)["email"]:
        return RedirectResponse("/?google=expired#setup")
    back = p["back"]
    if error or not code:
        return RedirectResponse(back + "?google=cancelled#setup")
    cid, secret, redirect = _gcfg(req)
    t = httpx.post("https://oauth2.googleapis.com/token", timeout=20, data={
        "code": code, "client_id": cid, "client_secret": secret, "redirect_uri": redirect, "grant_type": "authorization_code"})
    if t.status_code != 200 or not t.json().get("refresh_token"):
        return RedirectResponse(back + "?google=error#setup")
    tok = t.json()
    found = {"GOOGLE_REFRESH_TOKEN": tok["refresh_token"]}
    with fg._client(tok["access_token"]) as c:
        u = c.get("https://openidconnect.googleapis.com/v1/userinfo")
        found["GOOGLE_EMAIL"] = u.json().get("email", "") if u.status_code == 200 else ""
        try:
            found["GSC_SITE"] = fg.pick_gsc_property(fg.gsc_sites(c), p["domain"]) or ""
        except httpx.HTTPError:
            pass
        try:
            ga = fg.ga_property(c, p["domain"])
            found["GA4_PROPERTY"] = ga if ga and ga != "no_access" else ""
        except httpx.HTTPError:
            pass
    s = store()
    bucket = s["project"].setdefault(pkey(p["company"], p["project"]), {})
    old = bucket.get("GOOGLE_REFRESH_TOKEN")
    bucket.update({k: v for k, v in found.items() if v})
    save_store(s)
    if old and old != tok["refresh_token"]:
        fg._revoke(old)
    return RedirectResponse(back + f"?google=ok&gsc={int(bool(found.get('GSC_SITE')))}&ga4={int(bool(found.get('GA4_PROPERTY')))}#setup")

@app.get("/api/google/status")
def google_status(req: Request):
    k = client_keys(req) if accounts.current(req)["role"] == "client" else keys_for(req)  # not the agency's Google
    return {"setup": bool(env_keys().get("GOOGLE_CLIENT_ID")), "connected": bool(k.get("GOOGLE_REFRESH_TOKEN")),
            "service_account": bool(k.get("GSC_SERVICE_ACCOUNT")), "email": k.get("GOOGLE_EMAIL", ""),
            "gsc": k.get("GSC_SITE", ""), "ga4": k.get("GA4_PROPERTY", "")}

@app.post("/api/google/disconnect")
def google_disconnect(req: Request):
    s = store()
    bucket = s["project"].get(pkey(*ids(req)), {})
    rt = bucket.pop("GOOGLE_REFRESH_TOKEN", None)
    bucket.pop("GOOGLE_EMAIL", None)
    save_store(s)
    if rt:
        fg._revoke(rt)
    return {"ok": True}
ASSETS = ("xlsx.full.min.js", "fonts.css", "aeo_toolkit.js", "sve_features.js", "vantage_ui.js", "before_audit.js", "brand_memory.js", "onboard_ai.js", "persist.js", "start.js", "growth_backend.js", "rank_ui.js", "blog_ui.js", "blog_studio.js", "portal.js", "portal.css", "premium.css", "theme.css", "atelier.css", "icons.js", "topbar.js", "site_repo.js", "adoptify_modules.js", "adoptify_bg.js", "adoptify_recovery.js", "adoptify_skills.js", "merge.js")
PUBLIC_PATHS = {"/audit", "/welcome", "/directory", "/healthz", "/manifest.webmanifest", "/sw.js"} | {"/" + a for a in ASSETS}
PUBLIC_PREFIXES = ("/b/", "/r/", "/live/", "/embed/", "/free-audit/", "/api/free-audit", "/invite/")  # blogs, token links, free audit, set-password
# Pages that show stored or third-party content (shared reports, blogs, feeds, live reports, the directory): served as a
# sandbox, an opaque origin where no script runs, so content saved by one person can't act with a viewer's sign-in here.
SANDBOXED = ("/r/", "/b/", "/live/", "/embed/", "/directory")
SANDBOX_CSP = (b"content-security-policy", b"sandbox allow-forms allow-popups allow-popups-to-escape-sandbox")
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
BODY_TYPES = {"", "application/json", "multipart/form-data"}  # a form on another site can only send the others (or multipart)


def cross_site(scope) -> tuple[int, bytes] | None:
    """A change asked for by another website, through the signed-in browser (CSRF): refused. The browser resends
    Basic auth by itself, so the server checks where the request came from: Sec-Fetch-Site, else Origin (no CORS here,
    so the app only ever calls itself). Tools without a browser send neither, and pass."""
    if scope.get("method") not in UNSAFE:
        return None
    h = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
    if h.get("content-type", "").split(";")[0].strip().lower() not in BODY_TYPES:
        return 415, b"Send JSON (Content-Type: application/json)"
    site, origin = h.get("sec-fetch-site"), h.get("origin")
    if (site and site not in ("same-origin", "none")) or (origin and origin.split("://", 1)[-1].lower() != h.get("host", "").lower()):
        return 403, b"Refused: this request came from another website"
    return None
APP_PASSWORD = env_keys().get("APP_PASSWORD", "")
_fails: dict = {}  # ponytail: per-IP wrong-password counts in this process; a botnet spreads guesses across IPs
FAIL_WINDOW, FAIL_MAX = 900, 10  # 10 different wrong passwords from one address → 429 until 15 min after the first
PROXY_HOPS = int(env_keys().get("TRUSTED_PROXY_HOPS") or 1)  # proxies in front of the app that append to X-Forwarded-For; 0 = none


class RealClientIP:
    """uvicorn's proxy_headers with forwarded_allow_ips="*" (kept for https scheme detection) takes the LEFTMOST
    X-Forwarded-For entry, which the caller writes, so rate limits and the sign-in throttle could be dodged per request.
    The host's proxy appends the address it saw: the real client is the PROXY_HOPS-th entry from the right."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and PROXY_HOPS:
            xff = b",".join(v for k, v in scope.get("headers") or [] if k == b"x-forwarded-for").decode("latin-1")
            hops = [h.strip() for h in xff.split(",") if h.strip()]
            if len(hops) >= PROXY_HOPS:
                scope["client"] = (hops[-PROXY_HOPS], 0)
        return await self.app(scope, receive, send)


def _with_header(send, header):
    async def wrapped(message):
        if message["type"] == "http.response.start":
            message = {**message, "headers": [*message.get("headers", []), header]}
        await send(message)
    return wrapped


class LoginMiddleware:
    """Every page and API needs a login except the public ones above: a user's email + own password (accounts.py),
    or APP_PASSWORD with any username (owner). HTTP Basic auth: the browser shows its own sign-in box and resends it
    on every same-origin request. Clients only reach the portal APIs. No APP_PASSWORD and no users = open (localhost only)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] == "http" and path.startswith(SANDBOXED):
            send = _with_header(send, SANDBOX_CSP)
        if scope["type"] != "http" or path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES):
            scope.setdefault("state", {})["public"] = True  # nobody signed in: workspace headers mean nothing here
            return await self.app(scope, receive, send)
        if refused := cross_site(scope):  # also on an open localhost server: any website could post to 127.0.0.1
            await send({"type": "http.response.start", "status": refused[0], "headers": [(b"content-type", b"text/plain")]})
            return await send({"type": "http.response.body", "body": refused[1]})
        if not await run_in_threadpool(accounts.enabled, APP_PASSWORD):
            return await self.app(scope, receive, send)
        auth = next((v.decode("latin-1") for k, v in scope.get("headers") or [] if k == b"authorization"), "")
        try:
            name, _, given = base64.b64decode(auth[6:]).decode().partition(":") if auth.startswith("Basic ") else ("", "", "")
        except ValueError:
            name, given = "", ""
        ip, now = (scope.get("client") or ("?",))[0], time.time()
        f = _fails.get(ip)
        if f and now - f["at"] > FAIL_WINDOW:
            _fails.pop(ip)
            f = None
        if f and len(f["guesses"]) >= FAIL_MAX:
            await send({"type": "http.response.start", "status": 429, "headers": [
                (b"retry-after", str(int(f["at"] + FAIL_WINDOW - now) + 1).encode()), (b"content-type", b"text/plain")]})
            return await send({"type": "http.response.body", "body": b"Too many wrong passwords. Try again later."})
        user = given and await run_in_threadpool(accounts.authenticate, name, given, APP_PASSWORD)
        if given and not user:  # distinct wrong guesses only: a tab still sending an old password doesn't lock its office out
            if len(_fails) > 10000:
                for k in [k for k, v in _fails.items() if now - v["at"] > FAIL_WINDOW]:
                    _fails.pop(k)
            _fails.setdefault(ip, {"at": now, "guesses": set()})["guesses"].add(sha256(f"{name}:{given}".encode()).digest())
        if path == "/api/google/connect":  # a browser redirect: the workspace is in the query, not in headers
            q = dict(parse_qsl(scope.get("query_string", b"").decode("latin-1")))
            co, pr = q.get("company", ""), q.get("project", "")
        else:  # read exactly as the routes do (ids(): the first of repeated headers), so the check is on what gets used
            h = Headers(scope=scope)
            co, pr = h.get("x-company", ""), h.get("x-project", "")
        if user and not accounts.allowed(user, path, scope.get("method", "GET"), co, pr):
            await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"text/plain")]})
            return await send({"type": "http.response.body", "body": b"Not available on a client login"})
        if user:
            scope.setdefault("state", {})["user"] = user
            return await self.app(scope, receive, send)
        await send({"type": "http.response.start", "status": 401, "headers": [
            (b"www-authenticate", b'Basic realm="Papermark", charset="UTF-8"'), (b"content-type", b"text/plain")]})
        await send({"type": "http.response.body", "body": b"Sign in required"})


import llm_gateway  # noqa: E402

app.add_middleware(llm_gateway.ContextMiddleware)  # inside LoginMiddleware: tags AI calls with workspace + user
app.add_middleware(LoginMiddleware)  # added before the blog host rewrite, so it sees the rewritten /b/<slug> path
app.add_middleware(blog_routes.BlogHostMiddleware)  # <slug>.BLOG_BASE_DOMAIN and connected domains serve that blog
from fastapi.middleware.gzip import GZipMiddleware  # noqa: E402

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(RealClientIP)  # outermost: every rate limit and the sign-in throttle see the address the proxy saw


@app.api_route("/api/{rest:path}", methods=["GET", "POST"])
def not_here(rest: str):
    raise HTTPException(404, f"/api/{rest} is not part of this backend yet")

@app.get("/healthz")
def healthz():
    if db.enabled():
        db._run(lambda c: c.execute("select 1"))
    return {"ok": True, "database": db.enabled()}

# ---------------- app files ----------------
# no-cache = the browser re-checks each load (a 304 when unchanged), so an update shows without a hard refresh
FRESH = {"Cache-Control": "no-cache"}

@app.get("/")
def index():
    # every ./file.js?v=… link gets that file's last-modified time, so an edited file is always fetched new
    html = re.sub(r'\./([\w.]+\.(?:js|css))(?:\?v=\w*)?"',
                  lambda m: f'./{m[1]}?v={int((HERE / m[1]).stat().st_mtime) if (HERE / m[1]).exists() else 0}"',
                  (HERE / "index.html").read_text(encoding="utf-8"))
    # Only this server's script files and the page's own inline scripts run. The page shows workspace data that clients,
    # crawled sites and AI write; markup slipped into it (<img onerror=…>, <script>) gets no nonce, so it never runs.
    nonce = secrets.token_urlsafe(16)
    csp = f"script-src 'self' 'nonce-{nonce}'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'"
    return HTMLResponse(html.replace("<script>", f'<script nonce="{nonce}">'),
                        headers={**FRESH, "Content-Security-Policy": csp, "X-Content-Type-Options": "nosniff"})

@app.get("/{name}")
def asset(name: str):
    if name not in ASSETS:
        raise HTTPException(404)
    return FileResponse(HERE / name, headers=FRESH)

if __name__ == "__main__":
    import uvicorn
    growth_routes.start_scheduler()  # recurring audits, AI collection, reports and alerts (PAPERMARK_SCHEDULER=0 disables)
    free_audit_routes.start_mailer()  # emails each free report when its 1-1.5 hour hold ends
    site_repo.start()  # advances repo changes: checks -> merge -> deploy -> verify -> rollback
    import replan_job
    replan_job.start(state_get, _state_write)  # replans every 90-Day Plan each morning (PAPERMARK_REPLAN_AT, PAPERMARK_TZ)
    host, port = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8787"))
    if host not in ("127.0.0.1", "localhost") and not accounts.enabled(APP_PASSWORD):
        raise SystemExit("Set APP_PASSWORD before serving on a public address: without it anyone can read and change all data")
    # behind the host's HTTPS proxy: trust its X-Forwarded-* so links and redirects use https://
    uvicorn.run(app, host=host, port=port, proxy_headers=True, forwarded_allow_ips="*")
