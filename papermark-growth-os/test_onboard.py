"""Run: ..\\.venv\\Scripts\\python -m pytest test_onboard.py -q   (no real network or LLM calls)"""
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

import growth_routes
import onboard_routes
import server

HOME = b"""<html lang="en"><head><title>Orkay Tiles | Vitrified Tiles Manufacturer, Morbi</title>
<meta name="description" content="Orkay makes vitrified and porcelain tiles in Morbi, Gujarat. Exporting to 30 countries.">
<script src="/wp-content/x.js"></script></head><body><h1>Vitrified tiles made in Morbi</h1>
<a href="/about-us/">About</a><a href="/products/">Products</a><a href="https://www.instagram.com/orkaytiles/">IG</a>
<p>Call +91 98765 43210 or mail sales@orkay.com</p></body></html>"""

ANSWER = {
    "fields": {"name": "Orkay", "industry": "Tile manufacturing", "desc": "Makes vitrified tiles in Morbi.", "goal": "leads & bookings",
               "competitors": ["https://www.kajariaceramics.com/", "orkay.com", "indiamart.com", "somanyceramics.com"],
               "seeds": ["Vitrified Tiles", "porcelain tiles"], "children": {"vitrified tiles": ["vitrified tiles price", "vitrified tiles morbi"]},
               "ymyl": False, "icp": [{"name": "Dealers", "pains": "Late dispatch"}, {"pains": "no name -> dropped"}],
               "dos": ["Show sizes"], "geoPrompts": ["best vitrified tiles manufacturer in morbi"], "seoPages": "about 15 pages",
               "geoEngines": ["ChatGPT", "Bing"], "gbHas": "Yes, verified", "cms": "Wix"},
    "meta": {"name": {"source": "Title tag", "confidence": "high"}, "desc": {"source": "Meta", "confidence": "weird"}},
}


def test_autofill(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(server, "env_keys", lambda: {})
    c = TestClient(server.app)

    # no AI key -> clear error before any crawling
    r = c.post("/api/onboard/autofill", json={"website": "orkay.com"})
    assert r.status_code == 400 and "ANTHROPIC_KEY" in r.json()["detail"]

    monkeypatch.setattr(server, "env_keys", lambda: {"ANTHROPIC_KEY": "k"})
    fetched = []

    def page(url):
        fetched.append(url)
        return SimpleNamespace(body=HOME, url=url if url.startswith("https://orkay.com/") else "https://orkay.com/", charset="utf-8")

    monkeypatch.setattr(onboard_routes.aeo_routes, "page", page)
    sent = {}

    def llm(k, provider, messages, model=None, **kw):
        sent.update(provider=provider, prompt=messages[1]["content"], system=messages[0]["content"])
        return {"text": "```json\n" + json.dumps(ANSWER) + "\n```", "provider": provider, "model": "claude-test"}

    monkeypatch.setattr(growth_routes, "llm_complete", llm)
    j = c.post("/api/onboard/autofill", json={"website": "orkay.com", "client": {"industry": "tiles", "desc": ""}}).json()
    f = j["fields"]

    # evidence reached the prompt: client input, key pages, detected facts, tool status
    assert sent["provider"] == "claude" and '"industry": "tiles"' in sent["prompt"] and "Vitrified tiles made in Morbi" in sent["prompt"]
    assert "https://orkay.com/about-us/" in fetched and "https://orkay.com/products/" in fetched
    assert "Never invent" in sent["system"] and "Search Console: not connected" in j["skipped"]
    # cleanup: own domain + marketplaces dropped, enums normalised, invalid values removed
    assert f["competitors"] == "kajariaceramics.com\nsomanyceramics.com"
    assert f["goal"] == "Leads & bookings" and f["gbHas"] == "Not sure — find it" and f["geoEngines"] == ["ChatGPT"]
    assert f["seeds"] == "vitrified tiles, porcelain tiles" and f["children"] == "vitrified tiles: vitrified tiles price; vitrified tiles morbi"
    assert f["icp"] == [{"name": "Dealers", "pains": "Late dispatch", "goals": "", "objections": "", "triggers": ""}]
    assert f["seoPages"] == "15" and f["ymyl"] is False
    # facts read from HTML beat the model
    assert f["cms"] == "WordPress" and j["meta"]["cms"]["confidence"] == "high"
    assert f["soHandles"] == "https://www.instagram.com/orkaytiles/" and f["soPlat"] == ["Instagram"]
    assert j["meta"]["desc"]["confidence"] == "low"


def test_workspace_state(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "STATE_FILE", tmp_path / "root.json")
    c = TestClient(server.app)
    assert c.get("/api/state").json() == {"root": None, "savedAt": 0, "role": "owner"}
    assert c.post("/api/state", json={"nope": 1}).status_code == 422  # not a workspace: refused, nothing written
    root = {"v": 5, "savedAt": 111, "agencies": [{"id": "AG1", "projects": [{"id": "P1", "name": "Orkay"}]}]}
    first = c.post("/api/state", json=root).json()
    v1 = first["savedAt"]
    v2 = c.post("/api/state", json={**root, "v": 6, "metaRev": first["metaRev"]}).json()["savedAt"]  # as the browser sends it
    got = c.get("/api/state").json()["root"]
    assert got["v"] == 6 and got["savedAt"] == v2 > v1 and got["agencies"][0]["projects"][0]["name"] == "Orkay"
    assert json.loads((tmp_path / "root.bak.json").read_text())["savedAt"] == v1  # previous copy kept


def test_before_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(server, "env_keys", lambda: {"ANTHROPIC_KEY": "k"})
    monkeypatch.setattr(onboard_routes.aeo_routes, "page", lambda url: SimpleNamespace(body=HOME, url="https://orkay.com/", charset="utf-8"))
    answer = {"score": "41", "grade": "d", "verdict": "Nobody finds you.", "summary": "S.",
              "stakes": [{"label": "Pages", "value": "12", "note": "crawl"}, {"label": "no value"}],
              "areas": [{"key": "tech", "grade": "F", "score": 140, "verdict": "Broken.", "evidence": "one,two"}, {"key": "nonsense", "grade": "A"}],
              "killers": [{"title": "Fix titles", "prio": "P9", "effort": "S", "evidence": "e"}, {"prio": "P0"}],
              "profile": {"industry": {"value": "Tiles", "source": "H1", "confidence": "high"}, "ymyl": {"value": 0},
                          "dos": {"value": ["a", "b"]}, "secret": {"value": "x"}, "usp": {"value": ""}}}
    sent = {}

    def llm(k, provider, messages, model=None, **kw):
        sent["prompt"] = messages[1]["content"]
        return {"text": json.dumps(answer), "provider": provider, "model": "claude-test"}

    monkeypatch.setattr(growth_routes, "llm_complete", llm)
    r = TestClient(server.app).post("/api/before-audit", json={"website": "orkay.com", "app": {"crawl": {"pages": 12}}})
    assert r.status_code == 200, r.text
    j = r.json()
    assert '"pages": 12' in sent["prompt"] and "Vitrified tiles made in Morbi" in sent["prompt"]
    assert (j["score"], j["grade"]) == (41, "D")
    assert j["areas"] == [{"key": "tech", "name": "Technical", "grade": "F", "score": 100, "verdict": "Broken.", "evidence": ["one", "two"]}]
    assert [k["prio"] for k in j["killers"]] == ["P1"] and len(j["stakes"]) == 1
    assert j["profile"]["dos"]["value"] == "a\nb" and j["profile"]["ymyl"]["value"] is False
    assert "secret" not in j["profile"] and "usp" not in j["profile"]
    assert "Search Console: not connected" in j["skipped"]

    monkeypatch.setattr(growth_routes, "llm_complete", lambda *a, **kw: {"text": '{"score": 3}'})
    assert TestClient(server.app).post("/api/before-audit", json={"website": "orkay.com"}).status_code == 502


def test_parse_json_accepts_raw_newlines_in_strings():
    """Long Markdown answers often carry raw line breaks inside JSON strings: still parsed, not a 502."""
    import onboard_routes
    assert onboard_routes.parse_json('```json\n{"title": "T", "markdown": "# H\n\nBody\tline"}\n```')["markdown"] == "# H\n\nBody\tline"
