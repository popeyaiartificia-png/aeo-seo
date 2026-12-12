"""Rule-based estimate of how AI-written a site's copy looks. No model: phrase, punctuation and rhythm signals only.

A likelihood, not proof: edited AI copy can pass and formulaic human copy can trip it.
"""
from __future__ import annotations

import re
import statistics

VERSION = 1
MIN_WORDS = 150  # shorter pages don't give a stable reading
# ponytail: fixed phrase list tuned on 2024-26 chatbot output; refresh as model style drifts
_TELLS = re.compile(r"\b(?:" + "|".join([
    r"delv(?:e|es|ing)", r"tapestry", r"testament to", r"in today'?s (?:fast-paced|digital|ever-evolving|competitive|modern)",
    r"ever-(?:evolving|changing)", r"navigat(?:e|ing) the (?:complexities|world|landscape)", r"unlock(?:ing)? the (?:power|potential|secrets?)",
    r"unleash", r"elevate your", r"embark(?:ing)? on", r"seamless(?:ly)?", r"cutting-edge", r"game[- ]changer", r"look no further",
    r"whether you'?re", r"it'?s (?:important|worth|crucial) to (?:note|remember)", r"it is (?:important|worth) (?:to note|noting)",
    r"in conclusion", r"furthermore", r"moreover", r"plays? an? (?:crucial|vital|pivotal|key) role", r"pivotal", r"harness(?:ing)? the power",
    r"in the realm of", r"a myriad of", r"bustling", r"meticulous(?:ly)?", r"boasts", r"foster(?:s|ing)?", r"holistic",
    r"revolutioni[sz]e", r"transformative", r"nestled", r"dive (?:deep|into)", r"deep dive", r"rest assured", r"unparalleled",
    r"top-notch", r"second to none", r"beacon of", r"symphony of", r"intricate", r"commendable", r"a testament", r"stands as",
    r"empower(?:s|ing)? (?:you|businesses|individuals)", r"streamlin(?:e|es|ing) (?:your|the)", r"comprehensive guide",
    r"elevat(?:e|es|ing) (?:the|your)", r"in the ever", r"not only [^.]{1,60} but also", r"when it comes to",
]) + r")\b", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+")


def clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def page_signals(text: str) -> dict | None:
    """Raw counts for one page's main text; scored later so thresholds can change without a re-crawl."""
    words = len(text.split())
    if words < MIN_WORDS:
        return None
    lengths = [n for s in _SENT.split(text) if 4 <= (n := len(s.split())) <= 80]
    cv = statistics.pstdev(lengths) / statistics.mean(lengths) if len(lengths) >= 5 else None
    return {"words": words, "tells": len(_TELLS.findall(text)), "dashes": text.count("—"),
            "sentence_cv": round(cv, 3) if cv is not None else None,
            "examples": sorted({m.lower() for m in _TELLS.findall(text)})[:6]}


def page_score(s: dict) -> int:
    per_k = 1000 / s["words"]
    phrase = clamp((s["tells"] * per_k - 1.5) / 8)    # human copy ~0-2 per 1k words, chatbot copy 8+
    dash = clamp((s["dashes"] * per_k - 1) / 7)       # em dashes are a strong chatbot habit
    cv = s["sentence_cv"]
    uniform = clamp((0.7 - cv) / 0.35) if cv is not None else phrase  # chatbot sentences are evenly sized
    return round(100 * (0.55 * phrase + 0.15 * dash + 0.30 * uniform))


RISK = [(30, "low"), (60, "medium"), (101, "high")]
PROBLEMS = [
    "Google may treat mass-produced, unoriginal pages as scaled content and rank them lower or drop them from the index.",
    "ChatGPT, Gemini and Perplexity rarely cite generic text. They prefer pages with original facts, numbers and first-hand experience.",
    "Copy that reads like every competitor's gives buyers no reason to choose you, which lowers trust and enquiries.",
    "Unchecked AI text can contain wrong prices, claims or facts, a legal and reputation risk.",
    "Pages with no visible author or real experience score poorly on Google's E-E-A-T quality signals.",
]
SOLUTIONS = [
    "Rewrite the highest-scoring pages first in your own brand voice, adding first-hand experience, real photos, prices and customer cases.",
    "Add named authors with short bios and credentials, plus published and updated dates.",
    "Add original facts only you have: numbers, locations, process details, results and quotes.",
    "Fact-check every claim and cite sources for statistics.",
    "Merge or remove thin, near-duplicate pages; noindex the rest until they are rewritten.",
    "Strip stock phrases (\"in today's fast-paced world\", \"unlock the power\", \"seamless\") and vary sentence length.",
]


def site(pages) -> dict:
    """Word-weighted site score over crawled HTML pages that carry signals."""
    scored = [(p.url, p.data["ai_signals"]) for p in pages if p.status == 200 and (p.data or {}).get("ai_signals")]
    if not scored:
        return {"score": None, "risk": None, "pages_analyzed": 0, "version": VERSION,
                "method": f"No crawled page had {MIN_WORDS}+ words of main text to analyse."}
    rows = sorted(({"url": u, "score": page_score(s), "words": s["words"], "phrases": s["examples"]} for u, s in scored),
                  key=lambda r: -r["score"])
    total = sum(r["words"] for r in rows)
    score = round(sum(r["score"] * r["words"] for r in rows) / total)
    risk = next(label for limit, label in RISK if score < limit)
    return {"score": score, "risk": risk, "pages_analyzed": len(rows), "top_pages": rows[:5],
            "problems": PROBLEMS if risk != "low" else PROBLEMS[:2], "solutions": SOLUTIONS, "version": VERSION,
            "method": ("Estimated from the main text of each page: stock chatbot phrases per 1,000 words (55%), how evenly "
                       "sentence lengths are spread (30%) and em-dash use (15%), weighted by page length. A likelihood, not proof.")}
