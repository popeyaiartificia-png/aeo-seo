"""Per-person logins. Every user signs in with their own email + password (HTTP Basic, so the browser's own sign-in box
does the work). Roles:
  owner  - everything, and manages users here
  team   - everything except managing users
  client - only the projects listed on their account, and only the client portal: /api/state, /api/me, plus connecting
           their own tools (keys, Google sign-in) and reading their blog posts, for their own projects only
APP_PASSWORD still works (any username) as the owner's break-glass login, and to bootstrap the first users.
Invites: POST /api/users makes a one-time link (/invite/<token>, 7 days) where the person sets their password. It is
emailed when SMTP_HOST is set (API keys page or .env); otherwise the owner copies the link from the response.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import smtplib
import time
from email.message import EmailMessage
from html import escape
from pathlib import Path

from fastapi import APIRouter, Body, Form, HTTPException, Request
from fastapi.responses import HTMLResponse

import db

router = APIRouter()
srv = None  # set by server.py (keys_for, env_keys)
USERS_FILE = Path(__file__).parent / "data" / "users.json"
ROLES = ("owner", "team", "client")
INVITE_TTL = 7 * 86400
CLIENT_PATHS = {"/api/state", "/api/me"}
CLIENT_OAUTH = "/api/google/callback"  # Google's redirect: the project was checked at /api/google/connect and rides in its nonce
# Client portal → Connections and Content: these act on one project, which must be one of the client's own.
CLIENT_PROJECT_PATHS = {"/api/keys", "/api/keys/status", "/api/keys/test", "/api/google/connect", "/api/google/status", "/api/google/disconnect"}
# The tools a client connects in the portal (portal.js CL_TOOLS): the only keys a client may set, and the only key tests
CLIENT_TOOLS = {"semrush": ("SEMRUSH_KEY",), "ahrefs": ("AHREFS_KEY",), "moz": ("MOZ_ACCESS_ID", "MOZ_SECRET"),
                "bing": ("BING_API_KEY",), "wordpress": ("WP_URL", "WP_USER", "WP_APP_PASSWORD")}
CLIENT_KEYS = {k for ks in CLIENT_TOOLS.values() for k in ks}
CLIENT_READ = re.compile(r"^/api/blogs(/[^/]+/posts)?$")  # GET only: published posts in the client's Content page
_cache: dict = {"at": 0.0, "doc": None}


# ---------------------------------------------------------------- store
def load() -> dict:
    # ponytail: 15 s in-process cache, so a user removed by another server process can sign in for up to 15 s
    if _cache["doc"] is None or time.time() - _cache["at"] > 15:
        if db.enabled():
            doc = db.load("users", USERS_FILE) or {}
        else:
            doc = json.loads(USERS_FILE.read_text(encoding="utf-8")) if USERS_FILE.exists() else {}
        _cache.update(at=time.time(), doc={"users": doc.get("users") or {}})
    return _cache["doc"]


def save(doc: dict) -> None:
    if db.enabled():
        db.save("users", doc)
    else:
        USERS_FILE.parent.mkdir(exist_ok=True)
        tmp = USERS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
        tmp.replace(USERS_FILE)
    _cache.update(at=time.time(), doc=doc)


def hash_pw(pw: str) -> str:
    salt = secrets.token_bytes(16)
    return "scrypt$" + salt.hex() + "$" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def check_pw(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        return secrets.compare_digest(hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex(), h)
    except (ValueError, AttributeError):
        return False


# ---------------------------------------------------------------- sign-in (called by server.LoginMiddleware)
def enabled(app_password: str) -> bool:
    return bool(app_password) or bool(load()["users"])


def authenticate(email: str, pw: str, app_password: str) -> dict | None:
    u = load()["users"].get(email.strip().lower())
    if u and u.get("hash") and check_pw(pw, u["hash"]):
        return public(email.strip().lower(), u)
    if app_password and secrets.compare_digest(pw.encode(), app_password.encode()):
        return {"email": email or "owner", "name": "Owner", "role": "owner", "projects": []}
    return None


def allowed(user: dict, path: str, method: str = "GET", company: str = "", project: str = "") -> bool:
    """company/project: the workspace the request acts on (X-Company/X-Project, or the query of /api/google/connect)."""
    if user["role"] != "client" or not path.startswith("/api/") or path in CLIENT_PATHS or path == CLIENT_OAUTH:
        return True
    if path in CLIENT_PROJECT_PATHS or (method == "GET" and CLIENT_READ.match(path)):
        return f"{company}::{project}" in set(user["projects"])
    return False


def public(email: str, u: dict) -> dict:
    return {"email": email, "name": u.get("name", ""), "role": u.get("role", "team"), "projects": u.get("projects") or [],
            "active": bool(u.get("hash")), "invited_at": u.get("invited_at")}


def current(req: Request) -> dict:
    """The signed-in user; an open localhost server (no APP_PASSWORD, no users) acts as the owner."""
    return getattr(req.state, "user", None) or {"email": "local", "name": "Owner", "role": "owner", "projects": []}


def need_owner(req: Request) -> None:
    if current(req)["role"] != "owner":
        raise HTTPException(403, "Only an owner can manage user accounts")


# ---------------------------------------------------------------- client scoping of the workspace
def scope_root(root: dict | None, user: dict) -> dict | None:
    """A client gets only their own projects ("AGENCY::PROJECT" keys); everyone else gets the whole workspace."""
    if not root or user["role"] != "client":
        return root
    mine = set(user["projects"])
    ags = []
    for a in root.get("agencies") or []:
        ps = [p for p in a.get("projects") or [] if f"{a['id']}::{p['id']}" in mine]
        if ps:
            ags.append({**a, "projects": ps})
    first = ags[0] if ags else None
    return {**root, "agencies": ags, "cur": {"a": first["id"], "p": first["projects"][0]["id"]} if first else None}


def merge_root(full: dict | None, posted: dict, user: dict) -> dict:
    """A client's save may only change their own projects; everything else stays as stored."""
    if user["role"] != "client":
        return posted
    if not full:
        raise HTTPException(403, "Nothing to save into yet")
    mine = set(user["projects"])
    sent = {f"{a['id']}::{p['id']}": p for a in posted.get("agencies") or [] for p in a.get("projects") or []}
    for a in full.get("agencies") or []:
        a["projects"] = [sent.get(k, p) if (k := f"{a['id']}::{p['id']}") in mine else p for p in a.get("projects") or []]
    return {**full, "savedAt": posted.get("savedAt") or full.get("savedAt")}


# ---------------------------------------------------------------- invites
def send_invite(k: dict, to: str, name: str, link: str, inviter: str) -> bool:
    if not k.get("SMTP_HOST"):
        return False
    m = EmailMessage()
    m["Subject"] = "Your Papermark login"
    m["From"] = k.get("SMTP_FROM") or k.get("SMTP_USER") or "no-reply@papermark.local"
    m["To"] = to
    m.set_content(f"Hi {name or ''},\n\n{inviter} gave you access to Papermark. Set your password here (the link works once, for 7 days):\n\n{link}\n\nThen sign in with {to} and that password.\n")
    port = int(k.get("SMTP_PORT") or 587)
    try:
        with (smtplib.SMTP_SSL if port == 465 else smtplib.SMTP)(k["SMTP_HOST"], port, timeout=20) as s:
            if port != 465:
                s.starttls()
            if k.get("SMTP_USER"):
                s.login(k["SMTP_USER"], k.get("SMTP_PASSWORD", ""))
            s.send_message(m)
    except (OSError, smtplib.SMTPException) as e:
        raise HTTPException(502, f"The user was saved, but the invite email failed ({type(e).__name__}: {e}). Copy the link instead.") from e
    return True


@router.get("/api/me")
def me(req: Request):
    return current(req)


@router.get("/api/users")
def users_list(req: Request):
    need_owner(req)
    return {"users": [public(e, u) for e, u in sorted(load()["users"].items())], "smtp": bool(srv.keys_for(req).get("SMTP_HOST"))}


@router.post("/api/users")
def users_save(req: Request, body: dict = Body(...)):
    """{email, name, role, projects:["AGENCY::PROJECT"], invite?: true} -> {user, invite_url?, emailed}"""
    need_owner(req)
    email = str(body.get("email") or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Enter a valid email")
    role = body.get("role") or "team"
    if role not in ROLES:
        raise HTTPException(422, f"Role must be one of {', '.join(ROLES)}")
    projects = [str(p) for p in body.get("projects") or [] if "::" in str(p)]
    if role == "client" and not projects:
        raise HTTPException(422, "Pick at least one project for a client")
    doc = load()
    users = dict(doc["users"])
    u = {**users.get(email, {}), "name": str(body.get("name") or "")[:80], "role": role, "projects": projects if role == "client" else []}
    out = {"emailed": False}
    if body.get("invite", True) or not u.get("hash"):
        token = secrets.token_urlsafe(24)
        u.update(invite=token, invite_exp=time.time() + INVITE_TTL, invited_at=time.strftime("%Y-%m-%d"))
        out["invite_url"] = str(req.base_url).rstrip("/") + "/invite/" + token
    users[email] = u
    save({"users": users})
    if "invite_url" in out:
        out["emailed"] = send_invite(srv.keys_for(req), email, u["name"], out["invite_url"], current(req)["name"] or "Your agency")
    return {"user": public(email, u), **out}


@router.delete("/api/users/{email}")
def users_delete(req: Request, email: str):
    need_owner(req)
    users = dict(load()["users"])
    if users.pop(email.strip().lower(), None) is None:
        raise HTTPException(404, "No such user")
    save({"users": users})
    return {"ok": True}


# ---------------------------------------------------------------- invite page (public: the person has no password yet)
def _find(token: str) -> tuple[str, dict]:
    for e, u in load()["users"].items():
        if u.get("invite") and secrets.compare_digest(u["invite"], token) and u.get("invite_exp", 0) > time.time():
            return e, u
    raise HTTPException(404, "This invite link has expired or was already used. Ask for a new one.")


def _page(body: str) -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Set your password · Papermark</title><style>body{{font:16px system-ui,sans-serif;max-width:420px;margin:12vh auto;padding:0 20px;color:#1c1b19}}
label{{display:block;margin:14px 0 4px;font-weight:600}}input{{width:100%;padding:10px;font:inherit;border:1px solid #bbb;border-radius:8px;box-sizing:border-box}}
button{{margin-top:18px;padding:10px 18px;font:inherit;border:0;border-radius:8px;background:#1c1b19;color:#fff;cursor:pointer}}.err{{color:#b3261e}}</style></head><body>{body}</body></html>""")


@router.get("/invite/{token}")
def invite_form(token: str):
    email, _ = _find(token)
    return _page(f"""<h1>Set your password</h1><p>For <b>{escape(email)}</b>. At least 10 characters.</p>
<form method="post"><label for="pw">Password</label><input id="pw" name="password" type="password" minlength="10" required autocomplete="new-password">
<label for="pw2">Repeat it</label><input id="pw2" name="password2" type="password" minlength="10" required autocomplete="new-password">
<button type="submit">Save password</button></form>""")


@router.post("/invite/{token}")
def invite_accept(token: str, password: str = Form(...), password2: str = Form(...)):
    email, u = _find(token)
    if len(password) < 10 or password != password2:
        return _page(f'<h1>Set your password</h1><p class="err">The passwords must match and be at least 10 characters.</p><p><a href="/invite/{escape(token)}">Try again</a></p>')
    users = dict(load()["users"])
    users[email] = {k: v for k, v in u.items() if k not in ("invite", "invite_exp")} | {"hash": hash_pw(password)}
    save({"users": users})
    return _page(f'<h1>Done</h1><p>Your password is set. <a href="/">Open Papermark</a> and sign in with <b>{escape(email)}</b>.</p>')
