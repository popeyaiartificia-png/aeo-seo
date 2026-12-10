"""Bounded answer-readiness observations; all semantic acceptance belongs to a reviewer."""
from __future__ import annotations

import re

RUBRIC = {
    "direct_answer": "Does the opening answer the primary question accurately and directly?",
    "headings": "Do headings reflect the questions and form a clear hierarchy?",
    "definitions": "Are unfamiliar terms defined where useful, with limitations and examples?",
    "evidence": "Do factual assertions have appropriate, inspectable supporting sources?",
    "author_expertise": "Is accountable authorship and relevant experience evidenced without invented credentials?",
    "update_dates": "Are published/update dates genuine, supported and appropriate to current facts?",
    "useful_context": "Are relevant steps, examples, comparisons and caveats sufficient for the audience?",
}
REVIEW_LABELS = {
    "direct_answer": "The opening directly answers the stated question",
    "definitions": "Necessary definitions are clear; omissions are appropriate to this audience",
    "author_expertise": "Authorship and relevant expertise are supported, or their absence is explicitly disclosed",
    "update_dates": "Dates and freshness claims are checked against sources; unsupported dates are removed",
    "useful_context": "Examples, steps, comparisons and caveats give useful context",
}
LIMITATIONS = (
    "These are captured candidates, not factual or semantic approval. Metadata can differ from visible content; "
    "a named author does not prove expertise and a date does not prove freshness. Missing signals can be appropriate. "
    "A reviewer must judge every rubric item. No readiness score or citation/ranking guarantee is produced."
)


def _text(node):
    return " ".join(node.text_content().split())[:600]


def _report(signals, method):
    return {"version": "2026.11.2", "state": "needs_review", "method": method, "limitations": LIMITATIONS,
            "criteria": {key: {"question": question, "state": "observed_candidates" if signals.get(key) else "not_observed",
                              "evidence": signals.get(key, [])[:12], "review_required": True}
                         for key, question in RUBRIC.items()}}


def observe_page(doc, data):
    signals = {key: [] for key in RUBRIC}
    paragraphs = doc.xpath("//main//p | //article//p") or doc.xpath("//body//p")
    for node in paragraphs[:3]:
        if value := _text(node):
            signals["direct_answer"].append({"value": value, "source": "opening paragraph", "kind": "visible_text_candidate"})
    signals["headings"] = [{"value": value, "source": f"h{level}", "kind": "visible_text"}
                           for level, value in data.get("headings", [])[:12]]
    for node in doc.xpath("//dt")[:12]:
        following = node.getnext()
        if following is not None and following.tag == "dd":
            signals["definitions"].append({"value": f"{_text(node)}: {_text(following)}"[:600],
                                           "source": "dt/dd", "kind": "visible_text"})
    for link in data.get("links", [])[:200]:
        if link.get("text"):
            signals["evidence"].append({"value": link["text"][:250], "url": link["url"],
                                        "source": "link", "kind": "source_candidate_not_verified"})
    for node in doc.xpath("//meta[@name='author'] | //meta[@property='article:author']")[:8]:
        signals["author_expertise"].append({"value": node.get("content", "")[:500], "source": "author metadata",
                                            "kind": "declared_not_verified"})
    for node in doc.xpath("//a[contains(concat(' ',normalize-space(@rel),' '),' author ')]")[:8]:
        signals["author_expertise"].append({"value": _text(node), "source": "rel=author", "kind": "visible_declared_author"})
    date_nodes = doc.xpath("//time[@datetime] | //meta[@property='article:modified_time'] | //meta[@property='article:published_time']")
    for node in date_nodes[:12]:
        signals["update_dates"].append({"value": (node.get("datetime") or node.get("content") or "")[:120],
                                        "visible_text": _text(node) if node.tag == "time" else None,
                                        "source": node.get("property") or "time datetime", "kind": "declared_date_not_verified"})
    for node in doc.xpath("//main//li | //article//li | //main//table | //article//table | //blockquote")[:12]:
        signals["useful_context"].append({"value": _text(node), "source": node.tag, "kind": "visible_context_candidate"})
    return _report(signals, "Bounded HTML elements and captured metadata; no semantic or expertise inference")


def observe_draft(body, claims):
    signals = {key: [] for key in RUBRIC}
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip() and not p.lstrip().startswith("#")]
    signals["direct_answer"] = [{"value": p[:600], "source": "opening draft paragraph", "kind": "unapproved_draft"}
                                for p in paragraphs[:2]]
    signals["headings"] = [{"value": value[:300], "source": hashes, "kind": "draft_heading"}
                           for hashes, value in re.findall(r"^(#{1,6})\s+(.+)$", body, re.M)[:12]]
    patterns = {
        "definitions": r"(?im)^.{0,100}\b(?:means|is defined as|refers to)\b[^\n]{0,350}",
        "author_expertise": r"(?im)^\s*(?:author|by|reviewed by|expert reviewer)\s*:?\s+[^\n]{1,300}",
        "update_dates": r"(?im)^\s*(?:last updated|updated|published|reviewed on)\s*:?\s+[^\n]{1,150}",
        "useful_context": r"(?im)^\s*(?:[-*]|\d+[.)]|example:|caveat:|limitation:)\s+[^\n]{1,500}",
    }
    for key, pattern in patterns.items():
        signals[key] = [{"value": match.strip(), "source": "draft text pattern", "kind": "candidate_not_verified"}
                        for match in re.findall(pattern, body)[:12]]
    signals["evidence"] = [{"value": claim.get("text", "")[:500], "source": claim.get("fact_key"),
                            "kind": "claim_annotation_checked_separately"} for claim in claims[:12]]
    return _report(signals, "Bounded draft text/claim observations; explicit editorial rubric requires human decisions")
