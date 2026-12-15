"""Free pre-purchase website health check at /audit: public and rule-based.

The free tier (signed in with Google) adds one LLM call that fills in the business details from the site, and holds the
report for 1-1.5 hours, then emails a link to it. The paid tier crawls more pages and adds an AI review of them for SEO,
AEO and GEO issues, merged into the same report (the score stays rule-based, so it is reproducible and signed).

The public crawl and PageSpeed can be supplemented with authorized provider data.
"""
from __future__ import annotations

import hmac
import json
import random
import secrets
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import accounts
import aeo_routes
import free_audit_google as google
import free_audit_report as rpt
import free_audit_sources as providers
import growth_routes as g
import httpx
import onboard_routes as onboard
from fastapi import APIRouter, Body, HTTPException, Request, Response
from fastapi.responses import FileResponse

router = APIRouter()
router.include_router(google.router)
HERE = Path(__file__).parent
KEY = g.sve_routes.FREE_AUDIT_WORKSPACE
MAX_PAGES, MAX_DEPTH = 25, 4
PER_IP_PER_HOUR = 5
KEY_CHECKS_PER_HOUR = 20  # failed key checks don't use up an audit, but are capped so the endpoint can't test stolen keys
CRAWL_WAIT_S = 900  # URL Inspection waits for the crawl's page list at most this long
_hits: dict[str, list[float]] = {}  # ponytail: in-memory per-process limiter; move to Redis when there is more than one server
_hits_lock = threading.Lock()
_EXTRAS: set[str] = set()  # runs whose Google / PageSpeed collection is in flight in this process
FREE_DELAY_S = (3600, 5400)  # a free report is released 1 to 1.5 hours after it starts
DETAILS_PER_HOUR = 10  # AI fills per IP: each one is a paid LLM call
DETAIL_FIELDS = ("name", "industry", "desc", "country", "locations", "services", "audience", "competitors", "seeds")
MAIL_EVERY_S = 60
PAID_MAX_PAGES = 100
PAID_AI_PAGES = 15  # ponytail: one LLM call over the first 15 crawled pages; batch it when bigger sites need full coverage
_REVIEWS: set[str] = set()  # paid runs whose AI review is in flight in this process
LENSES = {"seo": "SEO", "aeo": "Answer engine (AEO)", "geo": "Generative engine (GEO)"}

REVIEW_SYSTEM = """You are a senior SEO and AI-search auditor. Read the pages below and find what stops this site from ranking on
Google and from being used and cited by AI assistants (ChatGPT, Perplexity, Gemini, Google AI Overviews). Use three lenses:
- seo: search intent match, thin or duplicate content, weak titles and headings, missing internal links, unclear offers.
- aeo: answer-ready content: direct answers near the top, question headings, FAQs, steps, definitions, FAQ/HowTo schema.
- geo: whether an AI can understand, trust and cite the business: clear entity facts (who, what, where), named authors,
  sources, specific numbers and unique data, consistent business details, about and contact signals.
RULES
1. Every issue names pages from PAGES in "urls" and says what is (or is not) on them. Never invent numbers, pages or facts.
2. CRAWL_FINDINGS are already in the report: do not repeat them.
3. 5 to 15 issues, worst first. severity: critical | high | medium | low. effort: low | medium | high.
4. area: found (indexing), click (search result appeal and content), trust (speed, safety, mobile), ai (AI answers).
5. Write for the business owner: plain words, the concrete fix, no hype, no promises of rankings or citations.
6. Respond with ONE JSON object only, exactly in the OUTPUT SCHEMA."""
REVIEW_SCHEMA = """{"summary": "2-3 sentences: the biggest gaps", "issues": [{"title": "", "lens": "seo|aeo|geo",
 "area": "found|click|trust|ai", "severity": "high", "found": "what we saw, on which pages", "fix": "", "effort": "low", "urls": [""]}]}"""

DETAILS_SYSTEM = """You fill in a short business profile for a free website audit, from the pages below only.
Facts (name, what they sell, where) must appear in WEBSITE or DETECTED; never invent them. Audience, competitors and keywords
may be inferred from what the business sells; mark those confidence "medium" or "low". Leave a field "" (or []) with
confidence "none" when you cannot fill it responsibly. Competitors are real businesses selling the same thing in the same
market, as bare domains, never marketplaces, directories or social networks. Keywords are lowercase buyer searches.
Respond with ONE JSON object only, exactly in the OUTPUT SCHEMA."""
DETAILS_SCHEMA = """{"fields": {"name": "", "industry": "", "desc": "2 sentences: what they sell, to whom, where", "country": "",
 "locations": "comma separated", "services": "comma separated, max 12", "audience": "one line: who buys",
 "competitors": ["domain.com"], "seeds": ["keyword"]},
 "meta": {"<field>": {"source": "e.g. About page", "confidence": "high|medium|low|none"}}}"""


def _spawn(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True, name="free-audit-extras").start()


def _allow(ip: str, bucket: str = "audit", limit: int = PER_IP_PER_HOUR) -> None:
    now, k = time.time(), f"{bucket}:{ip}"
    with _hits_lock:
        recent = [t for t in _hits.get(k, []) if now - t < 3600]
        if len(recent) >= limit:
            raise HTTPException(429, "You've run the free check several times this hour. Please try again later."
                                if bucket == "audit" else "Too many API keys checked this hour. Please try again later.")
        _hits[k] = recent + [now]


def _find(ws: dict, run_id: str) -> dict | None:
    return next((s for s in ws["sites"].values() if run_id in s["runs"]), None)


def _site(run_id: str) -> dict:
    site = _find(g._read(KEY), run_id)
    if not site:
        raise HTTPException(404, "Report not found. It may have expired; run a new check.")
    return site


def _patch(run_id: str, fn) -> None:
    with g._ws(KEY) as ws:
        site = _find(ws, run_id)
        if site:
            fn(site["runs"][run_id])


def _source(run_id: str, name: str, status: str) -> None:
    _patch(run_id, lambda r: r.setdefault("sources", {}).__setitem__(name, status))


def _speed(url: str) -> dict:
    try:
        return rpt.speed_summary(aeo_routes.psi(SimpleNamespace(headers={}), url, "mobile"))  # server-level PSI_KEY
    except (HTTPException, httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        g.log.warning("free audit PageSpeed failed (%s)", type(e).__name__)
        return {"status": "error"}


def _wait_crawl(run_id: str) -> list[str]:
    deadline = time.time() + CRAWL_WAIT_S
    while time.time() < deadline and run_id in g._LIVE:
        time.sleep(1)
    site = _find(g._read(KEY), run_id) or {}
    return site.get("runs", {}).get(run_id, {}).get("report_pages", [])


def collect_extras(run_id: str, start_url: str, domain: str, token: str | None, owner: str | None, custom_speed: bool,
                   gsc_property: str = "", ga4_property: str = "") -> None:
    """PageSpeed for everyone; Search Console + GA4 when signed in. Runs beside the crawl, then inspects crawled pages."""
    try:
        if not custom_speed:
            speed = _speed(start_url)
            _patch(run_id, lambda r: (r.__setitem__("speed", speed), r.setdefault("sources", {}).__setitem__("speed", speed["status"])))
        if not token:
            return
        with google._client(token) as c:
            try:
                gsc = google.gsc_fetch(c, domain, gsc_property)
            except httpx.HTTPError as e:
                g.log.warning("free audit Search Console failed: %s", e)
                gsc = {"status": "error"}
            _source(run_id, "search_console", gsc["status"])
            try:
                ga = google.ga_fetch(c, domain, ga4_property)
            except httpx.HTTPError as e:
                g.log.warning("free audit Analytics failed: %s", e)
                ga = {"status": "error"}
            _source(run_id, "analytics", ga["status"])
            inspections: list[dict] = []
            if gsc["status"] == "ok":
                _source(run_id, "inspection", "waiting")
                crawled = _wait_crawl(run_id)
                shown = [p["keys"][0] for p in sorted(gsc["pages"], key=lambda p: -p["impressions"])]
                seen = {rpt.path_of(u) for u in shown}
                # homepage, then crawled pages Google never shows (where indexing problems hide), then the most-shown pages
                targets = list(dict.fromkeys([start_url, *(u for u in crawled if rpt.path_of(u) not in seen), *shown]))
                inspections = google.gsc_inspect(c, gsc["property"], targets)
                _source(run_id, "inspection", "ok" if inspections else "error")
        gsum = ({**rpt.gsc_summary(gsc["totals"], gsc["pages"], gsc["queries"], gsc["sitemaps"], inspections, start_url),
                 "property": gsc["property"], "range": gsc["range"]} if gsc["status"] == "ok" else {"status": gsc["status"]})
        gasum = ({**rpt.ga_summary(ga["channels"], ga["landing"]), "property": ga["property"], "range": ga["range"]}
                 if ga["status"] == "ok" else {"status": ga["status"]})
        _patch(run_id, lambda r: r.__setitem__("google", {"owner": owner, "at": time.time(), "search_console": gsum, "analytics": gasum}))
    except Exception:
        g.log.exception("free audit extras %s failed", run_id)
    finally:
        _patch(run_id, lambda r: r.__setitem__("extras_done", True))
        _EXTRAS.discard(run_id)


def _mine(req: Request, data: dict | None) -> dict | None:
    owner = google.owner_of(google.browser_id(req))
    if not data or not owner or not secrets.compare_digest(data["owner"] or "", owner):
        return None
    if time.time() - data["at"] > google.KEEP_DAYS * 86400:
        return None
    return data


def _authorized_data(credentials: dict, url: str) -> dict:
    data = {}
    for name, key in credentials.items():
        try:
            if name == "pagespeed":
                data["speed"] = rpt.speed_summary(aeo_routes.fetch_psi(url, "mobile", key))
            else:
                data[name] = providers.FETCH[name](key, url if name == "bing" else g._domain(url))
                if name == "bing" and data[name]["status"] == "no_property":
                    raise providers.BadKey("This Bing key has no verified property covering the website address.")
        except providers.BadKey as exc:
            raise HTTPException(422, {"field": name, "message": str(exc)}) from None
        except (HTTPException, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            label = providers.SOURCE_NAMES[name]
            message = f"Could not read {label} data. Check the key, API access and quota, or clear the field to continue."
            raise HTTPException(422, {"field": name, "message": message}) from None
    return data


def _signature(report: dict) -> str:
    configured = g.srv.env_keys().get("FREE_AUDIT_SIGNING_KEY")
    if configured:
        key = configured.encode()
    else:
        key = g.db.fget_or_create(g.STATE_FILE.with_name("free_audit_signing.key"), lambda: secrets.token_bytes(32))
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hmac.digest(key, payload, "sha256").hex()


# ---------------- routes ----------------
@router.get("/audit")
def page():
    return FileResponse(HERE / "free_audit.html")


@router.get("/welcome")
def landing():
    return FileResponse(HERE / "landing.html")


@router.get("/api/free-audit-plans")
def plans():
    return {k: {"price_usd": p["price_usd"], "audits": p["audits"], "audit_pages": p["audit_pages"]} for k, p in g.PLANS.items()}


def _clean_details(details: object) -> dict:
    """What the visitor confirmed: known fields only, as short plain strings. Line breaks stay (competitors are one per line)."""
    if not isinstance(details, dict):
        return {}
    tidy = lambda v: "\n".join(" ".join(line.split()) for line in v.splitlines() if line.strip())[:1000]  # noqa: E731
    return {k: tidy(details[k]) for k in DETAIL_FIELDS if isinstance(details.get(k), str) and details[k].strip()}


def clean_review(raw: dict, domain: str) -> tuple[str, list[dict]]:
    """The model's review -> report issues (same shape as the rule findings). Anything malformed is dropped."""
    out = []
    for n, x in enumerate([x for x in raw.get("issues") or [] if isinstance(x, dict) and x.get("title")][:15], 1):
        lens = onboard._pick(x.get("lens"), list(LENSES)) or "seo"
        urls = [u for u in onboard._lst(x.get("urls"), 20) if g._domain(u) == domain]
        out.append(rpt.issue(f"AI-{lens.upper()}-{n:02d}", source="ai_review", severity=onboard._pick(x.get("severity"), ["critical", "high", "medium", "low"]) or "medium",
                             area=onboard._pick(x.get("area"), ["found", "click", "trust", "ai"]) or ("ai" if lens != "seo" else "click"),
                             headline=onboard._s(x.get("title"), 140), technical=f"{LENSES[lens]} review", found=onboard._s(x.get("found"), 800),
                             fix=onboard._s(x.get("fix"), 800), effort=onboard._pick(x.get("effort"), ["low", "medium", "high"]) or "medium",
                             count=max(1, len(urls)), examples=urls))
    return onboard._s(raw.get("summary"), 600), out


def ai_review(run_id: str, start_url: str, details: dict) -> None:
    """Paid tier: after the crawl, one LLM pass reads the crawled pages and returns SEO, AEO and GEO issues."""
    try:
        crawled = _wait_crawl(run_id) or [start_url]
        run = _find(g._read(KEY), run_id)["runs"][run_id]
        known = sorted({rpt.PLAIN.get(f["rule_id"], f["rule_id"]) for f in run.get("report_findings", [])})
        pages = []
        for u in crawled[:PAID_AI_PAGES]:
            try:
                pages.append(onboard.read_page(u, 2500)[0])
            except HTTPException:
                pass
        if not pages:
            raise RuntimeError("no page could be read")
        k = g.srv.env_keys()
        provider, model = onboard.pick_llm(k, None)
        user = (f"BUSINESS (confirmed by the owner):\n{json.dumps(details, ensure_ascii=False)}\n\n"
                f"CRAWL_FINDINGS:\n{json.dumps(known, ensure_ascii=False)}\n\nPAGES:\n{json.dumps(pages, ensure_ascii=False)}\n\n"
                f"OUTPUT SCHEMA:\n{REVIEW_SCHEMA}")
        out = g.llm_complete(k, provider, [{"role": "system", "content": REVIEW_SYSTEM}, {"role": "user", "content": user}], model,
                             max_tokens=6000, task="paid_audit_review")
        summary, issues = clean_review(onboard.parse_json(out["text"]), run["domain"])
        review = {"summary": summary, "issues": issues, "pages_read": [p["url"] for p in pages]}
        _patch(run_id, lambda r: (r.__setitem__("ai_review", review), r["sources"].__setitem__("ai_review", "ok")))
    except Exception:  # noqa: BLE001  the rule-based report still ships; the review shows as unavailable
        g.log.exception("paid audit AI review %s failed", run_id)
        _source(run_id, "ai_review", "error")
    finally:
        _REVIEWS.discard(run_id)


def send_ready_emails() -> int:
    """Email every free report whose release time has passed. Claimed before sending, so nobody gets it twice."""
    now, due = time.time(), []
    with g._ws(KEY) as ws:
        for site in ws["sites"].values():
            for r in site["runs"].values():
                if r.get("notify") and not r.get("notified") and r.get("release_at", now + 1) <= now:
                    state = g._run_view(r)["state"]
                    if state == "running":
                        continue  # crawl still going: the report shows as soon as it finishes, and the email goes then
                    r["notified"] = time.time()
                    due.append((r["notify"], r["domain"], r["link"], state))
    k = g.srv.env_keys()
    for to, domain, link, state in due:
        ok = state in ("completed", "partial")
        body = (f"Hi,\n\nYour free SEO and AI search audit of {domain} is ready:\n\n{link}\n\n"
                "Every problem is ranked by impact, with the evidence and the fix.\n\nPapermark\n" if ok else
                f"Hi,\n\nWe couldn't finish the audit of {domain}. The site may have blocked our crawler or been offline.\n"
                f"You can run it again here:\n\n{link.split('#')[0]}\n\nPapermark\n")
        try:
            accounts.send_mail(k, to, f"Your audit of {domain} is ready" if ok else f"Your audit of {domain} didn't finish", body)
        except Exception as e:  # noqa: BLE001  a failed send is logged, never retried into a duplicate
            g.log.warning("free audit email to report %s failed: %s", link, type(e).__name__)
    return len(due)


def _mail_loop() -> None:
    while True:
        try:
            send_ready_emails()
        except Exception:  # noqa: BLE001
            g.log.exception("free audit email sweep failed")
        time.sleep(MAIL_EVERY_S)


def start_mailer() -> None:
    threading.Thread(target=_mail_loop, daemon=True, name="free-audit-mail").start()


@router.post("/api/free-audit/details")
def details(req: Request, url: str = Body(..., embed=True)):
    """One LLM pass over the site fills in the business details; the visitor confirms them before the audit runs."""
    if not google.session(req) and not google.demo():
        raise HTTPException(401, "Sign in with Google first.")
    site = g.normalize_url(url if "//" in url else f"https://{url.strip()}")
    if not site or len(url) > 300:
        raise HTTPException(422, "Enter your website address, like example.com")
    k = g.srv.env_keys()
    provider, model = onboard.pick_llm(k, None)  # fail fast, before reading the site
    _allow(req.client.host if req.client else "?", "details", DETAILS_PER_HOUR)
    pages, detected, own = onboard.read_site(site)
    msgs = [{"role": "system", "content": DETAILS_SYSTEM},
            {"role": "user", "content": f"WEBSITE:\n{json.dumps(pages, ensure_ascii=False)}\n\nDETECTED:\n"
                                        f"{json.dumps(detected, ensure_ascii=False)}\n\nOUTPUT SCHEMA:\n{DETAILS_SCHEMA}"}]
    out = g.llm_complete(k, provider, msgs, model, max_tokens=2000, task="free_audit_details")
    fields, meta = onboard.clean(onboard.parse_json(out["text"]), own, detected)
    if not fields.get("competitors"):  # the site alone rarely names rivals: look them up on the live web, as onboarding does
        home = pages[0] if pages else {}
        try:
            found = onboard.web_competitors(k, provider, model, own, fields.get("desc") or home.get("meta") or home.get("title") or "",
                                            f"{fields.get('locations') or ''} {fields.get('country') or ''}", "free_audit_details")
            if found:
                fields["competitors"] = found
                meta["competitors"] = {"source": "Live web search", "confidence": "low"}
        except HTTPException:
            pass  # the visitor can still type them in
    return {"fields": {f: fields[f] for f in DETAIL_FIELDS if f in fields},
            "meta": {f: meta[f] for f in DETAIL_FIELDS if f in meta}, "pages": [p["url"] for p in pages]}


@router.post("/api/free-audit")
def start(req: Request, response: Response, url: str = Body(...), credentials: object = Body(None), use_google: bool = Body(True),
          gsc_property: str = Body(""), ga4_property: str = Body(""), tier: str = Body(""), details: object = Body(None)):
    normalized = g.normalize_url(url if "//" in url else f"https://{url.strip()}")
    if not normalized or not url.strip() or len(url) > 300:
        raise HTTPException(422, "Enter your website address, like example.com")
    if credentials is None:
        credentials = {}
    if (not isinstance(credentials, dict) or credentials.keys() - providers.SOURCE_NAMES.keys()
            or any(not isinstance(value, str) or len(value) > 1024 for value in credentials.values())):
        raise HTTPException(422, "Enter a valid API key for each selected source.")
    credentials = {name: value.strip() for name, value in credentials.items() if value.strip()}
    if "ahrefs" in credentials and "semrush" in credentials:
        raise HTTPException(422, {"field": "semrush", "message": "Use either Ahrefs or Semrush, not both."})
    gsc_property, ga4_property = gsc_property.strip(), ga4_property.strip().removeprefix("properties/")
    if len(gsc_property) > 300:
        raise HTTPException(422, {"field": "gsc_property", "message": "That Search Console property is too long."})
    if ga4_property and not ga4_property.isdigit():
        raise HTTPException(422, {"field": "ga4_property", "message": "A GA4 property ID is digits only, like 412345678."})
    if tier not in ("", "free", "paid"):
        raise HTTPException(422, "Unknown audit type.")
    free, paid = tier == "free", tier == "paid"
    demo = google.demo()
    email = ((google.session(req) or {}).get("email") or None) if tier else None
    if tier and not email and not demo:
        raise HTTPException(401, "Sign in with Google first, so we know where to send your report.")
    if paid and not (demo or google.paid_allowed(email)):
        raise HTTPException(402, "The full audit isn't open for payment yet. Start with the free audit, or ask us for access.")
    ip = req.client.host if req.client else "?"
    if credentials:
        _allow(ip, "keys", KEY_CHECKS_PER_HOUR)
    data = _authorized_data(credentials, normalized)  # verified first, so a mistyped key doesn't use up an audit
    _allow(ip)
    s = google.session(req) if use_google else None
    bid = google.browser_id(req)
    if data and not bid:
        bid = secrets.token_urlsafe(32)
        google.set_browser_cookie(req, response, bid)
    owner = google.owner_of(bid)
    run = g.start_audit(KEY, normalized, max_pages=PAID_MAX_PAGES if paid else MAX_PAGES, max_depth=MAX_DEPTH, retain_report=True)
    rid = run["id"]
    start_url = _site(rid)["runs"][rid]["start_url"]
    signed = "pending" if s else "skipped"
    def configure(r):
        r["free_audit_scoring"] = rpt.SCORING_VERSION
        r["sources"] = dict(speed="skipped" if "speed" in data else "pending", search_console=signed, analytics=signed)
        r["google_owner"] = owner if s else None
        if data:
            r["authorized_sources"] = {"owner": owner, "at": time.time(), "data": data}
        if paid:
            r["tier"] = "paid"
            r["details"] = _clean_details(details)
            r["sources"]["ai_review"] = "pending"
        if free:
            r["tier"] = "free"
            r["release_at"] = time.time() + random.randint(*FREE_DELAY_S)
            r["notify"] = email  # None in a signed-out demo: nothing is emailed
            r["details"] = _clean_details(details)
            r["link"] = f"{(g.srv.env_keys().get('PUBLIC_URL') or str(req.base_url)).rstrip('/')}/audit#run={rid}"

    _patch(rid, configure)
    _EXTRAS.add(rid)
    if paid:
        _REVIEWS.add(rid)
        _spawn(ai_review, rid, start_url, _clean_details(details))
    _spawn(collect_extras, rid, start_url, run["domain"], s["token"] if s else None, owner, "speed" in data,
           gsc_property, ga4_property)
    return run


@router.get("/api/free-audit/{run_id}")
def report(req: Request, response: Response, run_id: str):
    response.headers["Cache-Control"] = "private, no-store"
    site = _site(run_id)
    run = g._run_view(site["runs"][run_id])
    sources = {"crawl": run["state"], **run.get("sources", {})}
    limit = run["config"]["max_pages"]
    reviewing = sources.get("ai_review") == "pending" and run_id in _REVIEWS
    if sources.get("ai_review") == "pending" and not reviewing:
        sources["ai_review"] = "error"  # the server restarted mid-review
    if run.get("release_at", 0) > time.time():  # free tier: the report is held until its release time, on the server
        return {"state": "queued", "domain": run["domain"], "ready_at": int(run["release_at"]),
                "email_enabled": bool(g.srv.env_keys().get("SMTP_HOST") and run.get("notify")), "details": run.get("details", {})}
    mine = _mine(req, run.get("google"))
    owns_pending = run["state"] == "running" or run_id in _EXTRAS
    if not mine and not (owns_pending and run.get("google_owner") and run["google_owner"] == google.owner_of(google.browser_id(req))):
        sources.update(search_console="skipped", analytics="skipped")
        sources.pop("inspection", None)
    authorized = _mine(req, run.get("authorized_sources"))
    data = authorized["data"] if authorized else {}
    sources.update({name: value["status"] for name, value in data.items()})
    if run["state"] == "running" or (not run.get("extras_done") and run_id in _EXTRAS) or reviewing:
        return {"state": "running", "domain": run["domain"], "pages": (run.get("progress") or {}).get("pages", run.get("pages", 0)),
                "limit": limit, "sources": sources}
    if run["state"] in ("interrupted", "failed"):
        return {"state": run["state"], "domain": run["domain"], "error": run.get("error"), "sources": sources}
    found = run.get("report_findings")
    if found is None:  # Compatibility with runs created before per-run findings were saved.
        found = [f for f in site["findings"].values() if f.get("last_seen_run") == run_id]
    review = run.get("ai_review")
    out = rpt.build_report(run, found, mine, data.get("speed", run.get("speed")), sources, limit, data=data,
                           extra_issues=review["issues"] if review else ())  # listed and counted, never scored
    if review:
        if review["summary"]:
            out["insights"].insert(0, {"source": "ai_review", "tone": "neutral", "text": review["summary"]})
        out["ai_review"] = {"pages_read": len(review["pages_read"]), "issues": len(review["issues"])}
    if run.get("tier"):
        out["tier"] = run["tier"]
    fetched = authorized["at"] if authorized else None
    out.update(report_id=run_id, rules_version=run.get("rules_version"), state=run["state"], private=bool(mine or authorized),
               provenance=rpt.provenance(run, mine, data, data.get("speed", run.get("speed")), sources,
                                         time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(fetched)) if fetched else None))
    if run.get("retain_report") and run.get("extras_done"):
        out["signature"] = _signature(out)
        out["signature_alg"] = "HMAC-SHA256"
    out.update(signed_in=bool(google.session(req)), google_available=google.available(), has_google_data=bool(mine))
    return out


@router.post("/api/free-audit/{run_id}/verify")
def verify(req: Request, response: Response, run_id: str, signature: str = Body(...), report_data: dict = Body(...)):
    current = report(req, response, run_id)
    expected = current.pop("signature", None)
    current.pop("signature_alg", None)
    for field in ("signed_in", "google_available", "has_google_data", "speed_key_needed"):
        current.pop(field, None)
    return {"verified": bool(expected and len(signature) == 64 and signature.isascii()
                             and hmac.compare_digest(expected, signature) and current == report_data)}


@router.delete("/api/free-audit/{run_id}/sources")
def forget_sources(req: Request, run_id: str):
    with g._ws(KEY) as ws:
        site = _find(ws, run_id)
        run = site["runs"][run_id] if site else {}
        if not _mine(req, run.get("authorized_sources")):
            raise HTTPException(404, "No API-key data for this report in this browser.")
        del run["authorized_sources"]
    return {"ok": True}


@router.delete("/api/free-audit/{run_id}/google")
def forget(req: Request, run_id: str):
    with g._ws(KEY) as ws:
        site = _find(ws, run_id)
        run = site["runs"][run_id] if site else None
        gd, owner = (run or {}).get("google"), google.owner_of(google.browser_id(req))
        if not gd or not owner or not secrets.compare_digest(gd["owner"] or "", owner):
            raise HTTPException(404, "No Google data for this report in this browser.")
        run.pop("google")
    return {"ok": True}
