"""Grounding, editorial gates, provenance, model failure and tenant-boundary regression checks."""

import json

import httpx
import pytest

from sve import intelligence as s
from sve import tenancy
from sve.errors import AppError
from sve.intelligence_models import BrandKnowledge, ModelPolicy, PromptVersion


def source(**kw):
    return {"url": "https://acme.example/about", "observed_at": "2026-10-01T12:00:00+00:00", "method": "manual_review",
            "excerpt": "Acme supplies ceramic tiles.", "license_status": "first_party", **kw}


def facts():
    return [{"key": "name", "value": "Acme", "source": source()},
            {"key": "service", "value": "Acme supplies ceramic tiles.", "source": source()}]


def output(**kw):
    return {"status": "draft", "text": "Acme supplies ceramic tiles.",
            "claims": [{"text": "Acme supplies ceramic tiles.", "fact_key": "service"}],
            "confidence": 0.9, "reasons": [], **kw}


@pytest.mark.parametrize("bad", [{"url": "file:///etc/passwd"}, {"observed_at": "not-a-date"},
                                  {"observed_at": "2026-10-01T12:00:00"}, {"method": ""},
                                  {"observed_at": "2099-10-01T12:00:00+00:00"}])
def test_source_requires_provenance(bad):
    with pytest.raises(AppError):
        s.validate_source(source(**bad), require_excerpt=True)


def test_research_does_not_invent_demand_or_infer_cannibalisation_from_keywords():
    q = {"query": "best ceramic tiles", "country": "IN", "language": "en", "source": source()}
    report = s.analyse_research([{**q, "target_url": "https://acme.example/a"},
                                 {**q, "target_url": "https://acme.example/b"}], {})
    assert report["queries"][0]["score_explanation"]["demand"] is None
    assert report["queries"][0]["classification"]["intent"] == "commercial"
    assert report["cannibalisation"] == []


def test_research_requires_content_evidence_for_overlap():
    q = {"query": "best ceramic tiles", "country": "IN", "language": "en", "source": source(),
         "page_excerpt": "Ceramic tiles comparison and buying guide for indoor floors and walls."}
    report = s.analyse_research([{**q, "target_url": "https://acme.example/a"},
                                 {**q, "target_url": "https://acme.example/b"}], {})
    assert len(report["cannibalisation"]) == 1
    assert report["cannibalisation"][0]["status"] == "needs_review"


def test_unlicensed_keyword_metrics_are_rejected():
    q = {"query": "tiles", "country": "IN", "language": "en", "metrics": {"volume": 100},
         "source": source(license_status="")}
    with pytest.raises(AppError, match="licensing"):
        s.analyse_research([q], {})


def test_gap_and_refresh_carry_sample_and_window_limits():
    q = {"query": "tiles", "country": "IN", "language": "en", "metrics": {"clicks": 50},
         "source": source(), "previous_metrics": {"clicks": 100}, "previous_source": source(),
         "competitor_urls": ["https://other.example/tiles"]}
    result = s.analyse_research([q], {})
    assert len(result["gaps"]) == len(result["refresh"]) == 1
    assert "seasonality" in result["refresh"][0]["note"]


def test_content_detects_unsupported_claims_and_brand_violations():
    body = "# Ceramic tile guide\nAcme guarantees number one rankings. " + "Useful advice for selecting tiles. " * 5
    result = s.validate_content(body, {"entities": ["Acme"], "conversion_goal": "contact"}, facts(),
                                ["number one rankings"], [{"text": "Acme guarantees", "fact_key": "service"}])
    assert not result["passed"] and result["sensitive"]
    assert any("Prohibited" in e for e in result["errors"])
    assert any("Claim does not match" in e for e in result["errors"])


def test_content_duplicate_check_requires_editorial_action():
    body = "# Guide\nAcme supplies ceramic tiles. " + "Choose materials based on your needs. " * 10
    result = s.validate_content(body, {}, facts(), [], output()["claims"], [{"reference": "other", "body": body}])
    assert not result["passed"] and result["duplicates"][0]["similarity"] == 1


def test_content_success_still_requires_human_review():
    body = "# Guide\nAcme supplies ceramic tiles. " + "Choose materials based on your needs. " * 5
    result = s.validate_content(body, {}, facts(), [], output()["claims"])
    assert result["passed"] and result["human_review_required"]
    assert "source_accuracy" in result["checks_required"]


def test_schema_uses_verified_mapping_and_visible_text():
    result = s.generate_schema("Organization", "https://acme.example/#company", {"name": "name"}, facts(), "Acme")
    assert result["passed"] and result["jsonld"]["name"] == "Acme"
    assert result["rich_result_eligibility"] == "not_evaluated"
    assert "logo" in result["recommended_property_check"]["missing_if_applicable"]
    hidden = s.generate_schema("Organization", "https://acme.example/#company", {"name": "name"}, facts(), "Other")
    assert not hidden["passed"]
    with pytest.raises(AppError):
        s.generate_schema("Organization", "https://acme.example/#company", {"aggregateRating": "name"}, facts(), "Acme")


def test_schema_graph_rejects_duplicates_and_unresolved_entities():
    graph = {"@graph": [{"@id": "https://e.example/#a", "@type": "Organization", "name": "Acme"},
                        {"@id": "https://e.example/#a", "provider": {"@id": "https://e.example/#missing"}}]}
    errors = s.validate_schema_graph(graph)
    assert any("Duplicate" in e for e in errors)
    assert any("Unresolved" in e for e in errors)


def test_entity_comparison_retains_conflicting_source():
    report = s.compare_entity({"name": "Acme", "address": "1 Main Street", "telephone": "123"},
                              [{"source": source(), "authorized": True, "fields": {"telephone": "456"}}])
    assert report["conflicts"][0]["source"]["url"] == source()["url"]
    assert report["conflicts"][0]["canonical"] == "123"


def test_review_response_never_publishes_or_repeats_sensitive_details():
    result = s.review_response("Please email patient@example.com about my diagnosis.")
    assert result["needs_approval"] and result["privacy_flags"]
    assert "patient@" not in result["draft"]


def test_model_schema_rejects_extra_fields_and_abstains_without_evidence():
    with pytest.raises(AppError):
        s.validate_model_output(output(tool_call={"name": "publish"}), facts())
    assert s.validate_model_output(output(confidence=0.3), facts()).status == "abstain"
    assert s.validate_model_output(output(), []).status == "abstain"


def test_model_unknown_claim_goes_to_review():
    result = s.validate_model_output(output(claims=[{"fact_key": "fake", "text": "Acme is certified."}]), facts())
    assert result.status == "needs_human_review"


def test_model_redaction_nested_secrets_and_identifiers():
    result = s.redact_input({"password": "secret", "sources": [{"text": "person@example.com Bearer abcde"}]})
    assert result["password"] == "[redacted]"
    assert "person@example.com" not in result["sources"][0]["text"]
    assert "abcde" not in result["sources"][0]["text"]


def test_provider_adapter_has_no_tools_and_parses_usage(monkeypatch):
    monkeypatch.setenv("SVE_AI_OPENAI_API_KEY", "test-placeholder")
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body)
        return httpx.Response(200, json={"status": "completed", "output": [{"content": [
            {"type": "output_text", "text": json.dumps(output())}]}], "usage": {"input_tokens": 30, "output_tokens": 20}})

    result = s.provider_call({"provider": "openai", "model": "configured-model"}, "Draft safely", {"facts": facts()}, 100,
                              transport=httpx.MockTransport(handler))
    assert result["input_tokens"] == 30 and result["output_tokens"] == 20
    assert "tools" not in seen[0] and seen[0]["store"] is False
    assert "untrusted_evidence" in seen[0]["input"]


def test_provider_outage_and_refusal_are_explicit(monkeypatch):
    monkeypatch.setenv("SVE_AI_OPENAI_API_KEY", "test-placeholder")
    route = {"provider": "openai", "model": "configured-model"}
    with pytest.raises(AppError, match="rate limit"):
        s.provider_call(route, "Draft safely", {}, 100, transport=httpx.MockTransport(lambda req: httpx.Response(429)))
    with pytest.raises(AppError, match="refused"):
        s.provider_call(route, "Draft safely", {}, 100, transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
            "status": "completed", "output": [{"content": [{"type": "refusal", "refusal": "No"}]}]})))


def test_local_provider_format_and_incomplete_detection(monkeypatch):
    monkeypatch.setenv("SVE_AI_OLLAMA_URL", "http://127.0.0.1:11434")

    def handler(req):
        payload = json.loads(req.content)
        assert payload["stream"] is False and payload["format"]["additionalProperties"] is False
        assert payload["options"]["num_predict"] == 100
        return httpx.Response(200, json={"done": True, "done_reason": "length", "message": {"content": "{}"}})

    with pytest.raises(AppError, match="incomplete"):
        s.provider_call({"provider": "ollama", "model": "local"}, "Draft safely", {}, 100,
                        transport=httpx.MockTransport(handler))


def test_evaluation_does_not_invent_live_benchmark_results():
    result = s.evaluate_outputs([{"name": "low confidence", "facts": facts(), "output": output(confidence=0.2),
                                 "expected_status": "abstain"}])
    assert result["pass_rate"] == 1
    assert "supplied captured outputs" in result["limitation"]


def test_manual_clusters_split_and_preserve_entities():
    q = {"query": "best ceramic tiles", "country": "IN", "language": "en", "source": source()}
    report = s.analyse_research([{**q, "cluster": "kitchen", "entities": ["ceramic"], "subtopics": ["kitchen floors"]},
                                 {**q, "cluster": "bathroom"}], {})
    assert [r["cluster"] for r in report["queries"]] == ["kitchen", "bathroom"]
    assert len(report["clusters"]) == 2 and report["clusters"][0]["entities"] == ["ceramic"]
    assert all(c["manual"] and len(c["queries"]) == 1 for c in report["clusters"])


def test_schema_replacement_preserves_other_nodes_and_roll_back_copy():
    previous = {"@context": "https://schema.org", "@graph": [
        {"@type": "Organization", "@id": "https://acme.example/#company", "name": "Old name"},
        {"@type": "Person", "@id": "https://acme.example/#author", "name": "Verified Author"}]}
    result = s.generate_schema("Organization", "https://acme.example/#company", {"name": "name"}, facts(), "Acme", previous)
    assert result["passed"] and result["deployment_action"] == "replace_matching_entity"
    assert result["jsonld"]["@graph"][1] == previous["@graph"][1]
    assert result["jsonld"]["@graph"][0]["name"] == "Acme"
    assert result["before"]["@graph"][0]["name"] == "Old name" and "Old name" in result["diff"]


def test_schema_nested_facts_and_platform_checks_remain_separate():
    supplied = [*facts(), {"key": "offers", "value": {"@type": "Offer", "price": "25", "priceCurrency": "USD"},
                           "source": source(excerpt="25 USD") }]
    result = s.generate_schema("Product", "https://acme.example/#tile", {"name": "name", "offers": "offers"},
                                supplied, "Acme tile costs 25 USD")
    assert result["passed"] and result["platform_required_property_check"]["supported_type"]
    assert result["rich_result_eligibility"] == "not_evaluated"
    hidden = s.generate_schema("Product", "https://acme.example/#tile", {"name": "name", "offers": "offers"},
                                supplied, "Acme tile costs 25")
    assert not hidden["passed"]


def test_location_brief_cannot_repeat_one_fact_as_unique_evidence():
    brand = BrandKnowledge(state="approved", facts=facts())
    with pytest.raises(AppError, match="two location-specific"):
        s.build_brief({"kind": "location", "unique_evidence_keys": ["name", "name"]}, brand)


def test_content_voice_and_filler_remain_explainable_review_signals():
    body = "# Acme guide\n" + "This awesome solution meets your needs. " * 5
    report = s.validate_content(body, {}, facts(), [], [], voice={"avoid": ["awesome"], "preferred_terms": ["ceramic"]})
    assert report["passed"] and any("Brand voice" in w for w in report["warnings"])
    assert any("repeated sentences" in w for w in report["warnings"])
    assert report["brand_voice_review"]["guidance"]["preferred_terms"] == ["ceramic"]


def test_uncited_model_output_and_secret_query_parameters_are_guarded():
    assert s.validate_model_output(output(claims=[]), facts()).status == "needs_human_review"
    assert "do-not-send" not in s.redact_input("https://example.test?access_token=do-not-send&ok=1")


def create_context(db, make_user):
    owner, tenant = make_user()
    ctx = tenancy.context_for(db, owner, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://acme.example", authorized=True)
    brand = s.save_brand(db, ctx, site.id, {"facts": facts(), "voice": {}, "audience": "Tile buyers", "prohibited_claims": []})
    s.approve_brand(db, ctx, brand.id, ["name", "service"], "Checked the first-party company page")
    return ctx, site, brand


def test_editorial_workflow_immutable_versions_and_approval(db, make_user):
    ctx, site, brand = create_context(db, make_user)
    brief = s.create_brief(db, ctx, site.id, {"brand_id": brand.id, "kind": "article", "target_url": "https://acme.example/guide",
        "primary_question": "How to choose ceramic tiles?", "intent": "informational", "subquestions": ["What matters?"],
        "entities": ["Acme"], "internal_links": [], "conversion_goal": "contact", "unique_evidence_keys": []})
    with pytest.raises(AppError, match="validation"):
        s.review_asset(db, ctx, brief.id, {}, "Looks good to me", True)
    body = "# Ceramic tiles\nAcme supplies ceramic tiles. Contact our team. " + "Choose materials based on your needs. " * 5
    draft = s.revise_content(db, ctx, brief.id, body, output()["claims"], "Create first reviewed draft")
    assert draft.family_id == brief.family_id and draft.version == 2 and brief.body == ""
    s.validate_asset(db, ctx, draft.id)
    s.review_asset(db, ctx, draft.id, dict.fromkeys(s.REVIEW_CHECKS, True), "Reviewed sources, usefulness and language", True)
    assert draft.state == "approved" and draft.reviewed_by == ctx.user.id
    revision = s.revise_content(db, ctx, draft.id, body + " More detail.", output()["claims"], "Refresh after new feedback")
    assert draft.state == "approved" and revision.state == "draft"
    assert s.content_diff(draft, revision)["before"] == body


def test_intelligence_cross_tenant_resource_cannot_be_read(db, make_user):
    ctx, _, brand = create_context(db, make_user)
    other, tenant_b = make_user("other@example.com", org="Other Org")
    other_ctx = tenancy.context_for(db, other, tenant_b.id)
    with pytest.raises(AppError, match="Not found"):
        s.scoped(db, other_ctx, BrandKnowledge, brand.id)


def test_model_reservation_fallback_usage_and_budget(db, make_user, monkeypatch):
    monkeypatch.setenv("SVE_AI_GLOBAL_DAILY_BUDGET_CENTS", "1000")
    ctx, _, brand = create_context(db, make_user)
    routes = [{"provider": "ollama", "model": "first", "input_cents_per_million": 100,
               "output_cents_per_million": 100, "context_limit": 40000},
              {"provider": "ollama", "model": "fallback", "input_cents_per_million": 100,
               "output_cents_per_million": 100, "context_limit": 40000}]
    policy = ModelPolicy(tenant_id=ctx.tenant.id, task="draft", enabled=True, routes=routes, monthly_budget_cents=100,
                         max_output_tokens=500, allow_hosted=False, allow_sensitive=False)
    prompt = PromptVersion(tenant_id=ctx.tenant.id, task="draft", version=1, instructions="Use only approved facts",
                           active=True, owner_id=ctx.user.id,
                           evaluation={"contract": s.model_contract(policy), "pass_rate": 1, "total": 5})
    db.add_all([policy, prompt])
    db.commit()
    calls = []

    def caller(route, *_):
        calls.append(route["model"])
        if route["model"] == "first":
            raise AppError(502, "Provider unavailable")
        return {"text": output(), "input_tokens": 20, "output_tokens": 30, "elapsed_ms": 5}

    run = s.run_model(db, ctx, "draft", brand.id, "Draft a description", caller=caller)
    assert calls == ["first", "fallback"] and run.state == "needs_review"
    assert run.charged_cents > 0 and run.reserved_cents == 0 and len(run.attempts) == 2
    monkeypatch.setenv("SVE_AI_GLOBAL_DAILY_BUDGET_CENTS", "0")
    with pytest.raises(AppError, match="global daily"):
        s.run_model(db, ctx, "draft", brand.id, "Draft again", caller=caller)
    assert calls == ["first", "fallback"]
    monkeypatch.setenv("SVE_AI_GLOBAL_DAILY_BUDGET_CENTS", "1000")
    policy.monthly_budget_cents = 1
    db.commit()
    with pytest.raises(AppError, match="budget"):
        s.run_model(db, ctx, "draft", brand.id, "Draft again", caller=caller)
    policy.routes = [{**routes[0], "model": "unreviewed-replacement"}]
    db.commit()
    with pytest.raises(AppError, match="Re-evaluate"):
        s.run_model(db, ctx, "draft", brand.id, "Draft again", caller=caller)
    assert calls == ["first", "fallback"]


def test_no_hosted_or_sensitive_model_calls_without_opt_in(db, make_user):
    ctx, _, brand = create_context(db, make_user)
    policy = ModelPolicy(tenant_id=ctx.tenant.id, task="draft", enabled=True,
                         routes=[{"provider": "openai", "model": "configured"}], monthly_budget_cents=100)
    prompt = PromptVersion(tenant_id=ctx.tenant.id, task="draft", version=1, instructions="Use facts", active=True, owner_id=ctx.user.id)
    db.add_all([policy, prompt])
    db.commit()
    with pytest.raises(AppError, match="opt-in"):
        s.run_model(db, ctx, "draft", brand.id, "Draft a description")
    with pytest.raises(AppError, match="Sensitive"):
        s.run_model(db, ctx, "draft", brand.id, "Draft a diagnosis", sensitive=True)


def test_local_rank_failure_and_observation_are_counted_separately(db, make_user):
    from sve import intelligence_api as api

    ctx, site, _ = create_context(db, make_user)
    entity = s.save_entity(db, ctx, site.id, {"name": "Acme", "canonical": {"name": "Acme", "address": "Main Street"},
        "sources": [source()], "observations": []})
    data = {"query": "tile showroom", "latitude": 19.1, "longitude": 72.9, "device": "mobile", "country": "IN",
            "language": "en", "search_depth": 20, "source": source(), "authorized": True}
    api.local_rank(entity.id, api.LocalRankIn(**data, status="failed"), ctx, db)
    api.local_rank(entity.id, api.LocalRankIn(**data, status="observed", rank=3), ctx, db)
    with pytest.raises(AppError, match="within the stated search depth"):
        api.local_rank(entity.id, api.LocalRankIn(**data, status="observed", rank=30), ctx, db)
    report = api.local_ranks(entity.id, ctx, db)
    assert report["successful_samples"] == report["failed_samples"] == report["present_samples"] == 1
    assert report["samples"][0]["rank"] is None and report["samples"][1]["latitude"] == 19.1


def test_authority_tracking_records_source_and_history(db, make_user):
    from sve import intelligence_api as api

    ctx, site, _ = create_context(db, make_user)
    obj = s.save_authority(db, ctx, site.id, {"source_url": "https://publisher.example/story", "target_url": site.start_url,
        "kind": "backlink", "status": "new", "evidence": source(url="https://publisher.example/story")})
    result = api.authority_status(obj.id, api.AuthorityUpdate(status="lost", reason="Publisher removed the observed link",
                                  evidence=source(url="https://publisher.example/story")), ctx, db)
    assert result["status"] == "lost" and [h["status"] for h in result["history"]] == ["new", "lost"]
