"""ASGI app: routers, security headers, correlation ids, error handling, health checks."""

from __future__ import annotations

import logging
import re
import secrets
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import (
    __version__,
    api,
    execution_api,
    integrations_api,
    intelligence_api,
    logs,
    measurement_ui,
    operations,
    studio,
    web,
    workspace,
)
from .aeo import router as aeo_router
from .bot_probes import router as bot_probe_router
from .catalog_extras import router as catalog_router
from .cms_automation import router as cms_router
from .config import get_settings
from .db import SessionLocal
from .deps import LoginRequired
from .errors import AppError
from .features_web import router as features_router
from .limits import RequestGuardMiddleware
from .reports import router as reports_router
from .search_data import router as search_data_router
from .tools_web import router as tools_router

log = logging.getLogger("sve.http")
CSP = ("default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self' data:; form-action 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; object-src 'none'")


def _take(response, name: str) -> str | None:
    value = response.headers.get(name)
    if value is not None:
        del response.headers[name]
    return value


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_for_runtime()
    logs.configure()
    app = FastAPI(title="Artificia Search Visibility Engine", version=__version__, docs_url="/api/docs",
                  redoc_url=None, openapi_url="/api/openapi.json")
    app.add_middleware(RequestGuardMiddleware)
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
    app.include_router(api.router)
    app.include_router(intelligence_api.router)
    app.include_router(integrations_api.router)
    app.include_router(integrations_api.browser_router)
    app.include_router(execution_api.router)
    app.include_router(operations.router)
    app.include_router(web.router)
    app.include_router(studio.router)
    app.include_router(measurement_ui.router)
    app.include_router(workspace.router)
    app.include_router(bot_probe_router)
    app.include_router(aeo_router)
    app.include_router(tools_router)
    app.include_router(reports_router)
    app.include_router(search_data_router)
    app.include_router(cms_router)
    app.include_router(features_router)
    app.include_router(catalog_router)

    @app.middleware("http")
    async def headers_and_correlation(request: Request, call_next):
        supplied = request.headers.get("x-request-id", "")[:64]
        rid = supplied if re.fullmatch(r"[a-zA-Z0-9_.:-]{1,64}", supplied) else secrets.token_hex(8)
        token = logs.request_id.set(rid)
        started, status = time.monotonic(), 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            elapsed = (time.monotonic() - started) * 1000
            logs.observe_http(status, elapsed)
            log.info("request completed", extra={"ctx": {"status": status, "elapsed_ms": round(elapsed, 2),
                                                         "method": request.method}})
            logs.request_id.reset(token)
        response.headers.update({
            "X-Request-ID": rid, "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin", "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        })
        if not request.url.path.startswith("/api/docs"):
            policy = CSP
            # Two narrowly scoped, route-declared exceptions; markers are stripped before the response leaves.
            ancestors = _take(response, "X-SVE-Frame-Ancestors")
            if ancestors and re.fullmatch(r"'self'( https://[a-z0-9.-]+)*", ancestors):
                policy = policy.replace("frame-ancestors 'none'", f"frame-ancestors {ancestors}")
                del response.headers["X-Frame-Options"]  # CSP frame-ancestors governs embedding
            if _take(response, "X-SVE-Allow-Script") == "1":
                policy = policy.replace("script-src 'none'", "script-src 'self'; connect-src 'self'; worker-src 'self'")
            response.headers["Content-Security-Policy"] = policy
        if not request.url.path.startswith("/static"):
            response.headers.setdefault("Cache-Control", "no-store")
        if settings.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    def _is_api(request: Request) -> bool:
        return request.url.path.startswith("/api/")

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        if _is_api(request):
            return JSONResponse({"detail": exc.message}, status_code=exc.status)
        return web.render(request, "error.html", exc.status, message=exc.message)

    @app.exception_handler(LoginRequired)
    async def login_required(request: Request, exc: LoginRequired):
        nxt = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login?next={web.safe_next(nxt)}", status_code=303)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if _is_api(request):
            return JSONResponse({"detail": [{k: e[k] for k in ("loc", "msg", "type")} for e in exc.errors()]}, status_code=422)
        return web.render(request, "error.html", 422, message="Some fields were missing or invalid.")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        if _is_api(request):
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        return web.render(request, "error.html", exc.status_code, message="Page not found." if exc.status_code == 404 else str(exc.detail))

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error", extra={"ctx": {"path": request.url.path}})
        if _is_api(request):
            return JSONResponse({"detail": "Internal error", "request_id": logs.request_id.get()}, status_code=500)
        return web.render(request, "error.html", 500, message="Something went wrong. The error has been logged.")

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", include_in_schema=False)
    def readyz():
        try:
            with SessionLocal() as db:
                revision = db.scalar(text("SELECT version_num FROM alembic_version"))
                unsafe_role = db.scalar(text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"))
                if revision != "0004" or unsafe_role:
                    return JSONResponse({"status": "schema or database-role configuration requires attention"}, status_code=503)
        except Exception:
            return JSONResponse({"status": "database unavailable"}, status_code=503)
        return {"status": "ready"}

    return app


app = create_app()
