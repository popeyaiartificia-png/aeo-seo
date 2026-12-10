"""Bounded optional browser rendering, with requests mediated by the SSRF-safe fetcher.

No cookies, uploads, POST requests, downloads, service workers or direct WebSockets.
For production, also isolate the renderer at the operating-system egress boundary.
"""
from __future__ import annotations

import time
from urllib.parse import urlsplit

from . import parse
from .config import get_settings
from .net import normalize_url


def render_page(url: str, body: bytes, fetcher, robots, *, allowed=lambda _: True) -> dict:
    settings = get_settings()
    if not settings.render_enabled:
        return {"state": "unavailable", "reason": "Browser rendering is disabled by the operator"}
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"state": "unavailable", "reason": "Install the render extra and Chromium to enable browser rendering"}
    started = time.monotonic()
    requests = []
    host = urlsplit(url).hostname
    deadline = started + settings.render_timeout_ms / 1000
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, chromium_sandbox=True)
            try:
                context = browser.new_context(service_workers="block", accept_downloads=False)
                context.route_web_socket("**/*", lambda ws: ws.close())

                def route_request(route):
                    request = route.request
                    target = normalize_url(request.url)
                    if (not target or not allowed(target) or urlsplit(target).hostname != host or request.method != "GET"
                            or len(requests) >= 50 or time.monotonic() >= deadline
                            or not robots.can_fetch(settings.robots_token, target)):
                        route.abort()
                        return
                    requests.append(target)
                    if target == url:
                        route.fulfill(status=200, content_type="text/html", body=body)
                        return
                    response = fetcher.get(target, max_bytes=1_000_000)
                    if response.error or response.truncated or not response.status or 300 <= response.status < 400:
                        route.abort()
                        return
                    route.fulfill(status=response.status, content_type=response.content_type or "text/plain", body=response.body)

                context.route("**/*", route_request)
                page = context.new_page()
                page.set_default_timeout(settings.render_timeout_ms)
                page.goto(url, wait_until="domcontentloaded", timeout=settings.render_timeout_ms)
                page.wait_for_timeout(min(500, settings.render_timeout_ms))
                rendered = page.content().encode("utf-8")
                if len(rendered) > settings.crawl_max_bytes:
                    return {"state": "failed", "reason": "Rendered document exceeded the evidence size limit"}
                raw_data = parse.extract(body, url, {})
                data = parse.extract(rendered, url, {})
                fields = ("title", "meta_description", "h1", "word_count", "links", "jsonld_types", "canonicals", "noindex")
                return {"state": "completed", "data": data, "method": "Chromium raw-versus-rendered comparison",
                        "differences": {k: {"raw": raw_data.get(k), "rendered": data.get(k)} for k in fields
                                        if raw_data.get(k) != data.get(k)},
                        "requests": len(requests), "elapsed_ms": int((time.monotonic() - started) * 1000),
                        "limitations": "Same-host GET resources only; third-party resources and redirects are blocked."}
            finally:
                browser.close()
    except Exception as exc:
        return {"state": "failed", "reason": type(exc).__name__,
                "detail": "Rendering did not complete; raw HTML remains the audit evidence"}
