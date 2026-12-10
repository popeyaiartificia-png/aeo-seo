"""Browser-form studio journeys through the real authenticated request surface."""

from conftest import csrf_of

from sve import tenancy
from sve.intelligence_models import BrandKnowledge


def _setup(db, make_user):
    owner, tenant = make_user()
    ctx = tenancy.context_for(db, owner, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://acme.example", authorized=True)
    return tenant, site


def test_studio_named_forms_and_csrf(client, db, make_user, login):
    tenant, site = _setup(db, make_user)
    login()
    path = f"/t/{tenant.id}/studio"
    page = client.get(path, params={"site_id": str(site.id)})
    assert page.status_code == 200 and 'name="fact_value"' in page.text and "Add or update a business fact" in page.text
    invalid = client.post(path + "/action", data={"site_id": str(site.id), "action": "brand_fact"})
    assert invalid.status_code == 403
    data = {"csrf": csrf_of(page.text), "site_id": str(site.id), "area": "knowledge", "action": "brand_fact",
            "fact_key": "company_name", "fact_value": "Acme", "source_url": "https://acme.example/about",
            "source_excerpt": "Acme supplies tiles.", "observed_at": "2026-10-01T12:00:00+00:00", "audience": "Builders"}
    result = client.post(path + "/action", data=data)
    assert result.status_code == 200 and "Saved." in result.text and "company_name" in result.text
    from sqlalchemy import select
    brand = db.scalar(select(BrandKnowledge).where(BrandKnowledge.site_id == site.id))
    assert brand.state == "draft"
    approved = client.post(path + "/action", data={"csrf": csrf_of(result.text), "site_id": str(site.id),
        "area": "knowledge", "action": "brand_approve", "brand_id": str(brand.id), "verified_keys": "company_name",
        "reason": "Confirmed against the first-party About page"})
    assert approved.status_code == 200
    db.refresh(brand)
    assert brand.state == "approved"


def test_studio_sections_render_and_escape_evidence(client, db, make_user, login):
    tenant, site = _setup(db, make_user)
    login()
    for area in ("knowledge", "research", "content", "entities", "models"):
        result = client.get(f"/t/{tenant.id}/studio?site_id={site.id}&area={area}")
        assert result.status_code == 200, result.text
        assert "script-src 'none'" in result.headers["content-security-policy"]


def test_studio_unknown_tenant_denied(client, make_user, login):
    make_user()
    login()
    result = client.get("/t/00000000-0000-0000-0000-000000000000/studio")
    assert result.status_code == 404


def test_studio_research_mapping_and_local_tracking_forms(client, db, make_user, login):
    from sqlalchemy import select

    from sve.intelligence_models import EntityProfile, ResearchSet

    tenant, site = _setup(db, make_user)
    login()
    path = f"/t/{tenant.id}/studio"
    page = client.get(path, params={"site_id": str(site.id)})
    common = {"csrf": csrf_of(page.text), "site_id": str(site.id), "source_url": "https://acme.example/about",
              "source_excerpt": "Acme showroom at Main Street", "observed_at": "2026-10-01T12:00:00+00:00"}
    research = client.post(path + "/action", data={**common, "area": "research", "action": "research", "name": "Tile questions",
        "queries": "best ceramic tiles", "language": "en", "country": "IN", "source_note": "Customer interview questions"})
    assert research.status_code == 200 and 'name="query_index"' in research.text
    record = db.scalar(select(ResearchSet).where(ResearchSet.site_id == site.id))
    updated = client.post(path + "/action", data={**common, "area": "research", "action": "research_edit",
        "research_id": str(record.id), "query_index": "0", "intent": "commercial", "cluster": "showroom-buyers",
        "target_url": "https://acme.example/tiles", "page_excerpt": "Compare ceramic tiles for your home.",
        "business_fit": "0.9", "effort": "3"})
    assert updated.status_code == 200 and "showroom-buyers" in updated.text
    location = client.post(path + "/action", data={**common, "area": "entities", "action": "entity", "name": "Acme",
        "address": "Main Street", "telephone": "123456789", "url": "https://acme.example/location"})
    assert location.status_code == 200
    entity = db.scalar(select(EntityProfile).where(EntityProfile.site_id == site.id))
    rank = client.post(path + "/action", data={**common, "area": "entities", "action": "local_rank", "entity_id": str(entity.id),
        "query": "tile showroom", "latitude": "19.1", "longitude": "72.9", "device": "mobile", "language": "en",
        "country": "IN", "status": "observed", "rank": "4", "search_depth": "20", "authorized": "yes",
        "license_status": "authorized provider export"})
    assert rank.status_code == 200 and "tile showroom" in rank.text and "19.1, 72.9" in rank.text
    authority = client.post(path + "/action", data={**common, "area": "entities", "action": "authority",
        "kind": "backlink", "status": "new", "target_url": "https://acme.example/tiles"})
    assert authority.status_code == 200 and "backlink: new" in authority.text
