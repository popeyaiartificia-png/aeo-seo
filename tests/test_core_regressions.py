from types import SimpleNamespace

import pytest

from sve import auth, findings, robots, rules, tenancy
from sve.errors import AppError


@pytest.mark.parametrize("state,status,data", [
    ("failed", None, {}), ("blocked_robots", None, {}), ("blocked_unsafe", None, {}),
    ("fetched", 503, {}), ("fetched", 200, {"title": "Fixed", "truncated": True}),
])
def test_failed_recrawl_never_proves_resolution(state, status, data):
    url = "https://example.com/"
    cd = rules.CrawlData(url, {url: rules.PageView(url, state, status, None, 0, data, "t")},
                        set(), robots.Robots(), {}, None)
    finding = SimpleNamespace(rule_id="ONP-001", category="on_page", affected_urls=[url], evidence=[])
    assert not findings.resolution_observed(finding, cd)


def test_link_target_must_be_reobserved_to_resolve():
    source, target = "https://example.com/", "https://example.com/broken"
    cd = rules.CrawlData(source, {source: rules.PageView(source, "fetched", 200, None, 0, {"title": "Home"}, "t")},
                        set(), robots.Robots(), {}, None)
    f = SimpleNamespace(rule_id="HTTP-001", category="links", affected_urls=[source], evidence=[{"url": target}])
    assert not findings.resolution_observed(f, cd)
    cd.pages[target] = rules.PageView(target, "fetched", 200, None, 1, {"title": "Fixed"}, "t")
    assert findings.resolution_observed(f, cd)


def test_enrolling_again_cannot_disable_existing_mfa():
    user = SimpleNamespace(totp_enabled=True, totp_secret_enc="keep-this-secret")
    with pytest.raises(AppError, match="Disable the existing"):
        auth.start_totp(user)
    assert user.totp_enabled and user.totp_secret_enc == "keep-this-secret"


def test_schedule_changes_replace_pending_jobs(db, make_user):
    from sqlalchemy import select

    from sve.models import Job

    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://example.com", authorized=True)
    tenancy.update_schedule(db, ctx, site, 7)
    tenancy.update_schedule(db, ctx, site, 1)
    pending = list(db.scalars(select(Job).where(Job.kind == "schedule_crawl", Job.state == "queued")))
    assert len(pending) == 1
    tenancy.update_schedule(db, ctx, site, None)
    assert not list(db.scalars(select(Job).where(Job.kind == "schedule_crawl", Job.state == "queued")))
