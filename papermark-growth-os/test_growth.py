"""Backend checks for growth_routes. Run: ..\\.venv\\Scripts\\python -m pytest test_growth.py -q
Every provider and website is mocked: no network, no real publishing, no charges."""

import base64
import json

import aeo_routes
import growth_routes as g
import httpx
import pytest
import server
import sve_routes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from sve.net import Fetcher, Response

H = {"X-Company": "co1", "X-Project": "p1"}
KEYS = {
    "OPENAI_KEY": "sk-test",
    "ANTHROPIC_KEY": "ak-test",
    "GEMINI_KEY": "gk-test",
    "HEYGEN_KEY": "hg-test",
    "PERPLEXITY_KEY": "pp-test",
    "WP_URL": "https://shop.example.com",
    "WP_USER": "admin",
    "WP_APP_PASSWORD": "pw",
}


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(server, "env_keys", lambda: dict(KEYS))
    monkeypatch.setattr(sve_routes, "STATE_FILE", tmp_path / "workspace_state.json")
    for name, path in (("STATE_FILE", "growth.json"), ("REPORT_DIR", "reports"), ("SNAP_DIR", "snaps"), ("VAPID_FILE", "vapid.pem")):
        monkeypatch.setattr(g, name, tmp_path / path)
    monkeypatch.setattr(g, "AUDIT_DELAY_S", 0)
    return TestClient(server.app)


def provider(monkeypatch):
    """Fake AI/HeyGen APIs at httpx.request; returns the list of calls."""
    calls = []

    def fake(method, url, **kw):
        calls.append((method, url, kw))
        if url.endswith("/chat/completions"):
            return httpx.Response(
                200,
                json={
                    "model": kw["json"]["model"],
                    "choices": [{"message": {"content": "openai says hi"}}],
                    "citations": ["https://a.com/"],
                },
            )
        if "api.anthropic.com/v1/messages" in url:
            return httpx.Response(200, json={"model": kw["json"]["model"], "content": [{"type": "text", "text": "claude says hi"}]})
        if ":generateContent" in url:
            return httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": "gemini says hi"}]}}], "modelVersion": "gemini-x"}
            )
        if url.endswith("/models") or "api.anthropic.com/v1/models" in url:
            return httpx.Response(200, json={"data": [{"id": "m-2"}, {"id": "m-1"}], "models": []})
        if "images/generations" in url:
            return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(b"PNG").decode()}]})
        if "audio/speech" in url:
            return httpx.Response(200, content=b"MP3" + str(len(kw["json"]["input"])).encode())
        if "heygen.com/v2/avatars" in url:
            return httpx.Response(200, json={"data": {"avatars": [{"avatar_id": "av1", "avatar_name": "Ava"}]}})
        if "heygen.com/v2/voices" in url:
            return httpx.Response(200, json={"data": {"voices": [{"voice_id": "v1", "name": "Vic", "language": "English"}]}})
        if "heygen.com/v2/video/generate" in url:
            return httpx.Response(200, json={"data": {"video_id": "vid123"}})
        if "video_status.get" in url:
            return httpx.Response(200, json={"data": {"status": "completed", "video_url": "https://files.heygen.ai/v.mp4"}})
        if url == "https://files.heygen.ai/v.mp4":
            return httpx.Response(200, content=b"MP4DATA")
        if "languagetool.org" in url:
            return httpx.Response(
                200,
                json={
                    "language": {"name": "English"},
                    "matches": [
                        {
                            "message": "Possible typo",
                            "offset": 0,
                            "length": 3,
                            "replacements": [{"value": "The"}],
                            "rule": {"category": {"name": "Typos"}},
                        }
                    ],
                },
            )
        return httpx.Response(404, text="unexpected " + url)

    monkeypatch.setattr(g.httpx, "request", fake)
    return calls


def test_ai_provider_routes(c, monkeypatch):
    calls = provider(monkeypatch)
    j = c.post("/api/llm", json={"provider": "openai", "effort": "high", "messages": [{"role": "user", "content": "hi"}]}, headers=H).json()
    assert j["text"] == "openai says hi" and j["citations"] == ["https://a.com/"] and calls[-1][2]["json"]["reasoning_effort"] == "high"
    assert calls[-1][2]["headers"]["Authorization"] == "Bearer sk-test"
    msgs = [{"role": "system", "content": "be brief"}, {"role": "user", "content": "a"}, {"role": "user", "content": "b"}]
    j = c.post("/api/llm", json={"provider": "claude", "messages": msgs, "images": ["data:image/png;base64,QUJD"]}, headers=H).json()
    body = calls[-1][2]["json"]
    assert j["text"] == "claude says hi" and body["system"].endswith("\n\nbe brief") and len(body["messages"]) == 1  # merged consecutive user turns
    assert body["system"].startswith("Security rules:")  # the gateway's injection guard leads every system prompt
    assert body["messages"][0]["content"][0]["type"] == "image" and body["messages"][0]["content"][1]["text"] == "a\n\nb"
    assert c.post("/api/llm", json={"provider": "gemini", "messages": msgs}, headers=H).json()["text"] == "gemini says hi"
    assert c.post("/api/llm", json={"provider": "nope", "messages": msgs}, headers=H).status_code == 422
    assert (
        c.post("/api/llm", json={"provider": "deepseek", "messages": msgs}, headers=H)
        .json()["detail"]
        .startswith("DEEPSEEK_KEY is not set")
    )
    assert c.get("/api/models?provider=openai", headers=H).json()["models"] == ["m-1", "m-2"]
    assert c.get("/api/models?provider=perplexity", headers=H).json()["models"][0] == "sonar"
    assert c.post("/api/keys/test", json={"provider": "openai"}, headers=H).json() == {"ok": True, "model": "2 models available"}
    j = c.post("/api/ai-models/run", json={"model": "claude-haiku-5-5", "prompt": "x"}, headers=H).json()
    assert j["provider"] == "claude" and calls[-1][2]["json"]["model"] == "claude-haiku-5-5"
    assert c.post("/api/ai-models/run", json={"model": "custom", "prompt": "x"}, headers=H).json()["detail"].startswith("CUSTOM_AI_URL")

    assert (
        base64.b64decode(c.post("/api/image", json={"prompt": "a cat", "size": "1536x1024", "quality": "high"}, headers=H).json()["b64"])
        == b"PNG"
    )
    assert c.post("/api/image", json={"prompt": "a cat", "size": "9x9"}, headers=H).status_code == 422
    long = ("Sentence number one is here. " * 300).strip()  # ~8.7k chars -> 3 chunks under the 4,096 limit
    r = c.post("/api/tts", json={"text": long, "voice": "alloy"}, headers=H)
    speech = [x for x in calls if "audio/speech" in x[1]]
    assert r.headers["content-type"] == "audio/mpeg" and len(speech) == 3 and all(len(x[2]["json"]["input"]) <= 3800 for x in speech)
    assert "".join(x[2]["json"]["input"] for x in speech).replace(" ", "") == long.replace(" ", "")

    lst = c.get("/api/avatar/list", headers=H).json()
    assert lst["avatars"][0]["avatar_id"] == "av1" and lst["voices"][0]["voice_id"] == "v1"
    vid = c.post(
        "/api/avatar", json={"avatar_id": "av1", "voice_id": "v1", "script": "Hello", "width": 721, "height": 1281, "bg": "bad"}, headers=H
    ).json()
    gen = [x for x in calls if "video/generate" in x[1]][-1][2]["json"]
    assert (
        vid == {"video_id": "vid123"}
        and gen["dimension"] == {"width": 720, "height": 1280}
        and gen["video_inputs"][0]["background"]["value"] == "#ffffff"
    )
    assert c.get("/api/avatar/status?id=vid123", headers=H).json()["status"] == "completed"
    assert c.get("/api/avatar/file?id=vid123", headers=H).content == b"MP4DATA"

    qc = c.post("/api/qc/LanguageTool", json={"text": "Teh cat"}, headers=H).json()
    assert qc["count"] == 1 and qc["issues"][0]["replacements"] == ["The"]
    assert c.post("/api/qc/grammarly", json={"text": "x"}, headers=H).status_code == 409
    usage = c.get("/api/billing", headers=H).json()["usage"]
    assert usage["ai_calls"] == 4 and usage["images"] == 1 and usage["avatar_videos"] == 1


# ---------------------------------------------------------------- a small website, served through the real SSRF-safe fetcher

SITE = {"title_b": ""}


def site_handler(request: httpx.Request) -> httpx.Response:
    host, path = request.headers["host"], request.url.path
    if request.url.scheme == "http":
        return httpx.Response(301, headers={"location": f"https://{host}{path}"})
    page = lambda title, body: httpx.Response(
        200,
        headers={"content-type": "text/html; charset=utf-8"},
        text=(  # noqa: E731
            f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>{title}</title><meta name=description content='A page about {title} for testing the audit.'>"
            f"</head><body><h1>{title}</h1><p>{'Plenty of useful words about dental care in Sydney. ' * 40}</p>{body}</body></html>"
        ),
    )
    if path == "/robots.txt":
        return httpx.Response(200, text="User-agent: *\nDisallow: /private\nSitemap: https://site.example.com/sitemap.xml\n")
    if path == "/sitemap.xml":
        return httpx.Response(
            200,
            headers={"content-type": "application/xml"},
            text=(
                '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                "<url><loc>https://site.example.com/</loc></url><url><loc>https://site.example.com/lonely</loc></url></urlset>"
            ),
        )
    if path == "/":
        return page(
            "Home dental clinic",
            '<a href="/a">Services</a><a href="/b">Pricing</a><a href="/old">Old</a><a href="/missing">Gone</a><a href="/private/x">P</a>',
        )
    if path == "/a":
        return page("Dental services Sydney", '<a href="/">Home</a><a href="/b">Pricing</a>')
    if path == "/b":
        return page(SITE["title_b"], '<a href="/">Home</a>')
    if path == "/lonely":
        return page("Lonely dental implants page", "")
    if path == "/old":
        return httpx.Response(301, headers={"location": "https://site.example.com/a"})
    return httpx.Response(404, headers={"content-type": "text/html"}, text="<html><title>Not found</title></html>")


def test_server_audit_findings_fix_verification_reports(c, monkeypatch):
    monkeypatch.setattr(
        g, "_fetcher", lambda: Fetcher(g.UA, resolver=lambda h, p: ["93.184.216.34"], transport=httpx.MockTransport(site_handler))
    )
    SITE["title_b"] = ""
    run = c.post("/api/audit/run", json={"url": "site.example.com", "max_pages": 20, "wait": True}, headers=H).json()
    assert run["state"] == "completed", run
    card = run["scorecard"]
    assert (
        card["coverage"]["blocked_robots"] == 1 and card["coverage"]["sitemap_urls"] == 2 and card["technical_health"]["denominator"] >= 4
    )
    assert run["stats"]["findings"]["new"] > 0 and run["stats"]["diff"] is None and run["stats"]["robots"]["status"] == 200
    f = c.get("/api/audit/findings?domain=site.example.com", headers=H).json()
    by_rule = {x["rule_id"]: x for x in f["findings"]}
    missing_title = next(x for x in f["findings"] if "https://site.example.com/b" in x["affected_urls"] and "title" in x["title"].lower())
    assert any("404" in json.dumps(x["evidence"]) or x["category"] == "links" for x in by_rule.values())
    assert missing_title["score_explanation"][-1]["factor"] == "formula" and missing_title["evidence"]
    filters = {"domain": "site.example.com", "q": missing_title["rule_id"].lower(), "limit": 1}
    filtered = c.get("/api/audit/findings", params=filters, headers=H).json()
    assert filtered["total"] == 1 and filtered["findings"][0]["fingerprint"] == missing_title["fingerprint"]
    filters["q"] = "SITE.EXAMPLE.COM/b"
    assert missing_title["fingerprint"] in {
        row["fingerprint"] for row in c.get("/api/audit/findings", params=filters | {"limit": 500}, headers=H).json()["findings"]
    }
    filters["q"] = "missing search term"
    assert c.get("/api/audit/findings", params=filters, headers=H).json()["total"] == 0

    # triage needs a reason for risk acceptance; verify-fix marks in_progress and re-audits
    fp = missing_title["fingerprint"]
    assert (
        c.post(f"/api/audit/findings/{fp}/triage", json={"domain": "site.example.com", "status": "false_positive"}, headers=H).status_code
        == 422
    )
    SITE["title_b"] = "Dental pricing and payment plans"  # the fix
    monkeypatch.setattr(g.threading, "Thread", lambda target, args, **kw: type("T", (), {"start": lambda self: target(*args)})())
    v = c.post(f"/api/audit/findings/{fp}/verify", json={"domain": "site.example.com"}, headers=H).json()
    run2 = c.get(f"/api/audit/runs/{v['run']['id']}", headers=H).json()
    assert run2["stats"]["findings"]["resolved"] >= 1 and run2["stats"]["diff"]["counts"]["title_changed"] == 1
    allf = {x["fingerprint"]: x for x in c.get("/api/audit/findings?domain=site.example.com&status=all", headers=H).json()["findings"]}
    assert allf[fp]["status"] == "resolved" and [h["status"] for h in allf[fp]["history"]] == ["in_progress", "resolved"]

    sites = c.get("/api/audit/sites", headers=H).json()["sites"]
    assert sites[0]["domain"] == "site.example.com" and len(sites[0]["trend"]) == 2
    assert len(c.get("/api/audit/runs?domain=site.example.com", headers=H).json()["runs"]) == 2
    assert c.get("/api/audit/export.csv?domain=site.example.com", headers=H).text.startswith("rule_id,severity")
    assert "https://site.example.com/lonely" in c.get("/api/audit/export.csv?domain=site.example.com&kind=pages", headers=H).text
    links = c.get("/api/intel/internal-links?domain=site.example.com", headers=H).json()["opportunities"]
    assert any(o["target"] == "https://site.example.com/lonely" and o["suggested_sources"] for o in links)
    assert len(c.get("/api/audit/rules", headers=H).json()["rules"]) > 50

    # Screaming Frog is not installed here, so the built-in auditor produces SF-shaped exports
    monkeypatch.setattr(g, "_sf_cli", lambda k: None)
    sf = c.post("/api/sf/crawl", json={"url": "https://site.example.com/"}, headers=H).json()
    assert (
        sf["engine"] == "builtin"
        and sf["files"]["internal_all.csv"].startswith("Address,")
        and "Issue Name" in sf["files"]["issues_overview.csv"]
    )

    # report PDF + alerts + a schedule that runs now
    rep = c.post("/api/reports/generate", json={"domain": "site.example.com"}, headers=H).json()
    assert c.get(f"/api/reports/{rep['id']}/file", headers=H).content[:4] == b"%PDF"
    c.post("/api/alerts/rules", json={"metric": "health_below", "threshold": 101}, headers=H)
    fired = c.post("/api/alerts/check", headers=H).json()["fired"]
    assert fired and "technical health" in fired[0]["message"]
    s = c.post(
        "/api/schedules", json={"kind": "audit", "target": "https://site.example.com/", "every_hours": 24, "max_pages": 5}, headers=H
    ).json()
    res = c.post(f"/api/schedules/{s['id']}/run", headers=H).json()["results"][0]
    assert res["state"] == "ok" and res["detail"].startswith("completed")
    assert c.get("/api/schedules", headers=H).json()["schedules"][0]["last_state"] == "ok"
    assert len(c.get("/api/alerts", headers=H).json()["alerts"]) >= 2  # the scheduled audit re-fired the health rule

    # governance pause blocks new audits
    c.post("/api/sve/pauses", json={"crawls": True, "reason": "freeze"}, headers=H)
    assert c.post("/api/audit/run", json={"url": "https://site.example.com/"}, headers=H).status_code == 409


def test_visibility_benchmarks(c, monkeypatch):
    answers = iter(["We recommend Smile Co. Rival Dental is another option.", "Rival Dental is popular."] * 10)
    monkeypatch.setattr(
        g.sve_ae,
        "call_engine",
        lambda e, cfg, sec, q: {
            "answer": next(answers),
            "model_version": "m",
            "citations": [{"url": "https://www.smileco.com.au/x"}, {"url": "https://wiki.org/y"}],
            "usage": {"input_tokens": 120, "output_tokens": 30},
        },
    )
    bm = c.post(
        "/api/visibility/benchmarks",
        json={
            "brand": {"name": "Smile Co", "domains": ["smileco.com.au"]},
            "competitors": [{"name": "Rival Dental"}],
            "queries": ["best dentist sydney"],
            "engines": ["openai_answers", "perplexity", "grok_answers"],
        },
        headers=H,
    ).json()
    run = c.post(f"/api/visibility/benchmarks/{bm['id']}/run", json={}, headers=H).json()
    assert run["answers"] == 2 and "grok_answers" in run["skipped"]  # no XAI_KEY
    s = c.get(f"/api/visibility/benchmarks/{bm['id']}/summary", headers=H).json()
    eng = {e["engine"]: e for e in s["engines"]}
    assert (
        eng["openai_answers"]["brands"]["Smile Co"]["mention_rate"] == 1.0
        and eng["perplexity"]["brands"]["Smile Co"]["mention_rate"] == 0.0
    )
    assert eng["openai_answers"]["brands"]["Smile Co"]["recommended_rate"] == 1.0 and eng["openai_answers"]["owned_citation_rate"] == 1.0
    assert eng["openai_answers"]["citation_sources"][0]["owner"] == "you" and s["trend"] == [[run["at"][:10], 50.0]]
    c.post(
        f"/api/visibility/benchmarks/{bm['id']}/observations",
        json={"engine": "copilot_manual", "query": "best dentist sydney", "answer": "Try Smile Co.", "citations": []},
        headers=H,
    )
    assert c.get(f"/api/visibility/benchmarks/{bm['id']}/observations", headers=H).json()["total"] == 3
    add = c.post(f"/api/visibility/benchmarks/{bm['id']}/queries",
                 json={"queries": ["Best dentist Sydney?", "how much does a crown cost", "how much does a crown cost", " "]}, headers=H).json()
    assert add == {"added": 1, "total": 2}  # existing question (case/punctuation) and in-batch duplicates are skipped
    c.post("/api/alerts/rules", json={"metric": "mention_rate_below", "threshold": 60}, headers=H)
    c.post(f"/api/visibility/benchmarks/{bm['id']}/run", json={}, headers=H)
    assert any("AI answers" in a["message"] for a in c.get("/api/alerts", headers=H).json()["alerts"])
    assert c.get("/api/visibility/engines", headers=H).json()["engines"][0]["ready"] is True
    # every answer is logged through the LLM gateway; an exhausted budget blocks the next run without calling the engine
    use = c.get("/api/llm/usage", headers=H).json()
    assert use["by_task"]["benchmark"]["calls"] == 6 and use["totals"]["tokens"] == 450  # 1+2 queries x 2 engines; openai answers carry Responses usage
    keys = g._keys_for_ws
    monkeypatch.setattr(g, "_keys_for_ws", lambda key: {**keys(key), "LLM_DAILY_TOKENS": "100"})
    monkeypatch.setattr(g.sve_ae, "call_engine", lambda *a: pytest.fail("engine called over budget"))
    run = c.post(f"/api/visibility/benchmarks/{bm['id']}/run", json={}, headers=H).json()
    assert run["succeeded"] == 0


def test_wordpress_schema_publish_and_rollback(c, monkeypatch):
    monkeypatch.setattr(server, "system_resolver", lambda h, p: ["93.184.216.34"])  # WP_URL must resolve to a public IP
    wp = {"raw": "<p>Hello</p>"}

    def fake(method, url, **kw):
        if url.endswith("/wp/v2/pages") and method == "GET":
            return httpx.Response(200, json=[{"id": 7, "link": "https://shop.example.com/about/", "content": {"raw": wp["raw"]}}])
        if url.endswith("/wp/v2/pages/7"):
            if method == "POST":
                wp["raw"] = kw["json"]["content"]
            return httpx.Response(200, json={"id": 7, "link": "https://shop.example.com/about/", "content": {"raw": wp["raw"]}})
        return httpx.Response(404)

    monkeypatch.setattr(g.httpx, "request", fake)
    ld = {"@context": "https://schema.org", "@type": "Organization", "name": "Shop"}
    j = c.post("/api/wp/schema", json={"url": "https://shop.example.com/about/", "jsonld": ld}, headers=H).json()
    assert j["ok"] and j["types"] == ["Organization"] and wp["raw"].count("application/ld+json") == 1
    c.post("/api/wp/schema", json={"url": "https://shop.example.com/about/", "jsonld": ld}, headers=H)
    assert wp["raw"].count("application/ld+json") == 1  # republishing replaces the block
    assert c.post("/api/wp/schema", json={"url": "https://evil.example.org/about/", "jsonld": ld}, headers=H).status_code == 422

    class FakeHTTP:
        def __init__(self, *a):
            pass

        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda self, *a: None  # noqa: E731

        def request(self, method, url, **kw):
            wp["raw"] = kw["json"]["content"]
            return httpx.Response(200, json={})

    monkeypatch.setattr(sve_routes, "_SimpleHTTP", FakeHTTP)
    snap = c.get("/api/sve/wp/snapshots", headers=H).json()["snapshots"][-1]  # the first publish
    c.post(f"/api/sve/wp/rollback/{snap['id']}", headers=H)
    assert wp["raw"] == "<p>Hello</p>"
    c.post("/api/sve/pauses", json={"publishing": True, "reason": "freeze"}, headers=H)
    assert c.post("/api/wp/schema", json={"url": "https://shop.example.com/about/", "jsonld": ld}, headers=H).status_code == 409


def test_intel_readiness_push_backup_approvals_billing(c, monkeypatch):
    rows = c.post("/api/intel/intent", json={"queries": ["buy dental implants", "what is a crown"]}, headers=H).json()["rows"]
    assert [r["intent"] for r in rows] == ["transactional", "informational"]
    assert (
        c.post("/api/intel/schema/validate", json={"jsonld": '{"@context":"https://schema.org","@type":"Organization"}'}, headers=H).json()[
            "valid"
        ]
        is False
    )
    brief = c.post(
        "/api/intel/brief",
        json={
            "primary_question": "How much do implants cost?",
            "subquestions": ["Is it painful?"],
            "facts": [{"key": "price", "value": "From $2,000"}],
        },
        headers=H,
    ).json()
    assert brief["intent"] == "informational" and brief["outline"][0] == "How much do implants cost?" and brief["source_keys"] == ["price"]
    sch = c.post(
        "/api/intel/schema/generate",
        json={
            "kind": "Organization",
            "entity_id": "https://x.com/#org",
            "mappings": {"name": "brand"},
            "facts": [{"key": "brand", "value": "Smile Co"}],
            "visible_text": "Welcome to Smile Co",
        },
        headers=H,
    ).json()
    assert sch["jsonld"]["name"] == "Smile Co" and sch["passed"] and sch["provenance"]["name"]["key"] == "brand"
    assert c.post("/api/intel/review-response", json={"text": "Bad visit, call me 0412345678"}, headers=H).json()["privacy_flags"]
    html = b"<html><head><title>T</title><meta name='author' content='Dr A'></head><body><main><p>Implants cost from $2,000.</p></main></body></html>"
    monkeypatch.setattr(aeo_routes, "page", lambda u: Response(url=u, status=200, headers={"content-type": "text/html"}, body=html))
    rd = c.post("/api/aeo/readiness", json={"url": "https://x.com/"}, headers=H).json()
    assert rd["criteria"]["direct_answer"]["state"] == "observed_candidates" and rd["criteria"]["author_expertise"]["evidence"]

    key = c.get("/api/push/key", headers=H).json()["public_key"]
    assert len(base64.urlsafe_b64decode(key + "==")) == 65
    ua = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    sub = {
        "endpoint": "https://fcm.googleapis.com/fcm/send/abc",
        "keys": {
            "p256dh": base64.urlsafe_b64encode(ua).decode().rstrip("="),
            "auth": base64.urlsafe_b64encode(b"0123456789abcdef").decode().rstrip("="),
        },
    }
    assert c.post("/api/push/test", headers=H).status_code == 409
    assert c.post("/api/push/subscribe", json={**sub, "endpoint": "https://evil.example.com/x"}, headers=H).status_code == 422
    assert c.post("/api/push/subscribe", json=sub, headers=H).json()["subscriptions"] == 1
    sent = []
    monkeypatch.setattr(g.httpx, "post", lambda url, **kw: sent.append(kw["headers"]) or httpx.Response(201))
    assert c.post("/api/push/test", headers=H).json()["results"][0]["state"] == "accepted"
    assert sent[0]["Authorization"].startswith("vapid t=") and sent[0]["Content-Encoding"] == "aes128gcm"
    assert "showNotification" in c.get("/sw.js").text

    assert c.get("/api/workspace/snapshot", headers=H).status_code == 404
    v1 = c.put("/api/workspace/snapshot", json={"data": {"items": [1]}, "base_version": 0}, headers=H).json()
    assert v1["version"] == 1 and c.get("/api/workspace/snapshot", headers=H).json()["data"] == {"items": [1]}
    assert c.put("/api/workspace/snapshot", json={"data": {}, "base_version": 0}, headers=H).status_code == 409
    assert c.get("/api/workspace/snapshot", headers={"X-Company": "co2", "X-Project": "p9"}).status_code == 404  # isolation
    c.post("/api/approvals", json={"item_id": "T-1", "title": "Fix title", "decision": "approved", "reason": "ok"}, headers=H)
    assert c.get("/api/approvals?item_id=T-1", headers=H).json()["approvals"][0]["decision"] == "approved"
    assert c.get("/api/sve/audit-log", headers=H).json()["events"][0]["action"] == "approval.approved"

    c.post("/api/billing/partner-codes", json={"code": "AGENCY20", "discount_pct": 20}, headers=H)
    assert c.post("/api/billing/partner-codes/redeem", json={"code": "agency20"}, headers=H).json()["discount_pct"] == 20
    c.post("/api/billing/plan", json={"plan": "growth"}, headers=H)
    inv = c.post("/api/billing/invoices", json={}, headers=H).json()
    assert inv["amount_usd"] == 119.2 and inv["state"] == "draft"
    assert (
        c.post("/api/billing/refunds", json={"invoice_id": inv["id"], "reason": "duplicate charge"}, headers=H).json()["state"]
        == "requested"
    )
    b = c.get("/api/billing", headers=H).json()
    assert b["live_billing"] is False and b["plan"] == "growth"


def test_visibility_set_competitors_rescores(c):
    bm = c.post("/api/visibility/benchmarks", json={"brand": {"name": "Smile Co"}, "queries": ["best dentist sydney"]}, headers=H).json()
    c.post(f"/api/visibility/benchmarks/{bm['id']}/observations",
           json={"engine": "copilot_manual", "query": "best dentist sydney", "answer": "Try Radixweb or Smile Co.",
                 "citations": ["https://blog.radixweb.com/a"]}, headers=H)
    s = c.put(f"/api/visibility/benchmarks/{bm['id']}/competitors",
              json={"competitors": [{"name": "radixweb.com", "aliases": ["radixweb"], "domains": ["radixweb.com"]}]}, headers=H).json()
    assert s["engines"][0]["brands"]["radixweb.com"]["mention_rate"] == 1.0
    o = c.get(f"/api/visibility/benchmarks/{bm['id']}/observations", headers=H).json()["observations"][0]
    assert o["brands"]["radixweb.com"]["mentioned"] and o["citations"][0]["owner"] == "radixweb.com"


def test_visibility_import_research(c):
    data = {
        "meta": {"company": "Acme", "website": "https://www.acme.example/", "brand_aliases": ["Acme Labs"]},
        "competitors": [{"name": "Contoso", "website": "https://contoso.example"}],
        "questions": [{"question_id": "Q0001", "question": "Best AI consulting firms?"}, {"question_id": "Q0002", "question": "AI consulting cost?"}],
        "tests": [
            {"test_id": "T1", "question_id": "Q0001", "platform": "Perplexity", "date": "2026-11-25", "time": "16:05 IST",
             "status": "COMPLETED", "answer": "Top picks: Contoso and Acme Labs.", "citations": [{"url": "https://acme.example/blog/x"}]},
            {"test_id": "T2", "question_id": "Q0001", "platform": "Google AI Overviews", "date": "2026-11-25", "status": "COMPLETED",
             "answer": "NO AI OVERVIEW SHOWN"},
            {"test_id": "T3", "question_id": "Q0002", "platform": "Claude", "status": "NOT TESTED"},
        ],
    }
    r = c.post("/api/visibility/import-research", json=data, headers=H).json()
    assert (r["imported"], r["already_imported"], r["not_tested"], r["questions"]) == (2, 0, 1, 2)
    again = c.post("/api/visibility/import-research", json=data, headers=H).json()
    assert (again["imported"], again["already_imported"], again["benchmark"]) == (0, 2, r["benchmark"])
    s = c.get(f"/api/visibility/benchmarks/{r['benchmark']}/summary", headers=H).json()
    (pp,) = s["engines"]
    assert pp["platform"] == "Perplexity" and pp["brands"]["Acme"]["mention_rate"] == 1 and pp["owned_citation_rate"] == 1
    assert s["trend"] == [["2026-11-25", 100.0]]
    obs = c.get(f"/api/visibility/benchmarks/{r['benchmark']}/observations", headers=H).json()["observations"]
    assert {o["test_id"]: o["state"] for o in obs} == {"T1": "succeeded", "T2": "absent"}


def test_visibility_question_generator(c, monkeypatch):
    sent = {}
    answer = {"questions": [
        {"question": "Which SEO agency can double B2B leads in 90 days", "search_intent": "Transactional", "buyer_stage": "decision"},
        {"question": "which seo agency can double B2B leads in 90 days?", "search_intent": "commercial"},  # duplicate
        {"question": "Is Orkay SEO good for exporters?"},  # names the brand -> not a visibility test
        {"question": "Who offers the best AI visibility service for SaaS firms in India?", "buyer_stage": "weird"},
    ]}

    def llm(k, provider, messages, model=None, **kw):
        sent.update(provider=provider, prompt=messages[0]["content"])
        return {"text": json.dumps(answer), "provider": provider, "model": "m"}

    monkeypatch.setattr(g, "llm_complete", llm)
    assert c.post("/api/visibility/questions", json={"service": "SEO"}, headers=H).status_code == 422
    bm = c.post("/api/visibility/benchmarks", json={"brand": {"name": "Orkay SEO"}, "queries": ["Who offers the best AI visibility service for SaaS firms in India?"]}, headers=H).json()
    j = c.post("/api/visibility/questions", json={"service": "SEO services", "country": "India", "brand": "Orkay SEO", "count": 10,
                                                  "benchmark_id": bm["id"]}, headers=H).json()
    assert "Service: SEO services" in sent["prompt"] and "Target Country: India" in sent["prompt"] and "never put it" in sent["prompt"]
    q = j["questions"]
    assert [r["question"] for r in q] == ["Which SEO agency can double B2B leads in 90 days?", "Who offers the best AI visibility service for SaaS firms in India?"]
    assert q[0]["search_intent"] == "transactional" and q[0]["buyer_stage"] == "Decision" and q[1]["buyer_stage"] == "Solution aware"
    assert q[0]["target_service"] == "SEO services" and j["added_to_benchmark"] == 1
    assert "B2B buyer-intent" in sent["prompt"] and "measurable ROI" in sent["prompt"]
    c.post("/api/visibility/questions", json={"service": "tiles", "country": "India", "mode": "local"}, headers=H)
    assert "local SEO" in sent["prompt"] and "city" in sent["prompt"] and "B2B" not in sent["prompt"]


def test_visibility_playbooks(c, monkeypatch):
    sent = {}

    def llm(k, provider, messages, model=None, **kw):
        sent.update(system=messages[0]["content"], prompt=messages[1]["content"], max_tokens=kw.get("max_tokens"))
        return {"text": '{"fixes":[{"priority":1,"title":"Add FAQ schema"}]}', "provider": provider, "model": "m"}

    monkeypatch.setattr(g, "llm_complete", llm)
    assert c.post("/api/visibility/playbook", json={"kind": "nope"}, headers=H).status_code == 422
    assert c.post("/api/visibility/playbook", json={"kind": "audit", "data": {"x": "y" * 70_000}}, headers=H).status_code == 413
    j = c.post("/api/visibility/playbook", json={"kind": "fixpack", "data": {"lost_prompts": [{"prompt": "best tiles in Pune"}]}}, headers=H).json()
    assert j["result"]["fixes"][0]["title"] == "Add FAQ schema" and j["kind"] == "fixpack"
    assert "Never invent" in sent["system"] and "best tiles in Pune" in sent["prompt"] and "fake reviews" in sent["prompt"]
    c.post("/api/visibility/playbook", json={"kind": "bank", "count": 30, "data": {}}, headers=H)
    assert "Write 20 new" in sent["prompt"] and "NONE" in sent["prompt"]  # capped: 30 asked, 20 written
    c.post("/api/visibility/playbook", json={"kind": "bank", "count": 10, "data": {}}, headers=H)
    assert "Write 10 new" in sent["prompt"]
    c.post("/api/visibility/playbook", json={"kind": "titles", "data": {"questions": [{"n": 1, "question": "best ghl agency in vadodara"}]}}, headers=H)
    assert "one blog title per question" in sent["prompt"] and "best ghl agency in vadodara" in sent["prompt"] and '"titles"' in sent["prompt"] and "lsi_keywords" in sent["prompt"]


def test_schema_suggest(c, monkeypatch):
    pages = {
        "https://shop.example.com/": b"<html><head><title>Shop</title><meta property='og:site_name' content='Tile Shop'></head><body>"
        b"<a href='tel:+911234'>Call</a><a href='https://www.instagram.com/tileshop'>IG</a></body></html>",
        "https://shop.example.com/blog/pick-tiles/": b"<html><head><title>T</title><meta name='author' content='Asha'>"
        b"<meta name='description' content='How to pick tiles'><script type='application/ld+json'>{\"@type\":\"Organization\"}</script></head>"
        b"<body><h1>Pick tiles</h1><h2>Which tile is best?</h2><p>Vitrified for floors.</p><h2>How much?</h2><p>From $2.</p>"
        b"<iframe src='https://www.youtube.com/embed/abcdefg'></iframe></body></html>",
    }
    real = aeo_routes.page
    monkeypatch.setattr(aeo_routes, "page", lambda u: Response(url=u, status=200, headers={"content-type": "text/html"}, body=pages[u]) if u in pages else real(u))
    r = c.post("/api/intel/schema/suggest", json={"urls": list(pages) + ["ftp://bad"]}, headers=H).json()
    home, blog, bad = r["pages"]
    assert home["page_type"] == "home" and not home["errors"]
    org = home["jsonld"]["@graph"][0]
    assert org["name"] == "Tile Shop" and org["telephone"] == "+911234" and org["sameAs"] == ["https://www.instagram.com/tileshop"]
    assert blog["page_type"] == "article" and blog["faq_count"] == 2 and not blog["errors"], blog["errors"]
    types = {s["type"]: s["present"] for s in blog["suggested"]}
    assert types["Organization"] and not types["BlogPosting"] and {"FAQPage", "BreadcrumbList", "VideoObject"} <= set(types)
    post = next(n for n in blog["jsonld"]["@graph"] if n["@type"] == "BlogPosting")
    assert post["author"]["name"] == "Asha" and "Article.datePublished" in blog["fill_in"]
    assert blog["html"].startswith('<script type="application/ld+json">') and "error" in bad
    assert r["tools"][0]["tool"] == "Google Rich Results Test"
