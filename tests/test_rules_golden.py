"""Golden-fixture accuracy gate (TST-004, TST-005, REL-03): per-rule precision and recall on labelled sites.

Any missed defect (recall < 1) or any extra finding (precision < 1, i.e. a false positive) fails the build.
Thresholds are 1.0 because fixtures are unambiguous; real-site thresholds are set with the domain lead."""

from collections import defaultdict
from urllib.parse import urlsplit

import pytest
from conftest import crawl_site
from fixtures.sites import BROKEN_EXPECTED, DOWN_EXPECTED
from sqlalchemy import select

from sve import rules
from sve.models import Finding


def _key(f: Finding):
    if f.target == "site":
        return f.rule_id, "site"
    if f.target.startswith("http"):
        return f.rule_id, urlsplit(f.target).path + (f"?{urlsplit(f.target).query}" if urlsplit(f.target).query else "")
    return f.rule_id, tuple(sorted(urlsplit(u).path for u in f.affected_urls))


def _expected(items):
    return {(r, tuple(sorted(t)) if isinstance(t, list) else t) for r, t in items}


def _score(found: set, expected: set) -> dict:
    per = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for r, _ in found & expected:
        per[r]["tp"] += 1
    for r, _ in found - expected:
        per[r]["fp"] += 1
    for r, _ in expected - found:
        per[r]["fn"] += 1
    for v in per.values():
        v["precision"] = v["tp"] / (v["tp"] + v["fp"]) if v["tp"] + v["fp"] else 1.0
        v["recall"] = v["tp"] / (v["tp"] + v["fn"]) if v["tp"] + v["fn"] else 1.0
    return dict(per)


@pytest.mark.parametrize("host,expected", [("clean.test", []), ("broken.test", BROKEN_EXPECTED), ("down.test", DOWN_EXPECTED)])
def test_precision_recall(db, make_user, fixture_web, host, expected):
    _, tenant = make_user()
    site, run = crawl_site(db, tenant, host, fixture_web.fetcher())
    assert run.state == "completed", run.error
    assert not run.stats["rule_errors"]
    found = {_key(f) for f in db.scalars(select(Finding).where(Finding.site_id == site.id))}
    exp = _expected(expected)
    scores = _score(found, exp)
    print(f"\n{host}: " + ", ".join(f"{r} P={v['precision']:.2f} R={v['recall']:.2f}" for r, v in sorted(scores.items())))
    assert found - exp == set(), f"false positives: {sorted(found - exp)}"
    assert exp - found == set(), f"missed: {sorted(exp - found)}"


def test_every_rule_has_a_golden_case():
    covered = {r for r, _ in BROKEN_EXPECTED + DOWN_EXPECTED}
    untested_in_fixtures = set(rules.RULES) - covered
    assert untested_in_fixtures == {"CRAWL-001", "PERF-005"}, untested_in_fixtures  # unit-tested: CRAWL-001, PERF-005 (timing)


def test_finding_evidence_contract(db, make_user, fixture_web):
    """AT-04 / EXE-001: every finding carries reproducible evidence, rule version, validation and explained priority."""
    _, tenant = make_user()
    site, _ = crawl_site(db, tenant, "broken.test", fixture_web.fetcher())
    items = db.scalars(select(Finding).where(Finding.site_id == site.id)).all()
    assert len(items) == len(BROKEN_EXPECTED)
    for f in items:
        assert f.rule_version and f.validation_method and f.recommendation and f.observation
        assert f.severity in rules.SEVERITIES and 0 < f.confidence <= 1 and f.fix_risk in ("green", "amber", "red")
        assert f.evidence and all({"source", "observed_at", "url", "field", "value", "test"} <= set(e) for e in f.evidence)
        assert any(e["factor"] == "formula" for e in f.score_explanation) and f.priority > 0


def test_recurrence_resolution_and_regression(db, make_user, fixture_web):
    _, tenant = make_user()
    host = fixture_web.sites["broken.test"]
    site, _ = crawl_site(db, tenant, "broken.test", fixture_web.fetcher())
    missing_title = db.scalar(select(Finding).where(Finding.site_id == site.id, Finding.rule_id == "ONP-001"))

    # Same site again: no duplicates, occurrences increment.
    _, run2 = crawl_site(db, tenant, "broken.test", fixture_web.fetcher())
    assert run2.stats["findings"]["new"] == 0
    db.refresh(missing_title)
    assert missing_title.occurrences == 2 and missing_title.status == "open"
    assert run2.stats["diff"]["counts"]["new"] == 0

    # Fix the page: the finding is resolved only because the URL was re-observed.
    from fixtures.sites import html
    host["/no-title/"] = html("Now it has a proper title", "<main><h1>Fixed</h1><p>" + "word " * 150 + "</p></main>")
    _, run3 = crawl_site(db, tenant, "broken.test", fixture_web.fetcher())
    db.refresh(missing_title)
    assert missing_title.status == "resolved" and missing_title.resolved_run_id == run3.id
    assert any(c["url"].endswith("/no-title/") for c in run3.stats["diff"]["title_changed"])

    # Break it again: regression is flagged.
    host["/no-title/"] = html(None, "<main><h1>Broken again</h1><p>" + "word " * 150 + "</p></main>")
    _, run4 = crawl_site(db, tenant, "broken.test", fixture_web.fetcher())
    db.refresh(missing_title)
    assert missing_title.status == "open" and missing_title.regressions == 1
    assert run4.stats["findings"]["regressed"] == 1


def test_triage_status_survives_recrawl(db, make_user, fixture_web):
    from sve import tenancy

    user, tenant = make_user()
    site, _ = crawl_site(db, tenant, "broken.test", fixture_web.fetcher())
    f = db.scalar(select(Finding).where(Finding.site_id == site.id, Finding.rule_id == "ONP-007"))
    ctx = tenancy.context_for(db, user, tenant.id)
    tenancy.set_finding_status(db, ctx, f.id, "false_positive", "Two H1s are intentional on this landing page")
    crawl_site(db, tenant, "broken.test", fixture_web.fetcher())
    db.refresh(f)
    assert f.status == "false_positive" and f.occurrences == 2


def test_scorecard_denominators(db, make_user, fixture_web):
    _, tenant = make_user()
    _, run = crawl_site(db, tenant, "clean.test", fixture_web.fetcher())
    sc = run.scorecard
    th = sc["technical_health"]
    assert th["value"] == 100.0 and th["numerator"] == th["denominator"] == 7  # 9 HTML pages - noindex thank-you - canonicalised print copy
    assert sc["indexability"] == {"html_pages": 9, "indexable": 7, "noindex": 1, "canonicalised_elsewhere": 1}
    assert sc["coverage"]["blocked_robots"] == 1 and sc["coverage"]["sitemap_urls"] == sc["coverage"]["sitemap_urls_crawled"] == 7
    assert "does not mean" in th["limitations"]
