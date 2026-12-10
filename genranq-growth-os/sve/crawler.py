"""Read-only crawl: robots.txt -> sitemaps -> polite breadth-first fetch -> evidence snapshots.

Every page is committed as it is fetched, so a crashed worker resumes the same run from the database
instead of starting over (CRL-008). No model calls happen here.
"""

from __future__ import annotations

import gzip
import io
import logging
import time
import uuid
import xml.etree.ElementTree as ET
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import unquote, urlsplit

import defusedxml.ElementTree as DET
from defusedxml import DefusedXmlException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import parse, robots
from .config import get_settings
from .models import CrawlRun, Page, Site
from .net import Fetcher, Response, normalize_url

log = logging.getLogger(__name__)

MAX_SITEMAPS = 25
MAX_SITEMAP_URLS = 50_000
MAX_SITEMAP_BYTES = 50 * 1024 * 1024
CIRCUIT_BREAKER_FAILURES = 10
NOT_FOUND_PROBE_PATH = "artificia-404-check-"


class Interrupted(Exception):
    """Worker shutdown mid-crawl: the job is re-queued and the run resumes later."""


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def scope_hosts(domain: str) -> set[str]:
    bare = domain.removeprefix("www.")
    return {bare, f"www.{bare}"}


def load_robots(fetcher: Fetcher, origin: str) -> tuple[robots.Robots, dict]:
    r = fetcher.follow(f"{origin}/robots.txt", max_bytes=robots.MAX_ROBOTS_BYTES)
    body = r.body.decode("utf-8", errors="replace") if r.status and 200 <= r.status < 300 else ""
    rb = robots.from_status(r.status, body)
    return rb, {"url": f"{origin}/robots.txt", "status": r.status, "error": r.error, "mode": rb.mode,
                "body": body[:100_000], "fetched_at": now_iso()}


def robots_from_record(rec: dict) -> robots.Robots:
    return robots.parse(rec.get("body", "")) if rec.get("mode") == "rules" else robots.Robots(mode=rec.get("mode", "disallow_all"))


def parse_sitemap(body: bytes) -> tuple[str, list[tuple[str, str | None]]]:
    if body[:2] == b"\x1f\x8b":
        body = gzip.GzipFile(fileobj=io.BytesIO(body)).read(MAX_SITEMAP_BYTES + 1)
        if len(body) > MAX_SITEMAP_BYTES:
            raise ValueError("decompressed sitemap exceeds 50 MB")
    root = DET.fromstring(body)  # defusedxml: no DTDs, entity expansion or external entities
    entries = []
    for child in root:
        loc = lastmod = None
        for el in child:
            name = el.tag.rsplit("}", 1)[-1]
            if name == "loc":
                loc = (el.text or "").strip()
            elif name == "lastmod":
                lastmod = (el.text or "").strip()
        if loc:
            entries.append((loc, lastmod))
    return root.tag.rsplit("}", 1)[-1], entries


def discover_sitemaps(fetcher: Fetcher, origin: str, rb: robots.Robots, in_scope: Callable[[str], bool]) -> dict:
    queue = deque(rb.sitemaps or [f"{origin}/sitemap.xml"])
    seen: set[str] = set()
    urls: dict[str, str | None] = {}
    report: dict = {"source": "robots.txt" if rb.sitemaps else "default location", "sitemaps": [], "invalid": []}
    while queue and len(seen) < MAX_SITEMAPS and len(urls) < MAX_SITEMAP_URLS:
        sm = normalize_url(queue.popleft())
        if not sm or sm in seen:
            continue
        seen.add(sm)
        if not in_scope(sm):
            report["sitemaps"].append({"url": sm, "status": None, "count": 0, "fetched_at": None,
                                       "error": "Sitemap host is outside the authorized crawl scope", "state": "blocked_policy"})
            continue
        r = fetcher.follow(sm, max_bytes=MAX_SITEMAP_BYTES)
        entry = {"url": sm, "status": r.status, "error": r.error, "count": 0, "fetched_at": now_iso()}
        if r.status == 200 and r.body:
            try:
                kind, entries = parse_sitemap(r.body)
            except (ET.ParseError, DefusedXmlException, ValueError, OSError, EOFError) as e:
                entry["error"] = f"parse error: {e}"
            else:
                entry.update(kind=kind, count=len(entries))
                if len(entries) > 50_000:
                    entry["warning"] = "exceeds the 50,000 URL protocol limit"
                for loc, lastmod in entries:
                    u = normalize_url(loc)
                    if kind == "sitemapindex" and u:
                        queue.append(u)
                    elif kind == "urlset" and u and in_scope(u):
                        urls.setdefault(u, lastmod)
                    elif len(report["invalid"]) < 200:
                        report["invalid"].append({"sitemap": sm, "loc": loc[:300], "reason": "invalid or off-site URL"})
        report["sitemaps"].append(entry)
    report["truncated"] = len(urls) >= MAX_SITEMAP_URLS
    report["urls"] = urls
    return report


def fetch_with_retry(fetcher: Fetcher, url: str, sleep: Callable[[float], None], attempts: int = 3) -> Response:
    """Bounded retries with exponential backoff on network errors, 429 and 502-504 (honours Retry-After)."""
    for i in range(attempts):
        r = fetcher.get(url, body_for=lambda resp: resp.is_html)
        retryable = not r.blocked and (r.error is not None or r.status in (429, 502, 503, 504))
        if not retryable or i == attempts - 1:
            return r
        sleep(min(r.retry_after() or 2 ** i, 30))
    return r


def crawl(db: Session, run: CrawlRun, site: Site, fetcher: Fetcher, *,
          heartbeat: Callable[[], None] = lambda: None,
          should_stop: Callable[[], str | None] = lambda: None,
          sleep: Callable[[float], None] = time.sleep,
          clock: Callable[[], float] = time.monotonic) -> str:
    """Mediate all crawl requests and retain the final quiet period before host-lock release."""
    from .politeness import PoliteFetcher, host_allowed

    hosts = scope_hosts(site.domain)
    excluded = [str(p) for p in run.config.get("excluded_paths", []) if str(p).startswith("/")]

    def allowed(url):
        return host_allowed(url, hosts) and not any(unquote(urlsplit(url).path).startswith(p) for p in excluded)

    polite = PoliteFetcher(fetcher, allowed=allowed, delay=run.config.get("delay", get_settings().crawl_delay_s),
                           sleep=sleep, clock=clock, heartbeat=heartbeat)
    try:
        return _crawl(db, run, site, polite, heartbeat=heartbeat, should_stop=should_stop, sleep=sleep)
    finally:
        polite.finish()


def _crawl(db: Session, run: CrawlRun, site: Site, fetcher, *,
           heartbeat: Callable[[], None], should_stop: Callable[[], str | None], sleep: Callable[[float], None]) -> str:
    """Crawl one run to completion. Returns the run outcome: 'completed' or 'partial'."""
    s = get_settings()
    cfg = run.config
    token = cfg.get("robots_token", s.robots_token)
    start = site.start_url
    sp = urlsplit(start)
    origin = f"{sp.scheme}://{sp.netloc}"
    hosts = scope_hosts(site.domain)

    def in_scope(u: str) -> bool:
        return urlsplit(u).hostname in hosts

    def permitted(u: str) -> bool:
        path = unquote(urlsplit(u).path)
        excluded = [str(p) for p in cfg.get("excluded_paths", []) if str(p).startswith("/")]
        return in_scope(u) and not any(path.startswith(p) for p in excluded)

    if not run.robots:  # fresh run (a resumed run reuses what it already observed)
        rb, rec = load_robots(fetcher, origin)
        run.robots = rec
        fetcher.set_delay(max(cfg.get("delay", s.crawl_delay_s), min(rb.crawl_delay(token) or 0, s.crawl_max_delay_s)))
        run.sitemaps = discover_sitemaps(fetcher, origin, rb, in_scope) if rb.mode != "disallow_all" else {
            "source": "skipped: robots.txt unreachable", "sitemaps": [], "invalid": [], "urls": {}}
        stats = dict(run.stats)
        if sp.scheme == "https" and rb.can_fetch(token, "/"):
            hr = fetcher.get(f"http://{sp.netloc}/", body_for=lambda _: False)
            stats["https_redirect"] = {"url": f"http://{sp.netloc}/", "status": hr.status, "location": hr.location,
                                       "error": hr.error, "fetched_at": now_iso()}
        llms = f"{origin}/llms.txt"
        if rb.can_fetch(token, llms) and permitted(llms):
            lr = fetcher.get(llms, max_bytes=500_000)
            text = lr.body.decode("utf-8", errors="replace") if lr.status == 200 and "html" not in lr.content_type else ""
            from .aeo import validate_llms_txt
            stats["llms_txt"] = {"url": llms, "status": lr.status, "content_type": lr.content_type, "error": lr.error,
                                 "fetched_at": now_iso(), "check": validate_llms_txt(text) if text else None}
        probe = f"{origin}/{NOT_FOUND_PROBE_PATH}{uuid.uuid4().hex[:12]}/"
        if rb.can_fetch(token, probe) and permitted(probe):
            nf = fetcher.get(probe, body_for=lambda _: False)
            stats["not_found_probe"] = {"url": probe, "status": nf.status, "location": nf.location, "error": nf.error,
                                        "fetched_at": now_iso()}
        run.stats = stats
        db.commit()
    else:
        rb = robots_from_record(run.robots)

    delay = max(cfg.get("delay", s.crawl_delay_s), min(rb.crawl_delay(token) or 0, s.crawl_max_delay_s))
    fetcher.set_delay(delay)
    max_pages, max_depth = cfg["max_pages"], cfg.get("max_depth", 10)

    done: set[str] = set()
    queued: set[str] = set()
    link_q: deque = deque()
    sitemap_q: deque = deque()
    discovery_sources: dict[str, set[str]] = {}

    def push(u: str, depth: int | None, source: str, q: deque) -> None:
        if in_scope(u):
            discovery_sources.setdefault(u, set()).add(source)
        if u not in done and u not in queued and in_scope(u):
            queued.add(u)
            q.append((u, depth, source))

    rows = db.execute(select(Page.url, Page.depth, Page.data, Page.location).where(Page.run_id == run.id)).all()
    done.update(r.url for r in rows)
    push(start, 0, "seed", link_q)
    for r in rows:  # rebuild the frontier of a resumed run from stored outlinks
        for link in (r.data or {}).get("links", []):
            push(link["url"], None if r.depth is None else r.depth + 1, "link", link_q)
        if r.location:
            push(r.location, r.depth, "redirect", link_q)
    for u in run.sitemaps.get("urls", {}):
        push(u, None, "sitemap", sitemap_q)
    for seed in cfg.get("seed_urls", [])[:1000]:
        if u := normalize_url(seed.get("url", "")):
            push(u, None, seed.get("source", "connected"), sitemap_q)

    fetched = sum(1 for _ in rows)
    rendered_count = sum(1 for r in rows if (r.data or {}).get("rendered"))
    image_cache = {i["src"]: i["transfer"] for row in rows for i in (row.data or {}).get("images", [])
                   if i.get("transfer", {}).get("state") in {"measured", "unavailable"}}
    image_count = len(image_cache)
    failures = skipped_depth = 0
    stopped = None
    while link_q or sitemap_q:
        if fetched >= max_pages:
            break
        if reason := should_stop():
            if reason.startswith("shutdown"):
                raise Interrupted(reason)
            stopped = reason
            break
        url, depth, source = (link_q or sitemap_q).popleft()  # `queued` keeps every URL ever enqueued
        if depth is not None and depth > max_depth:
            skipped_depth += 1
            continue
        page = Page(tenant_id=run.tenant_id, run_id=run.id, url=url, depth=depth,
                    sources=sorted(discovery_sources.get(url, {source})))
        fetched += 1  # All recorded URLs count towards the crawl budget, including blocked URLs.
        if not permitted(url):
            page.fetch_state, page.data = "blocked_policy", {"reason": "Workspace excluded path"}
        elif not rb.can_fetch(token, url):
            page.fetch_state = "blocked_robots"
        else:
            r = fetch_with_retry(fetcher, url, sleep)
            page.status_code, page.elapsed_ms, page.error = r.status, r.elapsed_ms, r.error
            page.content_type = r.content_type or None
            page.headers = {k: v[:1000] for k, v in r.headers.items() if k in (
                "content-type", "location", "x-robots-tag", "link", "last-modified", "cache-control",
                "strict-transport-security", "content-length", "retry-after")}
            if r.error:
                page.fetch_state = "blocked_unsafe" if r.blocked else "failed"
            else:
                page.fetch_state = "fetched"
            failures = failures + 1 if (r.error and not r.blocked) or (r.status or 0) >= 500 else 0
            if r.status and 300 <= r.status < 400 and r.location:
                page.location = normalize_url(r.location, url)
                if page.location:
                    push(page.location, depth, "redirect", link_q)
            if r.status == 200 and r.is_html and r.body:
                data = parse.extract(r.body, url, r.headers, r.charset)
                data["truncated"] = r.truncated
                data["elapsed_ms"] = r.elapsed_ms
                if cfg.get("audit_images"):
                    from .assets import inspect_images
                    image_count += inspect_images(data, fetcher, cache=image_cache, allowed=permitted, robots=rb, token=token,
                                                  remaining=max(0, 10 - image_count), sleep=sleep, delay=0)
                if cfg.get("render_mode") == "javascript" and rendered_count < s.render_max_pages:
                    from .rendering import render_page
                    data["rendered"] = render_page(url, r.body, fetcher, rb, allowed=permitted)
                    rendered_count += 1
                page.data = data
                page.html_gz = gzip.compress(r.body)
                for link in data.get("links", []):
                    push(link["url"], None if depth is None else depth + 1, "link", link_q)
        db.add(page)
        db.commit()
        done.add(url)
        heartbeat()
        if failures >= CIRCUIT_BREAKER_FAILURES:
            stopped = f"circuit breaker: {failures} consecutive failures"
            break

    for page in db.scalars(select(Page).where(Page.run_id == run.id)):
        page.sources = sorted(set(page.sources) | discovery_sources.get(page.url, set()))
    stats = dict(run.stats)
    stats.update(not_crawled=len(link_q) + len(sitemap_q), limit_reached=fetched >= max_pages and bool(link_q or sitemap_q),
                 skipped_depth=skipped_depth, effective_delay_s=delay, stopped_reason=stopped, rendered_pages=rendered_count,
                 image_assets_sampled=image_count)
    run.stats = stats
    db.commit()
    return "partial" if stopped else "completed"
