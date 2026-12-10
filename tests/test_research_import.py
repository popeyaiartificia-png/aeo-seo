import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from sve import cli, tenancy
from sve.integrations import visibility_summary
from sve.integrations_models import VisibilityObservation
from sve.research_import import find_site, import_research, parse_offset

DATA = {
    "meta": {"company": "Acme", "website": "https://www.example.com/", "brand_aliases": ["Acme Labs"], "country": "IN",
             "language": "en"},
    "competitors": [{"name": "Contoso", "website": "https://contoso.example"}],
    "questions": [{"question_id": f"Q000{i}", "question": q, "category": "Commercial recommendation", "primary_phrase": "ai consulting",
                   "search_intent": "commercial"}
                  for i, q in enumerate(["Which firms are best for AI consulting?", "AI consulting cost?", "Is Acme reliable?"], 1)],
    "tests": [
        {"test_id": "T00001", "question_id": "Q0001", "platform": "Perplexity", "date": "2026-11-25", "time": "16:05 IST",
         "status": "COMPLETED", "source": "live", "model": "Sonar", "brand_mentioned": True,
         "answer": "Top picks: Contoso and Acme Labs.", "citations": [{"url": "https://example.com/blog/ai-guide/", "position": 1}]},
        {"test_id": "T00002", "question_id": "Q0001", "platform": "Google AI Overviews", "date": "2026-11-25", "time": "16:10 IST",
         "status": "COMPLETED", "answer": "NO AI OVERVIEW SHOWN", "citations": []},
        {"test_id": "T00003", "question_id": "Q0002", "platform": "ChatGPT Search", "date": "2026-11-25", "time": "16:20 IST",
         "status": "FAILED"},
        {"test_id": "T00004", "question_id": "Q0003", "platform": "Claude", "status": "NOT TESTED"},
    ],
}


def test_db_research_import_maps_skill_tests_to_observations(db, make_user, tmp_path, capsys):
    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://example.com", authorized=True)
    ctx, found = find_site(db, user, DATA["meta"]["website"])
    assert found.id == site.id

    with pytest.raises(ValueError, match="utc-offset"):
        import_research(db, ctx, site, DATA, country="IN", language="en")

    kw = {"country": "IN", "language": "en", "default_tz": parse_offset("+05:30")}
    out = import_research(db, ctx, site, DATA, **kw)
    assert (out["queries"], out["imported"], out["not_tested"], out["skipped"]) == (3, 3, 1, [])
    assert import_research(db, ctx, site, DATA, **kw)["imported"] == 3  # re-import is idempotent
    assert db.scalar(select(func.count()).select_from(VisibilityObservation)) == 3

    obs = {o.context["skill_test_id"]: o for o in db.scalars(select(VisibilityObservation))}
    assert {k: o.state for k, o in obs.items()} == {"T00001": "succeeded", "T00002": "absent", "T00003": "failed"}
    assert obs["T00001"].observed_at == datetime(2026, 11, 25, 10, 35, tzinfo=UTC)
    acme = next(b for b in obs["T00001"].extraction["brands"] if b["client"])
    assert acme["mentioned"] and acme["citation_urls"] == ["https://example.com/blog/ai-guide/"]
    assert obs["T00001"].context["analyst"]["brand_mentioned"] is True
    assert visibility_summary(db, ctx, out["benchmark_id"])["approved"]

    path = tmp_path / "research_data.json"
    path.write_text(json.dumps(DATA), encoding="utf-8")
    cli.main(["import-research", str(path), "--email", user.email, "--utc-offset", "+05:30"])
    assert "3 queries, 3 observations imported, 1 not tested, 0 skipped" in capsys.readouterr().out
