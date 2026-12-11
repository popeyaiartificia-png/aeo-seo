"""Postgres storage round trip. Runs only with TEST_DATABASE_URL set (a throwaway database: it is wiped)."""
import json
import os

import pytest

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


def test_roundtrip_import_and_ai_context(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", URL)
    import db
    db._conn, db._seen = None, {}
    db._run(lambda c: c.execute("drop schema if exists app cascade"))
    db._conn = None

    growth = {"workspaces": {
        "AG1::P1": {
            "rank": {"projects": {"R1": {"keywords": {"KW-1": {"keyword": "dentist pune", "tags": ["local"], "history": [
                {"date": "2026-12-01", "position": 9, "url": "https://a.example/x"},
                {"date": "2026-12-08", "position": 4, "url": "https://a.example/x", "snippet_owned": True}]}}}}},
            "blogs": {"B1": {"posts": {"PST-1": {"id": "PST-1", "title": "Braces cost", "status": "live", "tags": ["cost"],
                                                 "body": "x" * 900, "created_at": "2026-12-02"}}}},
            "sites": {"a.example": {"runs": {"RUN-1": {"id": "RUN-1", "state": "completed", "pages": 3,
                                                       "created_at": "2026-12-03T00:00:00+00:00", "scorecard": {"s": 80}}}}}},
        "AG1::P2": {}}}
    f = tmp_path / "growth.json"
    f.write_text(json.dumps(growth))
    assert db.load("growth", f) == growth                     # imported once from the file
    db._seen.clear()
    assert db.load("growth", tmp_path / "missing.json") == growth  # read back from the database

    root = {"savedAt": 1, "cur": {"a": "AG1", "p": "P1"}, "agencies": [
        {"id": "AG1", "name": "Co", "projects": [{"id": "P1", "name": "Bright", "domain": "a.example", "state": {"t": [1]}},
                                                 {"id": "P2", "name": "Two", "domain": "b.example", "state": {}}]}]}
    db.save("root", root)
    db._seen.clear()
    assert db.load("root") == root                             # split per project, joined back in order

    db.save("governance", {"workspaces": {"AG1::P1": {
        "brand_facts": [{"claim": "Open since 2001", "source_url": "https://a.example/about", "approved": True, "valid_until": ""},
                        {"claim": "Old offer", "source_url": "s", "approved": True, "valid_until": "2020-01-01"}],
        "prohibited_claims": [{"phrase": "painless", "reason": "regulator"}]}}, "shares": {}})

    # only changed rows are written; a removed project is deleted
    db.load("growth")  # the app always loads before it saves
    stamp = db._seen[("growth", "AG1::P1")][0]
    growth["workspaces"].pop("AG1::P2")
    db.save("growth", growth)
    assert db._seen[("growth", "AG1::P1")][0] == stamp
    assert set(db.load("growth")["workspaces"]) == {"AG1::P1"}

    ctx = db.ai_context("AG1::P1")
    assert ctx["project"]["name"] == "Bright"
    assert ctx["brand_facts"] == [{"claim": "Open since 2001", "source": "https://a.example/about"}]  # expired one dropped
    assert ctx["never_claim"] == ["painless"]
    assert ctx["keywords"][0] | {} == {"keyword": "dentist pune", "position": 4, "previous": 9,
                                       "url": "https://a.example/x", "owns_snippet": True}
    assert ctx["recent_posts"] == [{"title": "Braces cost", "status": "live", "tags": ["cost"]}]
    assert ctx["latest_audits"][0]["scorecard"] == {"s": 80}


def test_llm_usage_log(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    import db
    db._conn, db._seen = None, {}
    db.usage_append({"at": "2026-12-01T10:00:00+00:00", "tenant": "AG1::P1", "tokens": 5})
    db.usage_append({"at": "2026-12-02T10:00:00+00:00", "tenant": "AG1::P2", "tokens": 7})
    assert [r["tokens"] for r in db.usage_rows("2026-12-01")] == [5, 7]
    assert [r["tokens"] for r in db.usage_rows("2026-12-01", "AG1::P2")] == [7]
