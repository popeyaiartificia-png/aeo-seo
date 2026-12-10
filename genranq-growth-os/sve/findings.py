"""Turn rule hits into durable findings: dedupe, prioritise with an explanation, track recurrence and
verified resolution, build the run scorecard and the crawl-to-crawl diff (SEO-017, EXE-001/002, CRL-011)."""

from __future__ import annotations

import hashlib
import math
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import rules
from .config import get_settings
from .crawler import robots_from_record
from .models import CrawlRun, Finding, Page, Site

SCORING_VERSION = "2026.11.0"
SEVERITY_WEIGHT = {"critical": 10.0, "high": 6.0, "medium": 3.0, "low": 1.0, "info": 0.25}
EFFORT_DIVISOR = {"low": 1.0, "medium": 2.0, "high": 3.0}
OPEN_STATES = ("open", "in_progress")
TRIAGE_STATES = ("open", "in_progress", "accepted_risk", "false_positive")
PRIORITY_NOTE = "Internal triage heuristic. Not a search-engine metric and not a prediction of ranking change."


def build_crawl_data(db: Session, run: CrawlRun, site: Site) -> rules.CrawlData:
    rows = db.execute(select(Page.url, Page.fetch_state, Page.status_code, Page.location, Page.depth, Page.data, Page.fetched_at)
                      .where(Page.run_id == run.id)).all()
    pages = {r.url: rules.PageView(r.url, r.fetch_state, r.status_code, r.location, r.depth, r.data or {},
                                   r.fetched_at.isoformat(timespec="seconds")) for r in rows}
    return rules.CrawlData(start_url=site.start_url, pages=pages, sitemap_urls=set(run.sitemaps.get("urls", {})),
                           robots=robots_from_record(run.robots), robots_record=run.robots,
                           https_redirect=run.stats.get("https_redirect"), token=get_settings().robots_token.lower(),
                           stats=run.stats or {})


def fingerprint(rule_id: str, target: str) -> str:
    return hashlib.sha256(f"{rule_id}|{target}".encode()).hexdigest()[:32]


def score(rule: rules.Rule, hit: rules.Hit, cd: rules.CrawlData, severity: str, confidence: float) -> tuple[float, list[dict]]:
    n = max(1, len(hit.affected))
    reach = 1 + math.log2(n)
    depths = [cd.depth[u] for u in hit.affected if u in cd.depth]
    key = hit.target == "site" or cd.start_url in hit.affected or (bool(depths) and min(depths) <= 1)
    key_mult = 1.5 if key else 1.0
    effort = EFFORT_DIVISOR[rule.effort]
    value = SEVERITY_WEIGHT[severity] * confidence * reach * key_mult / effort
    return round(value, 2), [
        {"factor": "severity", "value": severity, "multiplier": SEVERITY_WEIGHT[severity]},
        {"factor": "confidence", "value": confidence, "multiplier": confidence},
        {"factor": "reach", "value": f"{n} URL(s)", "multiplier": round(reach, 2)},
        {"factor": "key page", "value": "site-wide/homepage/depth<=1" if key else "no", "multiplier": key_mult},
        {"factor": "effort", "value": rule.effort, "multiplier": round(1 / effort, 2)},
        {"factor": "formula", "value": "severity x confidence x reach x key page / effort", "version": SCORING_VERSION},
    ]


def upsert_findings(db: Session, run: CrawlRun, site: Site, hits: list[tuple[rules.Rule, rules.Hit]],
                    cd: rules.CrawlData, failed_rules: set[str]) -> dict:
    existing = {f.fingerprint: f for f in db.scalars(select(Finding).where(Finding.site_id == site.id))}
    seen, created, regressed = set(), 0, 0
    for r, h in hits:
        fp = fingerprint(r.id, h.target)
        if fp in seen:
            continue
        seen.add(fp)
        sev, conf = h.severity or r.severity, h.confidence or r.confidence
        prio, expl = score(r, h, cd, sev, conf)
        fields = dict(rule_id=r.id, rule_version=r.version, category=r.category, severity=sev, confidence=conf, title=r.title,
                      target=h.target, affected_urls=h.affected, evidence=h.evidence, observation=h.observation,
                      recommendation=r.recommendation, validation_method=r.validation, fix_risk=r.fix_risk, effort=r.effort,
                      priority=prio, score_explanation=expl, last_seen_run_id=run.id)
        f = existing.get(fp)
        if f is None:
            db.add(Finding(tenant_id=run.tenant_id, site_id=site.id, fingerprint=fp, first_seen_run_id=run.id, **fields))
            created += 1
        else:
            for k, v in fields.items():
                setattr(f, k, v)
            f.occurrences += 1
            if f.status == "resolved":
                f.status, f.resolved_run_id, f.status_reason = "open", None, "Regressed: detected again after verified resolution"
                f.regressions += 1
                regressed += 1
    resolved = 0
    for fp, f in existing.items():
        # Absence of a hit is not proof when its underlying evidence could not be checked.
        if (fp not in seen and f.status in OPEN_STATES and f.rule_id in rules.RULES
                and f.rule_id not in failed_rules and resolution_observed(f, cd)):
            f.status, f.resolved_run_id, f.status_reason = (
                "resolved", run.id, "Not detected after successfully rechecking all affected URLs and evidence sources"
            )
            resolved += 1
    return {"new": created, "resolved": resolved, "regressed": regressed, "detected": len(seen)}


def resolution_observed(f: Finding, cd: rules.CrawlData) -> bool:
    """Require positive evidence, including link targets, before closing a previous finding."""
    if f.rule_id in {"IDX-007", "CRAWL-001", "AEO-001"}:
        return cd.robots.mode != "disallow_all" and cd.robots_record.get("status") is not None
    if f.rule_id == "SEC-001":
        hr = cd.https_redirect or {}
        return bool(hr.get("status") in (301, 308) and (hr.get("location") or "").startswith("https://"))
    if f.rule_id == "AEO-002":
        return bool(((cd.stats.get("llms_txt") or {}).get("check") or {}).get("valid"))
    if f.rule_id == "HTTP-006":
        return (cd.stats.get("not_found_probe") or {}).get("status") in (404, 410)
    urls = set(f.affected_urls) | {e["url"] for e in f.evidence if e.get("url")}
    if not urls:
        return False
    for url in urls:
        p = cd.pages.get(url)
        if p is None or p.fetch_state != "fetched" or p.status is None or p.status >= 400:
            return False
        if p.data.get("parse_error") or p.data.get("truncated"):
            return False
        if f.category in {"on_page", "content", "mobile", "images", "structured_data", "international", "rendering",
                          "social", "performance", "security"} and not p.html:
            return False
    return True


def scorecard(cd: rules.CrawlData, hits: list[tuple[rules.Rule, rules.Hit]], run: CrawlRun) -> dict:
    states = Counter(p.fetch_state for p in cd.pages.values())
    html = [p for p in cd.pages.values() if p.html]
    indexable = [p for p in html if p.indexable]
    severe = {u for r, h in hits if (h.severity or r.severity) in ("critical", "high") for u in h.affected}
    site_level_severe = any(h.target == "site" and (h.severity or r.severity) in ("critical", "high") for r, h in hits)
    healthy = [p for p in indexable if p.url not in severe]
    sev = Counter(h.severity or r.severity for r, h in hits)
    return {
        "version": SCORING_VERSION,
        "coverage": {
            "urls_recorded": len(cd.pages), "fetched": states["fetched"], "blocked_robots": states["blocked_robots"],
            "blocked_unsafe": states["blocked_unsafe"], "blocked_policy": states["blocked_policy"], "failed": states["failed"],
            "not_crawled": run.stats.get("not_crawled", 0), "sitemap_urls": len(cd.sitemap_urls),
            "sitemap_urls_crawled": len(cd.sitemap_urls & set(cd.pages)), "limit_reached": run.stats.get("limit_reached", False),
        },
        "technical_health": {
            "value": round(100 * len(healthy) / len(indexable), 1) if indexable else None,
            "numerator": len(healthy), "denominator": len(indexable), "site_level_critical_or_high": site_level_severe,
            "formula": "Indexable HTML pages with no critical/high finding / indexable HTML pages crawled in this run",
            "limitations": "Covers only pages crawled in this run, from raw (unrendered) HTML. A healthy score does not mean the "
                           "site will be indexed, ranked or cited.",
        },
        "indexability": {"html_pages": len(html), "indexable": len(indexable),
                         "noindex": sum(1 for p in html if p.data.get("noindex")),
                         "canonicalised_elsewhere": sum(1 for p in html if p.canonical not in (None, p.url))},
        "findings": {"by_severity": {s: sev.get(s, 0) for s in rules.SEVERITIES},
                     "by_category": dict(Counter(r.category for r, _ in hits))},
    }


def _snapshot(db: Session, run_id) -> dict[str, tuple]:
    rows = db.execute(select(Page.url, Page.fetch_state, Page.status_code, Page.data).where(Page.run_id == run_id)).all()
    return {r.url: (r.fetch_state, r.status_code, (r.data or {}).get("title"), (r.data or {}).get("noindex", False),
                    ((r.data or {}).get("canonicals") or [None])[0]) for r in rows}


def diff_runs(db: Session, run: CrawlRun) -> dict | None:
    prev = db.scalar(select(CrawlRun).where(CrawlRun.site_id == run.site_id, CrawlRun.id != run.id,
                                            CrawlRun.state.in_(("completed", "partial")), CrawlRun.created_at < run.created_at)
                     .order_by(CrawlRun.created_at.desc()).limit(1))
    if prev is None:
        return None
    a, b = _snapshot(db, prev.id), _snapshot(db, run.id)
    both = sorted(set(a) & set(b))
    changes = {
        "new": sorted(set(b) - set(a)),
        "removed": sorted(set(a) - set(b)),
        "status_changed": [{"url": u, "from": a[u][1], "to": b[u][1]} for u in both if a[u][1] != b[u][1]],
        "title_changed": [{"url": u, "from": a[u][2], "to": b[u][2]} for u in both if a[u][2] != b[u][2]],
        "newly_noindex": [u for u in both if b[u][3] and not a[u][3]],
        "newly_blocked": [u for u in both if b[u][0].startswith("blocked_") and not a[u][0].startswith("blocked_")],
        "canonical_changed": [{"url": u, "from": a[u][4], "to": b[u][4]} for u in both if a[u][4] != b[u][4]],
    }
    out = {k: v[:500] for k, v in changes.items()}
    out["counts"] = {k: len(v) for k, v in changes.items()}
    out["previous_run_id"] = str(prev.id)
    out["note"] = "'removed' means not recorded in this run; with a page limit it may simply not have been reached."
    return out


def finalize_run(db: Session, run: CrawlRun, site: Site) -> dict:
    cd = build_crawl_data(db, run, site)
    hits, errors = rules.run_rules(cd)
    summary = upsert_findings(db, run, site, hits, cd, set(errors))
    run.rules_version = rules.RULESET_VERSION
    run.scorecard = scorecard(cd, hits, run)
    run.stats = {**run.stats, "findings": summary, "rule_errors": errors, "diff": diff_runs(db, run)}
    db.commit()
    return summary
