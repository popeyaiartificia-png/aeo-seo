"""Test harness: a real PostgreSQL (embedded via pgserver locally, a service container in CI) with migrations
applied as a NON-superuser table owner, so row-level security is genuinely enforced in tests.

Set SVE_TEST_DATABASE_URL to use an existing database instead (the role must not be a superuser)."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
_server = None


def pytest_configure(config):
    global _server
    url = os.environ.get("SVE_TEST_DATABASE_URL")
    if not url:
        import tempfile

        import pgserver

        _server = pgserver.get_server(Path(tempfile.mkdtemp(prefix="sve-pg-")), cleanup_mode="stop")
        _server.psql("CREATE ROLE sve LOGIN PASSWORD 'sve' NOSUPERUSER; CREATE DATABASE sve_test OWNER sve;")
        u = urlsplit(_server.get_uri())
        url = f"postgresql+psycopg://sve:sve@{u.hostname}:{u.port}/sve_test"
    os.environ.update(SVE_DATABASE_URL=url, SVE_ENV="test", SVE_CRAWL_DELAY_S="0", SVE_SECRET_KEY="test-secret-key-" + "x" * 32)
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")


def pytest_unconfigure(config):
    import atexit

    from sve.db import get_engine

    get_engine().dispose()
    if _server is not None:
        atexit.unregister(_server._cleanup)
        _server._cleanup()


@pytest.fixture(autouse=True)
def clean_db():
    from sqlalchemy import text

    from sve.db import get_engine
    from sve.models import Base

    yield
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(t.name for t in Base.metadata.sorted_tables)} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db():
    from sve.db import SessionLocal

    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def fixture_web():
    from fixtures.sites import web

    return web()


@pytest.fixture
def client(fixture_web):
    from fastapi.testclient import TestClient

    from sve.deps import get_fetcher
    from sve.main import create_app

    app = create_app()
    app.dependency_overrides[get_fetcher] = fixture_web.fetcher
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def csrf_of(html: str) -> str:
    m = re.search(r'name="csrf" value="([^"]+)"', html)
    assert m, "no csrf field on page"
    return m[1]


@pytest.fixture
def make_user(db):
    """Create a user + owned workspace directly; returns (user, tenant)."""
    from sve import tenancy

    def make(email="owner@example.com", password="correct horse battery", org="Acme Agency"):
        user = tenancy.signup(db, email, password, "Test User", org, "127.0.0.1")
        tenant = tenancy.tenants_for(db, user)[0][0]
        return user, tenant

    return make


@pytest.fixture
def login(client):
    """Sign in through the real form; returns the CSRF token for later POSTs."""

    def do(email="owner@example.com", password="correct horse battery") -> str:
        page = client.get("/login")
        r = client.post("/login", data={"email": email, "password": password, "csrf": csrf_of(page.text), "next": "/"})
        assert r.status_code == 200, r.text
        return csrf_of(r.text)

    return do


@pytest.fixture
def api_token(client):
    def do(email="owner@example.com", password="correct horse battery") -> dict:
        r = client.post("/api/v1/auth/token", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}

    return do


def crawl_site(db, tenant, host: str, fetcher, *, verified=True):
    """Create a site and run its crawl job synchronously through the real worker path."""
    from sqlalchemy import select

    from sve import jobs, tenancy
    from sve.auth import utcnow
    from sve.models import CrawlRun, Membership, Site, User

    user = db.scalar(select(User).join(Membership, Membership.user_id == User.id)
                     .where(Membership.tenant_id == tenant.id))
    ctx = tenancy.context_for(db, user, tenant.id)
    tenant.plan = "pro"
    site = db.scalar(select(Site).where(Site.tenant_id == tenant.id, Site.domain == host))
    if site is None:
        site = tenancy.create_site(db, ctx, url=f"https://{host}/", authorized=True)
    if verified and not site.verified_at:
        site.verified_at = utcnow()
    db.commit()
    run = tenancy.start_crawl(db, ctx, site)
    while jobs.run_one(fetcher=fetcher):
        pass
    db.expire_all()
    return site, db.get(CrawlRun, run.id)
