"""Onboarding autofill: read the client's site + connected tools, ask the project's LLM once, return every setup field.

POST /api/onboard/autofill  {website, client:{fields the client already typed}, model?}
-> {fields, meta:{field:{source, confidence}}, detected, used:[...], skipped:[...], provider, model}
"""
from __future__ import annotations

import json
import re
from urllib.parse import urljoin, urlsplit

from fastapi import APIRouter, Body, HTTPException, Request
from lxml import html as lxml_html

import aeo_routes
import growth_routes

router = APIRouter()
srv = None  # set by server.py (keys_for, gsc_query, windows, semrush, ahrefs, country)

GOALS = ["Leads & bookings", "Awareness & traffic", "Authority & thought leadership", "E-commerce sales"]
CMS = ["WordPress", "Shopify", "Wix", "Webflow", "Weebly"]
ENGINES = ["Claude", "ChatGPT", "Gemini", "Perplexity", "Google AI Overviews", "Copilot"]
FREQ = ["Manual tracking", "Weekly automatic tracking", "Daily automatic tracking"]
SOCIAL = {"facebook.com": "Facebook", "instagram.com": "Instagram", "linkedin.com": "LinkedIn", "x.com": "X / Twitter",
          "twitter.com": "X / Twitter", "youtube.com": "YouTube", "wa.me": "WhatsApp", "whatsapp.com": "WhatsApp"}
GB_HAS = ["Yes, verified", "Yes, not verified", "No — create one", "Not sure — find it"]
SEMRUSH_DB = {"india": "in", "united states": "us", "usa": "us", "united kingdom": "uk", "uk": "uk", "australia": "au",
              "canada": "ca", "uae": "ae", "united arab emirates": "ae", "singapore": "sg", "germany": "de"}
KEY_PAGE = re.compile(r"about|service|product|solution|collection|categor|contact|location|clinic|course|pricing|catalog", re.I)
BLOCK_DOMAINS = ("amazon.", "flipkart.", "indiamart.", "justdial.", "wikipedia.", "facebook.", "youtube.", "linkedin.",
                 "instagram.", "quora.", "reddit.", "tradeindia.", "google.")

# ---------------------------------------------------------------- the prompt
SYSTEM = """You are the onboarding analyst at an SEO and AI-search agency. A client has just bought a plan. Fill in their project setup from the evidence below, so the account team only has to review it, not type it.

RULES
1. Facts come from evidence only. Name, services, products, locations, USP, years in business, certifications, prices and contact details must appear in WEBSITE, DETECTED or TOOLS. Never invent awards, numbers, addresses or claims.
2. Judgement fields may be inferred: audience, ICP, goal, targets, brand voice, rules, keywords, questions and AI prompts. Base them on what the business sells, to whom, and the real queries in TOOLS. Set confidence to "medium" or "low" and say what you inferred from.
3. If you cannot fill a field responsibly, return "" (or [] / null) with confidence "none". An empty field is better than an invented one.
4. CLIENT_INPUT is ground truth. Stay consistent with it and never contradict it.
5. Competitors: real businesses that sell the same thing in the same market. Use domains from TOOLS first; add others only if you are highly confident they exist. Exclude the client's own domain, marketplaces, directories and social networks. Return bare domains (example.com). Up to 8.
6. Keywords: what real buyers type in the target country, lowercase, with no competitor brand names. Prefer queries with impressions or volume in TOOLS. Give 4–8 parent keywords with 3–8 child keywords each, covering commercial ("price", "supplier", "near me") and question intent.
7. ICP: 2–4 clearly different buyer segments. Write pains, goals, objections and buying triggers in the buyer's own words: concrete situations, not marketing language.
8. ymyl is true only for health, medical, dental, finance, loans, insurance, legal or safety-critical advice.
9. Writing style: plain and specific. No hype ("leading", "world-class", "innovative", "one-stop") unless quoting the site.
10. AI prompts (geoPrompts) and customer questions (aeoQs) are full questions a buyer would type into ChatGPT or Google, naming the product and city or country where it matters. 5–10 each.
11. Respond with ONE JSON object only, exactly in the OUTPUT SCHEMA. No markdown, no commentary."""

SCHEMA = """{
 "fields": {
  "name": "brand name", "industry": "short industry label", "desc": "2 sentences: what they sell, to whom, where",
  "country": "", "locations": "cities / regions served, comma separated", "language": "main content language",
  "services": "main products / services, comma separated (max 12)", "usp": "why customers choose them, '; ' separated, only claims the site makes",
  "audience": "one line: who buys",
  "icp": [{"name": "", "pains": "", "goals": "", "objections": "", "triggers": ""}],
  "goal": "one of: Leads & bookings | Awareness & traffic | Authority & thought leadership | E-commerce sales",
  "targets": "2-3 measurable 6-month KPIs in one line", "volume": 90, "ymyl": false,
  "competitors": ["domain.com"], "seeds": ["parent keyword"], "children": {"parent keyword": ["child keyword"]},
  "voice": "2 sentences", "dos": ["5 short rules"], "donts": ["5 short rules"],
  "geoPrompts": ["question a buyer asks an AI assistant"], "geoEngines": ["ChatGPT", "Gemini", "Perplexity", "Google AI Overviews"],
  "seoLocs": "", "seoPriority": "3-5 most important pages/products, comma separated", "seoPages": "10",
  "aeoQs": ["customer question"], "aeoFaq": true,
  "ctBlogs": "8", "ctLang": "",
  "soPlat": ["platforms where the brand should post"], "soPerWeek": "3",
  "gbHas": "one of: Yes, verified | Yes, not verified | No — create one | Not sure — find it", "gbLocs": "1", "gbPosts": "2", "gbReviews": true,
  "adPlat": ["Google Ads"], "lkPerMonth": "10", "lkType": "one of: Free only | Free + paid | Paid only"
 },
 "meta": {"<field name>": {"source": "where this came from, e.g. 'About page', 'GSC top queries', 'inferred from services'", "confidence": "high|medium|low|none"}}
}"""


def build_prompt(client: dict, detected: dict, pages: list[dict], tools: dict) -> list[dict]:
    user = (
        f"CLIENT_INPUT (typed by the client, treat as true):\n{json.dumps(client, ensure_ascii=False)}\n\n"
        f"DETECTED (read from the HTML by code, reliable):\n{json.dumps(detected, ensure_ascii=False)}\n\n"
        f"WEBSITE (pages we read):\n{json.dumps(pages, ensure_ascii=False)}\n\n"
        f"TOOLS (connected data sources; empty means not connected):\n{json.dumps(tools, ensure_ascii=False)}\n\n"
        f"OUTPUT SCHEMA:\n{SCHEMA}"
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


# ---------------------------------------------------------------- evidence
def _txt(el) -> str:
    return " ".join(el.text_content().split()) if el is not None else ""


def read_page(url: str, limit: int) -> tuple[dict, list[str], str]:
    """-> (page summary for the prompt, internal links, raw html)"""
    r = aeo_routes.page(url)
    raw = r.body.decode(r.charset or "utf-8", errors="replace")
    doc = lxml_html.fromstring(r.body)
    meta = lambda sel: (doc.xpath(sel) or [""])[0].strip()  # noqa: E731
    schema = [s.text_content()[:1500] for s in doc.xpath('//script[@type="application/ld+json"]')][:3]
    links = [urljoin(r.url, a.get("href")) for a in doc.xpath("//a[@href]")]
    for bad in doc.xpath("//script|//style|//noscript|//svg"):
        bad.drop_tree()
    heads = [h for h in (_txt(e) for e in doc.xpath("//h1|//h2|//h3")) if 2 < len(h) < 120][:25]
    return ({
        "url": r.url,
        "title": meta("//title/text()"),
        "meta": meta('//meta[@name="description"]/@content') or meta('//meta[@property="og:description"]/@content'),
        "headings": heads,
        "schema": schema,
        "text": _txt(doc.find("body") if doc.find("body") is not None else doc)[:limit],
    }, links, raw)


def detect(raw: str, links: list[str], home: dict) -> dict:
    low = raw.lower()
    cms = next((c for c, sig in [("WordPress", "wp-content"), ("Shopify", "cdn.shopify"), ("Wix", "wixstatic"),
                                 ("Webflow", "webflow"), ("Weebly", "weebly")] if sig in low), "")
    social: dict[str, str] = {}
    for u in links:
        host = (urlsplit(u).hostname or "").removeprefix("www.")
        if host in SOCIAL and SOCIAL[host] not in social and urlsplit(u).path.strip("/"):
            social[SOCIAL[host]] = u
    text = home.get("text", "")
    phone = re.search(r"\+?\d[\d\s-]{8,14}\d", text)
    emails = sorted(set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]{2,}", raw)))[:3]
    lang = (re.search(r'<html[^>]*\blang="([^"]+)"', raw, re.I) or [None, ""])[1]
    return {"cms": cms, "social": social, "phone": phone.group(0).strip() if phone else "", "emails": emails,
            "html_lang": lang, "google_maps_link": any("maps.google" in u or "goo.gl/maps" in u or "g.page" in u for u in links)}


def gather_tools(k: dict, domain: str, country: str) -> tuple[dict, list[str], list[str]]:
    tools: dict = {}
    used: list[str] = []
    skipped: list[str] = []
    if k.get("GSC_SITE"):
        try:
            (s, e), _ = srv.windows(28)
            q = srv.gsc_query(k, s, e, ["query"], row_limit=60)
            p = srv.gsc_query(k, s, e, ["page"], row_limit=20)
            tools["search_console_28d"] = {
                "top_queries": [{"q": r["keys"][0], "clicks": r["clicks"], "impr": r["impressions"], "pos": round(r["position"], 1)} for r in q],
                "top_pages": [{"url": r["keys"][0], "clicks": r["clicks"], "impr": r["impressions"]} for r in p],
            }
            used.append("Search Console")
        except HTTPException as ex:
            skipped.append(f"Search Console: {ex.detail}")
    else:
        skipped.append("Search Console: not connected")
    db = SEMRUSH_DB.get(country.lower().strip(), srv.country(k))
    if k.get("SEMRUSH_KEY"):
        try:
            kw = srv.semrush(k, "https://api.semrush.com/", {"type": "domain_organic", "domain": domain, "database": db,
                                                              "display_limit": 60, "display_sort": "tr_desc", "export_columns": "Ph,Po,Nq,Ur"})
            comp = srv.semrush(k, "https://api.semrush.com/", {"type": "domain_organic_organic", "domain": domain, "database": db,
                                                                "display_limit": 15, "export_columns": "Dn,Cr,Np"})
            tools["semrush"] = {"database": db,
                                "ranking_keywords": [{"kw": r.get("Keyword"), "pos": r.get("Position"), "vol": r.get("Search Volume")} for r in kw],
                                "organic_competitors": [{"domain": r.get("Domain"), "relevance": r.get("Competitor Relevance"), "common_kw": r.get("Common Keywords")} for r in comp]}
            used.append("Semrush")
        except HTTPException as ex:
            skipped.append(f"Semrush: {ex.detail}")
    else:
        skipped.append("Semrush: not connected")
    if k.get("AHREFS_KEY"):
        try:
            j = srv.ahrefs(k, "organic-keywords", {"target": domain, "mode": "subdomains", "country": db, "date": __import__("datetime").date.today().isoformat(),
                                                    "select": "keyword,best_position,volume", "order_by": "volume:desc", "limit": 60})
            tools["ahrefs"] = {"ranking_keywords": [{"kw": r["keyword"], "pos": r.get("best_position"), "vol": r.get("volume")} for r in j.get("keywords", [])]}
            used.append("Ahrefs")
        except HTTPException as ex:
            skipped.append(f"Ahrefs: {ex.detail}")
    else:
        skipped.append("Ahrefs: not connected")
    return tools, used, skipped


# ---------------------------------------------------------------- LLM choice + output cleanup
def pick_llm(k: dict, model: str | None) -> tuple[str, str | None]:
    m = (model or "").strip()
    if m.startswith("claude-") and m != "claude-live":
        return "claude", m
    if m in ("openai", "gemini"):
        return m, None
    for prov, key in (("claude", "ANTHROPIC_KEY"), ("claude", "CLAUDE_KEY"), ("openai", "OPENAI_KEY"), ("gemini", "GEMINI_KEY")):
        if k.get(key):
            return prov, None
    raise HTTPException(400, "No AI key on the backend. Add ANTHROPIC_KEY, OPENAI_KEY or GEMINI_KEY in Setup → API keys, then try again.")


def parse_json(text: str) -> dict:
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    for strict in (True, False):  # strict=False: models writing long Markdown often leave raw line breaks/tabs inside strings
        try:  # first complete JSON object; models sometimes add text or a second object after it
            return json.JSONDecoder(strict=strict).raw_decode(t[t.index("{"):])[0]
        except ValueError:
            pass
    raise HTTPException(502, "The AI's answer was not valid JSON. Click Fill again, or pick another model.")


def _s(v, n=600) -> str:
    return " ".join(str(v).split())[:n] if v not in (None, [], {}) else ""


def _lst(v, n=12) -> list[str]:
    if isinstance(v, str):
        v = re.split(r"[\n,]+", v)
    return [x for x in (_s(i, 200) for i in (v or [])) if x][:n]


def _pick(v, allowed: list[str]) -> str:
    return next((a for a in allowed if a.lower() == str(v or "").strip().lower()), "")


def _num(v, lo=0, hi=1000) -> str:
    m = re.search(r"\d+", str(v or ""))
    return str(min(hi, max(lo, int(m.group(0))))) if m else ""


def _domain(u: str) -> str:
    u = str(u or "").strip().lower()
    host = (urlsplit(u if "//" in u else "https://" + u).hostname or "").removeprefix("www.")
    return host if "." in host else ""


def clean(raw: dict, own_domain: str, detected: dict) -> tuple[dict, dict]:
    """Coerce the model's answer to the exact field types the onboarding form uses."""
    f = raw.get("fields") or {}
    meta = {k: {"source": _s(v.get("source"), 160), "confidence": _pick(v.get("confidence"), ["high", "medium", "low", "none"]) or "low"}
            for k, v in (raw.get("meta") or {}).items() if isinstance(v, dict)}
    out = {k: _s(f.get(k)) for k in ("name", "industry", "desc", "country", "locations", "language", "services", "usp",
                                     "audience", "targets", "voice", "seoLocs", "seoPriority", "ctLang", "gbUrl")}
    out["icp"] = [{k: _s(c.get(k), 300) for k in ("name", "pains", "goals", "objections", "triggers")}
                  for c in (f.get("icp") or []) if isinstance(c, dict) and c.get("name")][:4]
    out["goal"] = _pick(f.get("goal"), GOALS)
    out["volume"] = _num(f.get("volume"), 10, 400)
    out["ymyl"] = bool(f.get("ymyl"))
    comps = []
    for c in f.get("competitors") or []:
        d = _domain(c)
        if d and d != own_domain and not d.endswith("." + own_domain) and not any(b in d for b in BLOCK_DOMAINS) and d not in comps:
            comps.append(d)
    out["competitors"] = "\n".join(comps[:8])
    seeds = [s.lower() for s in _lst(f.get("seeds"), 8)]
    out["seeds"] = ", ".join(seeds)
    ch = f.get("children") or {}
    out["children"] = "\n".join(f"{p}: {'; '.join(x.lower() for x in _lst(ch.get(p) or ch.get(p.title()), 8))}" for p in seeds if _lst(ch.get(p) or ch.get(p.title())))
    out["dos"] = "\n".join(_lst(f.get("dos"), 8))
    out["donts"] = "\n".join(_lst(f.get("donts"), 8))
    out["geoPrompts"] = "\n".join(_lst(f.get("geoPrompts"), 10))
    out["aeoQs"] = "\n".join(_lst(f.get("aeoQs"), 10))
    out["geoEngines"] = [e for e in ENGINES if e in _lst(f.get("geoEngines"))] or ["ChatGPT", "Gemini", "Perplexity"]
    out["soPlat"] = [p for p in ["Facebook", "Instagram", "LinkedIn", "X / Twitter", "YouTube", "WhatsApp"] if p in _lst(f.get("soPlat"))]
    out["adPlat"] = [p for p in ["Google Ads", "Meta Ads", "LinkedIn Ads"] if p in _lst(f.get("adPlat"))]
    for k, lo, hi in (("seoPages", 1, 200), ("ctBlogs", 0, 100), ("soPerWeek", 0, 21), ("gbLocs", 1, 500), ("gbPosts", 0, 14), ("lkPerMonth", 0, 200)):
        out[k] = _num(f.get(k), lo, hi)
    out["gbHas"] = _pick(f.get("gbHas"), GB_HAS)
    if out["gbHas"].startswith("Yes") and not detected.get("google_maps_link"):  # no evidence of a profile: don't claim one
        out["gbHas"] = "Not sure — find it"
        meta["gbHas"] = {"source": "No Google Maps link on the site", "confidence": "low"}
    out["lkType"] = _pick(f.get("lkType"), ["Free only", "Free + paid", "Paid only"])
    for k in ("aeoFaq", "gbReviews"):
        out[k] = bool(f.get(k))
    # facts read by code beat the model
    if detected.get("cms"):
        out["cms"] = detected["cms"]
        meta["cms"] = {"source": "Detected in the site's HTML", "confidence": "high"}
    if detected.get("social"):
        out["soHandles"] = "\n".join(detected["social"].values())
        meta["soHandles"] = {"source": "Social links on the website", "confidence": "high"}
        out["soPlat"] = out["soPlat"] or list(detected["social"])
    return {k: v for k, v in out.items() if v not in ("", [], None)}, meta


def read_site(site: str) -> tuple[list[dict], dict, str]:
    """Homepage + up to 4 key pages (about, services, contact...) -> (pages, detected facts, own domain)."""
    home, links, raw = read_page(site, 6000)
    if not (home["text"] or home["title"] or home["meta"]):  # parked / blank / JS-only page: the AI would return nothing
        raise HTTPException(422, f"{home['url']} returned an empty page, so there is nothing to read. Check the website URL.")
    own = _domain(home["url"])
    pages = [home]
    extra = []
    for u in links:
        if _domain(u) == own and KEY_PAGE.search(urlsplit(u).path) and u.split("#")[0] not in extra and u.split("#")[0] != home["url"]:
            extra.append(u.split("#")[0])
    for u in extra[:4]:
        try:
            pages.append(read_page(u, 2500)[0])
        except HTTPException:
            pass
    return pages, detect(raw, links, home), own


def web_competitors(k: dict, provider: str, model: str | None, own: str, about: str, market: str, task: str) -> str:
    """Competitors found by a live web search, one domain per line ("" if none), for when the site gave the AI none."""
    ask = (f"Search the web for the direct competitors of {own}: {about} "
           f"Market: {market}. "
           "List companies a buyer would hire instead of them (not software or platforms they use). "
           'Return ONLY JSON {"competitors":["domain.com"]}, up to 8 real domains you found.')
    web = growth_routes.llm_complete(k, provider, [{"role": "user", "content": ask}], model, max_tokens=1500, task=task, web_search=True)
    return clean({"fields": {"competitors": parse_json(web["text"]).get("competitors")}}, own, {})[0].get("competitors", "")


# ---------------------------------------------------------------- route
@router.post("/api/onboard/autofill")
def autofill(req: Request, body: dict = Body(...)):
    site = str(body.get("website") or "").strip()
    if not site:
        raise HTTPException(422, "Enter the website first")
    if not re.match(r"https?://", site):
        site = "https://" + site
    client = {k: v for k, v in (body.get("client") or {}).items() if v not in ("", None, [], {})}
    k = srv.keys_for(req)
    provider, model = pick_llm(k, body.get("model"))  # fail fast, before crawling

    pages, detected, own = read_site(site)
    home = pages[0]
    tools, used, skipped = gather_tools(k, own, str(client.get("country") or ""))

    out = growth_routes.llm_complete(k, provider, build_prompt(client, detected, pages, tools), model, max_tokens=8000, task="onboard")
    fields, meta = clean(parse_json(out["text"]), own, detected)
    if not fields.get("competitors"):  # no tool data to take them from: look them up on the live web instead
        try:
            found = web_competitors(k, provider, model, own, fields.get("desc") or home["meta"] or home["title"],
                                    f"{fields.get('locations') or ''} {fields.get('country') or client.get('country') or ''}", "onboard")
            if found:
                fields["competitors"] = found
                meta["competitors"] = {"source": "Live web search", "confidence": "low"}
                used.append("Web search (competitors)")
        except HTTPException as ex:
            skipped.append(f"Competitor web search: {ex.detail}")
    return {"fields": fields, "meta": meta, "detected": detected, "pages": [p["url"] for p in pages],
            "used": ["Website (" + str(len(pages)) + " pages)"] + used, "skipped": skipped,
            "provider": out.get("provider"), "model": out.get("model")}


# ================================================================ Before Audit
# Same evidence as autofill (site + Search Console / Semrush / Ahrefs) plus what the browser already holds (crawl
# checks, open issues, AI-visibility runs). One LLM pass writes the blunt "before" audit and drafts the AI profile fields.
BA_SYSTEM = """You are the lead auditor at an SEO and AI-search agency. Write the "before" audit of this client's site: what is wrong today, in plain words, with the evidence for each claim. It is the baseline every later result is measured against.

RULES
1. Every number, page count, speed figure, ranking, backlink count or AI-mention count must come from EVIDENCE. Never invent one. If you lack the data for an area, grade it from what you have, say what is missing in "blind", and keep the verdict modest.
2. Write for the business owner: short sentences, no jargon without a plain explanation, no hype. Say what it costs them.
3. killers: the 3-6 problems that hurt most, worst first. prio is P0 (blocks ranking or revenue now), P1 or P2. effort is S, M or L.
4. areas: exactly these keys: tech, speed, onpage, content, authority, ai, local, conv. Grades A-F, score 0-100.
5. score/grade: overall, consistent with the areas.
6. stakes: 2-3 headline numbers taken from EVIDENCE (value as a short string, note says where it comes from). If there is no hard number, use fewer.
7. profile: draft the onboarding fields below from evidence. Facts (industry, description, USP) only from the site. Judgement fields (audience, ICP, voice, rules, child keywords) may be inferred; say so in source and use confidence medium or low. Leave a field out if you cannot fill it responsibly.
8. rights: 1-3 things that are genuinely good. Empty list if nothing.
9. Respond with ONE JSON object only, exactly in the OUTPUT SCHEMA. No markdown, no commentary."""

BA_SCHEMA = """{
 "score": 0, "grade": "A|B|C|D|E|F", "verdict": "one sentence", "summary": "3-4 sentences",
 "stakes": [{"label": "", "value": "", "note": ""}],
 "areas": [{"key": "tech", "name": "Technical", "grade": "", "score": 0, "verdict": "", "evidence": [""]}],
 "killers": [{"title": "", "area": "", "prio": "P0", "effort": "S", "evidence": "", "cost": "", "fix": ""}],
 "profile": {
  "industry": {"value": "", "source": "", "confidence": "high|medium|low"},
  "desc": {}, "usp": {}, "audience": {}, "voice": {},
  "icp": {"value": [{"name": "", "pains": "", "goals": "", "objections": "", "triggers": ""}]},
  "ymyl": {"value": false},
  "children": {"value": "parent keyword: child; child\\nparent keyword: child; child"},
  "dos": {"value": "rule\\nrule"}, "donts": {"value": "rule\\nrule"}
 },
 "rights": [""], "blind": ["what we could not judge and why"]
}"""

BA_AREAS = {"tech": "Technical", "speed": "Speed", "onpage": "On-page", "content": "Content", "authority": "Authority",
            "ai": "AI visibility", "local": "Local", "conv": "Conversion"}
BA_TEXT = ("industry", "desc", "usp", "audience", "voice", "children", "dos", "donts")
GRADES = ["A", "B", "C", "D", "E", "F"]


def _score(v) -> int:
    return int(_num(v, 0, 100) or 0)


def clean_audit(raw: dict) -> dict:
    """Coerce the model's answer to the shape before_audit.js renders; drop anything malformed."""
    dicts = lambda v: [x for x in (v if isinstance(v, list) else []) if isinstance(x, dict)]  # noqa: E731
    areas = {a.get("key"): a for a in dicts(raw.get("areas"))}
    prof = {}
    for k, f in (raw.get("profile") or {}).items():
        if not isinstance(f, dict) or f.get("value") in (None, "", []):
            continue
        v = f["value"]
        if k in BA_TEXT:
            v = "\n".join(_lst(v, 12)) if isinstance(v, list) else _s(v, 1200)
        elif k == "icp":
            v = [{x: _s(c.get(x), 300) for x in ("name", "pains", "goals", "objections", "triggers")} for c in dicts(v) if c.get("name")][:4]
        elif k == "ymyl":
            v = bool(v)
        else:
            continue
        if v in ("", []):
            continue
        prof[k] = {"value": v, "source": _s(f.get("source"), 160), "confidence": _pick(f.get("confidence"), ["high", "medium", "low"]) or "low"}
    return {
        "score": _score(raw.get("score")), "grade": _pick(raw.get("grade"), GRADES) or "F",
        "verdict": _s(raw.get("verdict"), 300), "summary": _s(raw.get("summary"), 1500),
        "stakes": [{x: _s(s.get(x), 120) for x in ("label", "value", "note")} for s in dicts(raw.get("stakes")) if s.get("value")][:3],
        "areas": [{"key": k, "name": n, "grade": _pick(a.get("grade"), GRADES) or "F", "score": _score(a.get("score")),
                   "verdict": _s(a.get("verdict"), 400), "evidence": _lst(a.get("evidence"), 5)}
                  for k, n in BA_AREAS.items() if (a := areas.get(k))],
        "killers": [{"title": _s(x.get("title"), 140), "area": _s(x.get("area"), 40), "prio": _pick(x.get("prio"), ["P0", "P1", "P2"]) or "P1",
                     "effort": _pick(x.get("effort"), ["S", "M", "L"]) or "M", **{f: _s(x.get(f), 500) for f in ("evidence", "cost", "fix")}}
                    for x in dicts(raw.get("killers")) if x.get("title")][:6],
        "profile": prof, "rights": _lst(raw.get("rights"), 3), "blind": _lst(raw.get("blind"), 8),
    }


@router.post("/api/before-audit")
def before_audit(req: Request, body: dict = Body(...)):
    """{website, profile, app:{crawl, issues, ai_visibility}, model?} -> the report before_audit.js renders."""
    site = str(body.get("website") or "").strip()
    if not site:
        raise HTTPException(422, "Set the project's website first")
    if not re.match(r"https?://", site):
        site = "https://" + site
    k = srv.keys_for(req)
    provider, model = pick_llm(k, body.get("model"))
    try:
        home, links, raw = read_page(site, 5000)
        pages, detected, own = [home], detect(raw, links, home), _domain(home["url"])
    except HTTPException as ex:  # a site we cannot fetch is itself a finding, not a reason to stop
        pages, detected, own = [], {}, _domain(site)
        home = {"error": f"Homepage could not be fetched: {ex.detail}"}
    profile = {kk: v for kk, v in (body.get("profile") or {}).items() if v not in ("", None, [], {})}
    tools, used, skipped = gather_tools(k, own, str(profile.get("country") or ""))
    user = (f"WEBSITE (homepage as fetched now):\n{json.dumps(pages or [home], ensure_ascii=False)}\n\n"
            f"DETECTED:\n{json.dumps(detected, ensure_ascii=False)}\n\n"
            f"CLIENT_PROFILE (typed by the client):\n{json.dumps(profile, ensure_ascii=False)[:6000]}\n\n"
            f"APP_DATA (crawl checks, open issues, AI-answer tracking from this app; empty = not run):\n{json.dumps(body.get('app') or {}, ensure_ascii=False)[:30000]}\n\n"
            f"TOOLS (connected data sources; empty = not connected):\n{json.dumps(tools, ensure_ascii=False)}\n\n"
            f"NOT CONNECTED:\n{json.dumps(skipped, ensure_ascii=False)}\n\n"
            f"OUTPUT SCHEMA:\n{BA_SCHEMA}")
    out = growth_routes.llm_complete(k, provider, [{"role": "system", "content": BA_SYSTEM}, {"role": "user", "content": user}], model, max_tokens=8000, task="business_audit")
    report = clean_audit(parse_json(out["text"]))
    if not report["areas"] or not report["verdict"]:
        raise HTTPException(502, "The AI's audit came back incomplete. Run it again, or pick another model.")
    return {**report, "used": (["Website"] if pages else []) + used, "skipped": skipped, "provider": out.get("provider"), "model": out.get("model")}
