"""Real browser checks with every application request routed into TestClient.

Chromium is the required local/CI browser; Firefox and WebKit run when installed.
Computed sRGB contrast, labels, focus, keyboard navigation and layout are checked
in light/dark modes at two viewports. This is not a complete WCAG or screen-reader audit.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "browser"


@pytest.fixture(params=["chromium", "firefox", "webkit"])
def browser_runtime(monkeypatch, request):
    playwright = pytest.importorskip("playwright.sync_api", reason="Install the optional render extra to run real browser checks")
    local_browsers = ROOT / "tmp" / "browsers"
    if local_browsers.is_dir():
        monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(local_browsers))
    with playwright.sync_playwright() as pw:
        try:
            options = {"chromium_sandbox": True} if request.param == "chromium" else {}
            browser = getattr(pw, request.param).launch(headless=True, **options)
        except playwright.Error as exc:
            if "Executable doesn't exist" in str(exc):
                pytest.skip(f"{request.param} is not installed; run playwright install {request.param} for browser acceptance")
            raise
        try:
            yield browser
        finally:
            browser.close()


def contrast_report(page):
    """Measure computed author colors, including alpha/color-mix and placeholders.

    W3C WCAG 2.2 Understanding 1.4.3 and 1.4.11: normal text 4.5:1,
    large text 3:1, authored input boundaries and focus indication 3:1.
    Native checkbox/radio interiors, disabled controls, images, and non-solid
    backgrounds are outside this focused check; gradients explicitly fail review.
    """
    return page.evaluate("""() => {
        const canvas = document.createElement('canvas'); canvas.width = canvas.height = 1;
        const ctx = canvas.getContext('2d', {willReadFrequently: true});
        function rgba(css) {
            ctx.clearRect(0, 0, 1, 1); ctx.fillStyle = css; ctx.fillRect(0, 0, 1, 1);
            const p = Array.from(ctx.getImageData(0, 0, 1, 1).data); p[3] /= 255; return p;
        }
        function over(fg, bg) { return [0, 1, 2].map(i => fg[i] * fg[3] + bg[i] * (1 - fg[3])).concat(1); }
        function background(el) {
            if (!el) return [255, 255, 255, 1];
            return over(rgba(getComputedStyle(el).backgroundColor), background(el.parentElement));
        }
        function luminance(rgb) {
            const c = rgb.slice(0, 3).map(x => x / 255).map(x => x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4);
            return .2126 * c[0] + .7152 * c[1] + .0722 * c[2];
        }
        function ratio(a, b) { const x = luminance(a), y = luminance(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); }
        const checks = [], unsupported = [];
        function record(el, kind, fg, bg, minimum) {
            checks.push({element: el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.name ? '[name=' + el.name + ']' : ''),
                sample: String(el.innerText || el.value || el.placeholder || '').trim().slice(0, 70), kind,
                ratio: ratio(over(fg, bg), bg), minimum});
        }
        for (const el of document.querySelectorAll('body *')) {
            const s = getComputedStyle(el), box = el.getBoundingClientRect();
            if (!box.width || !box.height || s.visibility !== 'visible' || el.closest('[disabled], [hidden]') ||
                ['SCRIPT', 'STYLE', 'OPTION'].includes(el.tagName)) continue;
            const hasText = Array.from(el.childNodes).some(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim());
            const field = el.matches('input:not([type=hidden]):not([type=checkbox]):not([type=radio]), select, textarea');
            // Meter internals are native browser controls, not authored color surfaces.
            if (s.backgroundImage !== 'none' && el.tagName !== 'METER') unsupported.push(el.tagName + ': non-solid background');
            const bg = background(el), size = parseFloat(s.fontSize), bold = parseInt(s.fontWeight) >= 700;
            if (hasText || field) record(el, 'text', rgba(s.color), bg, size >= 24 || (bold && size >= 18.6667) ? 3 : 4.5);
            if (el.placeholder && !el.value) {
                const ps = getComputedStyle(el, '::placeholder'), fg = rgba(ps.color);
                fg[3] *= parseFloat(ps.opacity); record(el, 'placeholder', fg, bg, 4.5);
            }
            if (field) record(el, 'control_boundary', rgba(s.borderTopColor), background(el.parentElement), 3);
            if (el.matches(':focus-visible')) {
                if (s.outlineStyle === 'none' || parseFloat(s.outlineWidth) < 2) unsupported.push(el.tagName + ': missing focus outline');
                else record(el, 'focus_indicator', rgba(s.outlineColor), background(el.parentElement), 3);
            }
        }
        return {checks: checks.length, kinds: [...new Set(checks.map(c => c.kind))],
            minimum_text_ratio: Math.min(...checks.filter(c => c.kind === 'text').map(c => c.ratio)),
            minimum_control_ratio: Math.min(...checks.filter(c => c.kind === 'control_boundary').map(c => c.ratio)),
            failures: checks.filter(c => c.ratio < c.minimum), unsupported};
    }""")


def check_keyboard(page):
    """Exercise the skip link, forward/backward tab order and visible focus."""
    webkit = page.context.browser.browser_type.name == "webkit"
    limited = webkit and sys.platform == "win32"
    # Option/Alt+Tab includes links in macOS WebKit (maintainer guidance below).
    # Windows WebKit 27.2 omits links with both keys, reproduced in a static fixture.
    # Record that platform limitation; do not claim a passed initial skip-link Tab.
    # https://github.com/microsoft/playwright/issues/5609
    tab = "Alt+Tab" if webkit and sys.platform == "darwin" else "Tab"
    skip = page.get_by_role("link", name="Skip to content", exact=True)
    if limited:
        skip.focus()
    else:
        page.keyboard.press(tab)
    assert skip.evaluate("el => el === document.activeElement")
    assert skip.bounding_box()["x"] >= 0
    page.keyboard.press("Enter")
    assert urlsplit(page.url).fragment == "main"
    visited = []
    for _ in range(1 if limited else 8):
        page.keyboard.press(tab)
        current = page.evaluate("""() => {
            const el = document.activeElement, s = getComputedStyle(el);
            return {main: !!el.closest('main'), visible: el.matches(':focus-visible'),
                outline: s.outlineStyle, width: parseFloat(s.outlineWidth),
                key: Array.from(document.querySelectorAll('*')).indexOf(el)};
        }""")
        assert current["main"] and current["visible"] and current["outline"] != "none" and current["width"] >= 2, current
        assert current["key"] not in visited, "Keyboard focus cycled before leaving the first controls"
        visited.append(current["key"])
        report = contrast_report(page)
        assert not report["failures"] and not report["unsupported"], report
    if not limited:
        page.keyboard.press("Shift+" + tab)
        assert page.evaluate("Array.from(document.querySelectorAll('*')).indexOf(document.activeElement)") == visited[-2]
    return {"skip_link_activation": "passed", "initial_skip_link_tab": "not_available_in_windows_webkit_defaults" if limited else "passed",
            "forward_tabs": len(visited), "reverse_tab": "not_assessed" if limited else "passed", "focus_visible": "passed", "key": tab}


def test_chromium_desktop_mobile_labels_skip_link_and_layout(browser_runtime, client, db, make_user, login):
    from sve import execution, intelligence, tenancy

    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://acme.example", name="Acme fixture website", authorized=True)
    intelligence.save_brand(db, ctx, site.id, {"audience": "Local buyers", "voice": {"notes": "Clear and factual"},
        "prohibited_claims": ["Guaranteed rankings"], "facts": [{"key": "company_name", "value": "Acme fixture company",
        "source": {"url": "https://acme.example/about", "excerpt": "Acme fixture company is a synthetic test business.",
                   "observed_at": "2026-10-01T10:00:00+00:00", "method": "synthetic_test_fixture"}}]})
    execution.save_lead_policy(db, ctx, {"capture_enabled": True, "permitted_sources": ["website_form"],
        "purpose": "Requested synthetic website audit", "privacy_notice_url": "https://acme.example/privacy",
        "jurisdiction_policy": "Synthetic fixture; no real contact collection", "sender_identity": "reviews@acme.example"})
    execution.capture_lead(db, tenant.id, {"email": "synthetic@customer.example", "name": "Synthetic audit request",
        "company": "Example customer", "website": "https://customer.example", "goal": "Understand the sample audit",
        "source": "website_form", "source_url": "https://acme.example/audit", "consent": True,
        "notice_version": "fixture-v1", "contact_opt_in": False, "audit_authorized": True}, ip="127.0.0.1")
    execution.set_notification_preferences(db, ctx, email_enabled=False, events=["task_assigned", "weekly_digest"], digest="weekly")
    execution.meter_usage(db, tenant.id, "model_calls", 2, source="synthetic_fixture", key="browser-fixture", cost_usd=0.02)
    db.commit()
    login()
    OUT.mkdir(parents=True, exist_ok=True)
    rejected, observations = [], []
    targets = [("studio", f"/t/{tenant.id}/studio?site_id={site.id}", "Research & content studio"),
               ("measurements", f"/t/{tenant.id}/measurements?site_id={site.id}", "Connections, visibility and outcomes"),
               ("delivery", f"/t/{tenant.id}/workflows", "Change approvals"),
               ("leads", f"/t/{tenant.id}/workflows?area=leads", "Lead workspace"),
               ("progress", f"/t/{tenant.id}/workflows?area=progress", "Progress & usage")]

    def route_local(route):
        request = route.request
        parsed = urlsplit(request.url)
        if parsed.hostname != "testserver" or parsed.scheme != "http":
            rejected.append(request.url)
            route.abort()
            return
        # TestClient owns its authenticated cookie jar; Chromium never contacts a socket.
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        response = client.request(request.method, path, content=request.post_data_buffer,
                                  headers={k: v for k, v in request.headers.items() if k in {"accept", "content-type"}},
                                  follow_redirects=False)
        headers = {k: v for k, v in response.headers.items() if k.lower() not in {"content-length", "content-encoding"}}
        route.fulfill(status=response.status_code, headers=headers, body=response.content)

    for viewport, mode in ((v, m) for v in ({"width": 1440, "height": 1000}, {"width": 390, "height": 844})
                           for m in ("light", "dark")):
        size_name = "desktop" if viewport["width"] > 1000 else "mobile"
        context = browser_runtime.new_context(viewport=viewport, service_workers="block", accept_downloads=False,
                                              color_scheme=mode, reduced_motion="reduce")
        context.route("**/*", route_local)
        context.route_web_socket("**/*", lambda ws: ws.close())
        page = context.new_page()
        try:
            for name, path, heading in targets:
                response = page.goto("http://testserver" + path, wait_until="networkidle")
                assert response and response.status == 200
                assert page.get_by_role("heading", name=heading, exact=True).is_visible()
                assert page.locator("html").get_attribute("lang") == "en"
                assert page.locator("main").count() == 1
                assert page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches") == (mode == "dark")
                prefix = f"{browser_runtime.browser_type.name}-{name}-{size_name}-{mode}"
                # Capture the actual initial view before keyboard checks scroll and disclosures expand.
                page.screenshot(path=str(OUT / f"{prefix}-viewport.png"), full_page=False)
                keyboard = check_keyboard(page)
                # Include forms normally behind disclosure controls in color/label/layout checks.
                page.locator("main details").evaluate_all("els => els.forEach(el => el.open = true)")
                unlabelled = page.locator("input:not([type=hidden]), select, textarea").evaluate_all("""els => els
                    .filter(el => !el.disabled && !el.getAttribute('aria-label') && !el.getAttribute('aria-labelledby')
                        && !Array.from(el.labels || []).some(label => label.textContent.trim()))
                    .map(el => ({tag: el.tagName, name: el.name, type: el.type}))""")
                assert unlabelled == [], f"{name}/{size_name}: unlabelled form controls {unlabelled}"
                unnamed_buttons = page.get_by_role("button").evaluate_all("""els => els.filter(el =>
                    !el.textContent.trim() && !el.getAttribute('aria-label') && !el.value).map(el => el.outerHTML)""")
                assert unnamed_buttons == []
                contrast = contrast_report(page)
                assert contrast["checks"] > 10 and not contrast["failures"] and not contrast["unsupported"], (name, mode, contrast)
                dimensions = page.evaluate("""() => ({viewport: innerWidth, document: document.documentElement.scrollWidth,
                    body: document.body.scrollWidth})""")
                page.screenshot(path=str(OUT / f"{prefix}.png"), full_page=True)
                assert max(dimensions["document"], dimensions["body"]) <= dimensions["viewport"] + 1, (name, dimensions)
                observations.append({"page": name, "viewport": viewport, "color_scheme": mode, "unlabelled_controls": unlabelled,
                    "keyboard": keyboard, "contrast": contrast, "horizontal_page_overflow": False,
                    "checked_controls": page.locator("input:not([type=hidden]), select, textarea").count(),
                    "screenshot": f"output/browser/{prefix}.png", "dimensions": dimensions})
        finally:
            context.close()
    assert rejected == [], f"Application attempted external browser requests: {rejected}"
    from sve.auth import utcnow

    output_name = "checks.json" if browser_runtime.browser_type.name == "chromium" else f"checks-{browser_runtime.browser_type.name}.json"
    (OUT / output_name).write_text(json.dumps({"observed_at": utcnow().isoformat(), "browser": browser_runtime.version,
        "engine": browser_runtime.browser_type.name,
        "transport": "All HTTP requests fulfilled by local FastAPI TestClient; no external websites",
        "checks": observations, "limitations": "Measured engine only; five fixture workspaces, two viewport widths, light/dark modes. "
        "Native control internals and screen readers require human/device review. Not a full accessibility audit."
        }, indent=2), encoding="utf-8")


def test_website_setup_navigation_and_native_controls(browser_runtime, client, db, make_user, login):
    """Exercise the redesigned setup with real form posts and no application JavaScript."""
    from sqlalchemy import select

    from sve.models import Site

    _, tenant = make_user()
    tenant.plan = "pro"
    db.commit()
    login()
    OUT.mkdir(parents=True, exist_ok=True)
    rejected = []
    followed_redirects = []

    def route_local(route):
        request = route.request
        parsed = urlsplit(request.url)
        if parsed.hostname != "testserver" or parsed.scheme != "http":
            rejected.append(request.url)
            route.abort()
            return
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        response = client.request(request.method, path, content=request.post_data_buffer,
                                  headers={k: v for k, v in request.headers.items() if k in {"accept", "content-type"}},
                                  follow_redirects=False)
        if request.method == "POST":
            assert response.status_code == 303, response.status_code
        if response.status_code == 303:
            # The TestClient transport follows the validated redirect. This tests native
            # form submission and persisted values, not browser handling of a mocked 303
            # (unsupported by WebKit). The canonical URL is opened explicitly below.
            location = response.headers["location"]
            assert location.startswith(f"/t/{tenant.id}/sites/")
            followed_redirects.append(location)
            response = client.get(location)
        headers = {k: v for k, v in response.headers.items() if k.lower() not in {"content-length", "content-encoding"}}
        route.fulfill(status=response.status_code, headers=headers, body=response.content)

    for width, mode in ((1440, "light"), (390, "dark")):
        context = browser_runtime.new_context(viewport={"width": width, "height": 960}, color_scheme=mode,
                                              service_workers="block", reduced_motion="reduce")
        context.route("**/*", route_local)
        page = context.new_page()
        prefix = f"{browser_runtime.browser_type.name}-setup-{width}-{mode}"
        try:
            page.goto(f"http://testserver/t/{tenant.id}", wait_until="networkidle")
            heading = "Start with one website" if width == 1440 else "Your websites"
            assert page.get_by_role("heading", name=heading, exact=True).is_visible()
            assert page.locator('.sections a[aria-current="page"]').inner_text().startswith("Overview")
            page.screenshot(path=str(OUT / f"{prefix}-portfolio.png"), full_page=True)
            account = page.locator(".account-menu > summary")
            account.focus()
            page.keyboard.press("Enter")
            assert page.get_by_role("link", name="Account & security", exact=True).is_visible()
            assert page.locator(".account-menu").evaluate("el => el.open")
            report = contrast_report(page)
            assert not report["failures"] and not report["unsupported"], report
            page.keyboard.press("Enter")
            assert not page.locator(".account-menu").evaluate("el => el.open")
            page.get_by_role("link", name="Add website", exact=True).click()
            assert page.locator('select[name="business_model"]').input_value() == "other"
            assert page.locator('select[name="cms"]').input_value() == "unknown"
            page.screenshot(path=str(OUT / f"{prefix}-form.png"), full_page=True)
            # Optional details stay operable with keyboard and preserve custom market codes.
            page.get_by_text("Markets, languages and competitors (optional)", exact=True).focus()
            page.keyboard.press("Enter")
            page.locator('input[name="markets"]').fill("IN, GB")
            page.locator('input[name="languages"]').fill("en, hi")
            page.locator('input[name="url"]').fill(f"https://tiles-{width}.example")
            page.locator('input[name="name"]').fill(f"Tile catalogue {width}")
            page.locator('input[name="business_name"]').fill("Example Tiles")
            page.locator('select[name="business_model"]').select_option("other")
            page.locator('select[name="cms"]').select_option("unknown")
            report = contrast_report(page)
            assert not report["failures"] and not report["unsupported"], report
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            # An unchecked permission box prevents a native submit; a valid consent can continue.
            assert not page.locator('input[name="authorized"]').evaluate("el => el.checkValidity()")
            page.locator('input[name="authorized"]').check()
            page.get_by_role("button", name="Add website and continue", exact=True).click()
            page.get_by_role("heading", name=f"Tile catalogue {width}", exact=True).wait_for(state="visible")
            page.goto("http://testserver" + followed_redirects[-1], wait_until="networkidle")
            assert page.url == "http://testserver" + followed_redirects[-1]
            assert page.get_by_role("heading", name=f"Tile catalogue {width}", exact=True).is_visible()
            assert page.get_by_role("button", name="Run website audit", exact=True).is_visible()
            page.screenshot(path=str(OUT / f"{prefix}-website.png"), full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            db.expire_all()
            site = db.scalar(select(Site).where(Site.domain == f"tiles-{width}.example"))
            assert site and site.profile["business_model"] == "other" and site.profile["cms"] == "unknown"
            assert site.profile["markets"] == ["IN", "GB"] and site.profile["languages"] == ["en", "hi"]
        finally:
            context.close()
    assert not rejected


def test_theme_text_placeholder_status_button_and_control_contrast(browser_runtime, client):
    """Exercise color variants even when a workspace has no matching error/rollback state."""
    html = """<!doctype html><html lang="en"><head><link rel="stylesheet" href="http://testserver/static/app.css"></head>
        <body><main><section class="card"><h1>Theme contrast fixture</h1><p>Normal text <a href="#fields">A link</a></p>
        <p class="muted">Secondary explanation</p><p class="notice">Notice <a href="#fields">Notice action</a></p>
        <p class="error">Error explanation</p><p class="error-text">Error text</p><p class="ok">Successful state</p>
        <span class="sev sev-critical">Critical</span><span class="sev sev-high">High</span>
        <span class="sev sev-medium">Medium</span><span class="sev sev-low">Low</span><span class="sev sev-info">Info</span>
        <p><button>Primary</button><button class="secondary">Secondary</button><button class="danger">Delete</button>
        <button class="link danger">Danger link</button></p><fieldset id="fields"><legend>Fields</legend>
        <label>Name<input placeholder="Example name"></label><label>Notes<textarea placeholder="Example notes"></textarea></label>
        <label>Choice<select><option>Selected value</option></select></label></fieldset></section></main></body></html>"""
    observations = []
    for mode in ("light", "dark"):
        context = browser_runtime.new_context(viewport={"width": 390, "height": 844}, color_scheme=mode, service_workers="block")
        try:
            def route_style(route):
                assert route.request.url == "http://testserver/static/app.css"
                response = client.get("/static/app.css")
                assert response.status_code == 200
                route.fulfill(status=200, content_type="text/css", body=response.content)

            context.route("**/*", route_style)
            page = context.new_page()
            page.set_content(html, wait_until="networkidle")
            page.keyboard.press("Tab")
            report = contrast_report(page)
            assert set(report["kinds"]) == {"text", "placeholder", "control_boundary", "focus_indicator"}
            assert report["checks"] >= 30 and not report["failures"] and not report["unsupported"], (mode, report)
            observations.append({"color_scheme": mode, **report})
            # Negative control proves the probe catches a low-contrast danger-button color.
            if mode == "dark":
                page.get_by_role("button", name="Delete", exact=True).evaluate("el => el.style.color = '#aaa'")
                assert any(c["sample"] == "Delete" and c["kind"] == "text" for c in contrast_report(page)["failures"])
        finally:
            context.close()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"contrast-{browser_runtime.browser_type.name}.json").write_text(json.dumps({
        "browser": browser_runtime.version, "engine": browser_runtime.browser_type.name, "checks": observations,
        "method": "Computed sRGB relative luminance; WCAG 2.2 SC 1.4.3 and 1.4.11 thresholds",
        "sources": ["https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html",
                    "https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html"],
    }, indent=2), encoding="utf-8")


@pytest.fixture
def enabled_renderer(monkeypatch):
    pytest.importorskip("playwright.sync_api", reason="Optional render extra is not installed")
    from sve.config import get_settings

    local_browsers = ROOT / "tmp" / "browsers"
    if local_browsers.is_dir():
        monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(local_browsers))
    monkeypatch.setattr(get_settings(), "render_enabled", True)
    monkeypatch.setattr(get_settings(), "render_timeout_ms", 8000)


def test_real_renderer_compares_raw_and_inline_javascript(enabled_renderer):
    from fixtures.sites import FixtureWeb

    from sve.rendering import render_page
    from sve.robots import Robots

    body = b"""<!doctype html><html lang="en"><head><title>Raw title</title></head><body>
      <h1>Raw heading</h1><main id="app"></main><script>
      document.title = 'Rendered title'; document.querySelector('h1').textContent = 'Rendered heading';
      document.querySelector('main').textContent = 'This useful content appears only after JavaScript execution.';
      </script></body></html>"""
    web = FixtureWeb({"render.test": {}})
    fetcher = web.fetcher()
    try:
        result = render_page("https://render.test/", body, fetcher, Robots(mode="allow_all"))
    finally:
        fetcher.close()
    assert result["state"] == "completed", result
    assert result["differences"]["title"] == {"raw": "Raw title", "rendered": "Rendered title"}
    assert result["differences"]["h1"] == {"raw": ["Raw heading"], "rendered": ["Rendered heading"]}
    assert result["data"]["word_count"] > result["differences"]["word_count"]["raw"]
    assert web.requests == []  # inline JS rendered without fetching any external resource


def test_real_renderer_blocks_cross_host_and_private_resource_fetches(enabled_renderer):
    from fixtures.sites import FixtureWeb, R

    from sve.rendering import render_page
    from sve.robots import Robots

    body = b"""<!doctype html><html><head><title>Safe fixture</title></head><body><h1>Unchanged</h1>
      <script src="https://outside.test/cross-host.js"></script>
      <script src="/private-resource.js"></script><script>
      fetch('https://127.0.0.1/secret').catch(() => {});
      fetch('/write', {method:'POST',body:'must not be sent'}).catch(() => {});
      </script></body></html>"""
    injected = R(body="document.querySelector('h1').textContent = 'UNSAFE';", ctype="application/javascript")
    web = FixtureWeb({"render.test": {"/private-resource.js": injected}, "outside.test": {"/cross-host.js": injected}},
                     private={"render.test": "127.0.0.1"})
    fetcher = web.fetcher()
    attempts = []
    get = fetcher.get

    def capture(url, **kwargs):
        result = get(url, **kwargs)
        attempts.append({"url": url, "blocked": result.blocked, "error": result.error})
        return result

    fetcher.get = capture
    try:
        result = render_page("https://render.test/", body, fetcher, Robots(mode="allow_all"))
    finally:
        fetcher.close()
    assert result["state"] == "completed", result
    assert result["data"]["h1"] == ["Unchanged"]
    assert len(attempts) == 1 and attempts[0]["url"] == "https://render.test/private-resource.js"
    assert attempts[0]["blocked"] and "non-public" in attempts[0]["error"]
    assert web.requests == []  # even the fake transport sees no prohibited network request
