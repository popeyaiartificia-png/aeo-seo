"""Request dependencies shared by the dashboard and the JSON API."""

from collections.abc import Iterator
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from . import auth, tenancy
from .config import get_settings
from .db import SessionLocal
from .errors import AppError
from .models import User
from .net import Fetcher

COOKIE = "sve_session"


class LoginRequired(Exception):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_fetcher() -> Iterator[Fetcher]:
    s = get_settings()
    f = Fetcher(s.user_agent, timeout=s.crawl_timeout_s, max_bytes=s.crawl_max_bytes)
    try:
        yield f
    finally:
        f.close()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


# ---- API: bearer tokens only (no cookies -> no CSRF surface)


def api_user(request: Request, db: Session = Depends(get_db)) -> User:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise AppError(401, "Missing bearer token")
    raw = header[7:].strip()
    if raw.startswith("sve_"):
        # Workspace API key: valid only on routes for its own workspace, never on user-level routes.
        from .catalog_extras import resolve_api_key

        res = resolve_api_key(db, raw)
        if res is None:
            raise AppError(401, "Invalid, expired or revoked API key")
        if str(request.path_params.get("tenant_id", "")) != str(res[0].tenant_id):
            raise AppError(403, "This API key is limited to its own workspace's routes")
        request.state.api_key = res[0]
        return res[1]
    res = auth.resolve_session(db, raw)
    if res is None:
        raise AppError(401, "Invalid or expired token")
    return res[1]


def api_ctx(tenant_id: UUID, request: Request, user: User = Depends(api_user), db: Session = Depends(get_db)) -> tenancy.Ctx:
    ctx = tenancy.context_for(db, user, tenant_id, client_ip(request))
    key = getattr(request.state, "api_key", None)
    if key is not None:
        from .catalog_extras import scoped_ctx

        ctx = scoped_ctx(ctx, key)
    return ctx


# ---- Dashboard: HttpOnly session cookie + per-session CSRF token on every POST form


def web_user(request: Request, db: Session = Depends(get_db)) -> User:
    raw = request.cookies.get(COOKIE)
    res = auth.resolve_session(db, raw)
    if res is None:
        raise LoginRequired()
    request.state.session_raw = raw
    request.state.user = res[1]
    return res[1]


def web_ctx(tenant_id: UUID, request: Request, user: User = Depends(web_user), db: Session = Depends(get_db)) -> tenancy.Ctx:
    ctx = tenancy.context_for(db, user, tenant_id, client_ip(request))
    request.state.ctx = ctx
    return ctx


def check_csrf(request: Request, token: str | None) -> None:
    if not auth.csrf_ok(getattr(request.state, "session_raw", None), token):
        raise AppError(403, "Form expired or invalid (CSRF check failed). Reload the page and try again.")
