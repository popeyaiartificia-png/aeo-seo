"""Demo workspace seeding uses the real services and is clearly marked as demo data."""

from sqlalchemy import func, select

from sve import demo, integrations, tenancy
from sve.integrations_models import MetricPoint, VisibilityObservation
from sve.models import CrawlRun, Finding, Site, User


def test_demo_seed_builds_a_labelled_workspace(db, make_user, client, login):
    make_user(email="demo-owner@example.com")
    tid = demo.seed("demo-owner@example.com")
    user = db.scalar(select(User).where(User.email == "demo-owner@example.com"))
    ctx = tenancy.context_for(db, user, tid)
    sites = db.scalars(select(Site).where(Site.tenant_id == ctx.tenant.id)).all()
    assert len(sites) == 2 and all(s.profile.get("demo") and s.domain.endswith(".example") for s in sites)
    assert db.scalar(select(func.count()).select_from(Finding).where(Finding.tenant_id == ctx.tenant.id)) > 20
    assert db.scalar(select(func.count()).select_from(VisibilityObservation).where(VisibilityObservation.tenant_id == ctx.tenant.id)) == 200
    assert db.scalar(select(func.count()).select_from(MetricPoint).where(MetricPoint.tenant_id == ctx.tenant.id)) > 1000
    bench = integrations.visibility_summary
    assert bench
    login("demo-owner@example.com")
    page = client.get(f"/t/{tid}")
    assert page.status_code == 200 and "Demo workspace" in page.text and "Mentioned by AI engines" in page.text
    assert "Northwind Tiles" in page.text and "chatgpt.com" in page.text
    for site in sites:  # every screen a demo visitor is likely to open
        for path in (f"/t/{tid}/sites/{site.id}", f"/t/{tid}/sites/{site.id}/findings", f"/t/{tid}/measurements?site_id={site.id}&area=visibility",
                     f"/t/{tid}/measurements?site_id={site.id}&area=reports", f"/t/{tid}/measurements?site_id={site.id}&area=connections",
                     f"/t/{tid}/studio?site_id={site.id}", f"/t/{tid}/workflows", f"/t/{tid}/features?site_id={site.id}"):
            assert client.get(path).status_code == 200, path
    for run in db.scalars(select(CrawlRun).where(CrawlRun.tenant_id == ctx.tenant.id).limit(2)):
        assert client.get(f"/t/{tid}/runs/{run.id}").status_code == 200
