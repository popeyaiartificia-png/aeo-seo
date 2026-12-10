"""llms.txt format checks and drafts, AI-crawler log comparison, Wikidata entity evidence."""

import json
from types import SimpleNamespace

import pytest

from sve import aeo, robots
from sve.errors import AppError


def test_llms_txt_validation_and_generation():
    good = "# Acme\n\n> Tiles and installation.\n\n## Docs\n- [Guide](https://acme.example/guide): How to choose\n"
    v = aeo.validate_llms_txt(good)
    assert v["valid"] and v["has_summary"] and v["links"] == 1 and v["sections"] == [{"name": "Docs", "links": 1}]
    bad = aeo.validate_llms_txt("Intro\n# A\n# B\n- [x](notaurl)\n")
    assert not bad["valid"] and len(bad["problems"]) == 4
    draft = aeo.generate_llms_txt("Acme", "Tiles", [
        {"url": "https://acme.example/", "title": "Home", "depth": 0},
        {"url": "https://acme.example/blog/post-1/", "title": "Post", "description": "First post", "depth": 2}])
    assert aeo.validate_llms_txt(draft)["valid"]
    assert "## Main pages\n- [Home](https://acme.example/)" in draft and "## Blog\n- [Post](https://acme.example/blog/post-1/): First post" in draft


def test_crawler_log_comparison_with_robots():
    rb = robots.parse("User-agent: GPTBot\nDisallow: /private/\n\nUser-agent: CCBot\nDisallow: /\n")
    log = "\n".join([
        '1.2.3.4 - - [01/Dec/2026:10:00:00 +0000] "GET /blog/ HTTP/1.1" 200 512 "-" "Mozilla/5.0 (compatible; GPTBot/1.2)"',
        '1.2.3.4 - - [01/Dec/2026:10:00:01 +0000] "GET /private/x HTTP/1.1" 200 512 "-" "GPTBot/1.2"',
        '5.6.7.8 - - [01/Dec/2026:10:00:02 +0000] "GET / HTTP/1.1" 404 0 "-" "ClaudeBot/1.0"',
        "garbage line",
    ])
    out = aeo.analyse_crawler_logs(log, rb)
    bots = {b["token"]: b for b in out["bots"]}
    assert out["lines_parsed"] == 3 and out["lines_unparsed"] == 1
    assert bots["gptbot"]["requests"] == 2 and bots["gptbot"]["requests_to_disallowed_paths"] == 1
    assert "verify IPs" in bots["gptbot"]["assessment"] and bots["claudebot"]["status_codes"] == {"404": 1}
    assert bots["ccbot"]["assessment"] == "blocked and not observed"
    assert bots["perplexitybot"]["assessment"] == "allowed but not observed in this log sample"
    assert "1.2.3.4" not in json.dumps(out)


def test_wikidata_observation_and_same_as_gaps():
    entity = {"entities": {"Q1": {"labels": {"en": {"value": "Acme"}}, "descriptions": {"en": {"value": "tile maker"}}, "claims": {
        "P856": [{"mainsnak": {"datavalue": {"value": "https://acme.example/"}}}],
        "P4264": [{"mainsnak": {"datavalue": {"value": "acme"}}}]}}}}
    fetcher = SimpleNamespace(follow=lambda url, **_: SimpleNamespace(status=200, error=None, body=json.dumps(entity).encode()))
    obs = aeo.wikidata_observation("Q1", fetcher)
    assert obs["fields"] == {"name": "Acme", "url": "https://acme.example/"}
    assert "https://www.linkedin.com/company/acme" in obs["same_as"]
    gaps = aeo.same_as_gaps({"same_as": ["https://x.com/acme"]}, obs)
    assert "https://www.linkedin.com/company/acme" in gaps["listed_on_wikidata_not_declared"]
    assert gaps["declared_not_on_wikidata"] == ["https://x.com/acme"]
    with pytest.raises(AppError):
        aeo.wikidata_observation("Q1; drop", fetcher)
