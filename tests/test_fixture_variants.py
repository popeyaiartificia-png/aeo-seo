"""TST-004: exact expected findings for local, ecommerce and 501-page fixtures."""
from urllib.parse import urlsplit

import pytest
from conftest import crawl_site
from fixtures.sites import FixtureWeb
from fixtures.vertical_sites import (
    ECOMMERCE_EXPECTED,
    LARGE_EXPECTED,
    LOCAL_EXPECTED,
    ecommerce_site,
    large_site,
    local_site,
)
from sqlalchemy import select

from sve.models import Finding, Page


@pytest.mark.parametrize("host,factory,expected,count", [
    ("local-gold.test", local_site, LOCAL_EXPECTED, 3),
    ("shop-gold.test", ecommerce_site, ECOMMERCE_EXPECTED, 5),
    ("large-gold.test", large_site, LARGE_EXPECTED, 501),
])
def test_vertical_gold_findings_are_exact_and_complete(db, make_user, host, factory, expected, count):
    _, tenant = make_user()
    fixture = FixtureWeb({host: factory()}, http_redirect={host})
    fetcher = fixture.fetcher()
    try:
        site, run = crawl_site(db, tenant, host, fetcher)
    finally:
        fetcher.close()
    assert run.state == "completed" and not run.stats["rule_errors"]
    pages = list(db.scalars(select(Page).where(Page.run_id == run.id)))
    assert len(pages) == count
    assert all(p.status_code == 200 for p in pages)
    findings = list(db.scalars(select(Finding).where(Finding.site_id == site.id)))
    actual = {(f.rule_id, urlsplit(f.target).path if f.target.startswith("https://") else f.target) for f in findings}
    assert actual == set(expected), {"unexpected": actual - set(expected), "missed": set(expected) - actual}
    assert all(f.evidence and f.validation_method for f in findings)
    if host == "shop-gold.test":
        assert run.scorecard["indexability"] == {"html_pages": 5, "indexable": 3, "noindex": 1, "canonicalised_elsewhere": 1}
