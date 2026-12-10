"""Policy-controlled publishing, consented leads, service delivery and billing.

Network operations use explicit connection capabilities. A timed-out write is an
uncertain result, not a retryable create. Proposal snapshots and approval digests
are persisted before a write; a recovered worker never blindly repeats it.
"""

from __future__ import annotations

import difflib
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import urlsplit, urlunsplit

import lxml.html
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import audit, auth, jobs, tenancy
from .config import get_settings
from .crawler import scope_hosts
from .db import bind_tenant
from .errors import AppError
from .execution_models import (
    BillingEvent,
    ChangeProposal,
    Delivery,
    ExecutionPolicy,
    Lead,
    LeadPolicy,
    NotificationPreference,
    ServiceNote,
    ServiceTask,
    Subscription,
    Suppression,
    UsageEvent,
)
from .models import CrawlRun, Finding, Membership, Page, Site, Tenant, User
from .net import Fetcher, normalize_url

MODES = {"read_only", "recommendation_only", "approval_required", "limited_auto"}
ACTION_RISK = {
    "create_draft": "green", "update_draft": "amber", "publish": "red", "update_published": "red",
    "schema_deploy": "red", "redirect_change": "red", "robots_change": "red", "delete_page": "red", "profile_change": "red",
    "metadata_update": "amber",
}
WP_ACTIONS = {"create_draft", "update_draft", "publish", "update_published", "schema_deploy", "metadata_update"}
WRITE_FIELDS = {"title", "content", "excerpt", "slug", "status"}
# SEO-plugin fields must be registered for REST (show_in_rest) on the site; WooCommerce exposes product meta_data natively.
SEO_META_LIMITS = {"_yoast_wpseo_title": 300, "_yoast_wpseo_metadesc": 500, "rank_math_title": 300, "rank_math_description": 500}
MEDIA_FIELDS = {"alt_text", "title", "caption"}
RESOURCE_TYPES = {"posts", "pages", "media", "products"}
TERMINAL = {"completed", "rolled_back", "cancelled", "rejected"}
TRANSITIONS = {
    "proposed": {"validating", "cancelled"},
    "validating": {"awaiting_approval", "blocked_validation", "blocked_permission", "blocked_unsupported"},
    "blocked_validation": {"validating", "cancelled"},
    "blocked_permission": {"validating", "cancelled"},
    "blocked_unsupported": {"cancelled"},
    "awaiting_approval": {"approved", "rejected", "validating", "cancelled"},
    "approved": {"queued", "validating", "cancelled"},
    "queued": {"executing", "blocked_permission", "awaiting_approval", "cancelled"},
    "executing": {"verifying", "needs_human", "rolling_back"},
    "verifying": {"completed", "rolling_back", "needs_human"},
    "completed": {"rolling_back"},
    "rolling_back": {"rolled_back", "rollback_failed"},
    "needs_human": {"rolling_back", "cancelled"},
    "rollback_failed": {"rolling_back"},
}
SERVICE_PLANS = {
    "free": {"mode": "self_service", "support": "Help centre", "response_hours": None,
             "deliverables": "Read-only audits within plan limits", "sites": 1, "max_pages": 100, "members": 2,
             "crawls_per_day": 3, "approval_scope": "Manual implementation; no included managed delivery"},
    "pro": {"mode": "self_service", "support": "Standard support", "response_hours": 48,
            "deliverables": "Audits, planning and configured approval workflows", "sites": 10, "max_pages": 2000, "members": 10,
            "crawls_per_day": 20, "approval_scope": "Independent approval for configured writes; specialist review for sensitive content"},
    "managed": {"mode": "managed", "support": "Assigned account owner", "response_hours": 24,
                "deliverables": "Agreed review cadence and implementation scope; capacity recorded per service task",
                "sites": 50, "max_pages": 10000, "members": 50, "crawls_per_day": 100,
                "approval_scope": "Assigned team reviews; customer scope and all external writes retain independent approval"},
}
OUTCOME_NOTE = "Service commitments describe deliverables and response times. Rankings, citations, traffic and revenue are not guaranteed."


def now() -> datetime:
    return datetime.now(UTC)


def _uuid(value):
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def scoped(db: Session, ctx: tenancy.Ctx, model, key, *, lock=False):
    q = select(model).where(model.id == _uuid(key), model.tenant_id == ctx.tenant.id)
    if lock:
        q = q.with_for_update()
    obj = db.scalar(q)
    if obj is None:
        raise AppError(404, "Not found")
    return obj


def _log(db, ctx, event_name, obj, **detail):
    audit.record(db, ctx.tenant.id, event_name, actor_id=ctx.user.id, object_type=obj.__tablename__,
                 object_id=getattr(obj, "id", ctx.tenant.id), detail=detail, ip=ctx.ip)


def _owner(ctx):
    if ctx.role not in {"owner", "admin"}:
        raise AppError(403, "Only workspace owners and admins can change this policy")


def _membership(db, tenant_id, user_id):
    return db.scalar(select(Membership).where(Membership.tenant_id == tenant_id, Membership.user_id == user_id)
                     .execution_options(populate_existing=True))


def _lock(db, tenant_id, key):
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"commercial:{tenant_id}:{key}"})


def policy_for(db, ctx, site_id) -> ExecutionPolicy | None:
    tenancy.get_site(db, ctx, _uuid(site_id))
    return db.scalar(select(ExecutionPolicy).where(ExecutionPolicy.tenant_id == ctx.tenant.id,
                                                  ExecutionPolicy.site_id == _uuid(site_id)))


def save_policy(db, ctx, site_id, settings: dict) -> ExecutionPolicy:
    _owner(ctx)
    site = tenancy.get_site(db, ctx, _uuid(site_id))
    allowed = {"mode", "enabled", "environment", "allowed_actions", "allowed_resource_ids", "allowed_path_prefixes",
               "max_changes_per_day", "canary_size", "window_start_hour_utc", "window_end_hour_utc", "pilot_evidence"}
    if set(settings) - allowed:
        raise AppError(422, "Unknown policy field")
    mode = settings.get("mode", "read_only")
    if mode not in MODES or settings.get("environment", "staging") not in {"staging", "production"}:
        raise AppError(422, "Invalid execution mode or environment")
    if not 1 <= settings.get("max_changes_per_day", 3) <= 100 or not 1 <= settings.get("canary_size", 1) <= 10:
        raise AppError(422, "Daily limit must be 1-100; canary size must be 1-10")
    start, end = settings.get("window_start_hour_utc", 0), settings.get("window_end_hour_utc", 24)
    if not 0 <= start < end <= 24:
        raise AppError(422, "Maintenance window must be an increasing UTC hour range within 0-24")
    actions = settings.get("allowed_actions", [])
    if set(actions) - WP_ACTIONS:
        raise AppError(422, "This adapter supports WordPress drafts, post/page updates, publishing and reviewed JSON-LD only")
    prefixes = settings.get("allowed_path_prefixes", [])
    if any(not isinstance(p, str) or not p.startswith("/") or ".." in p or "?" in p for p in prefixes):
        raise AppError(422, "Allowlisted path prefixes must be absolute URL paths")
    ids = settings.get("allowed_resource_ids", [])
    if any(not isinstance(i, int) or isinstance(i, bool) or i < 1 for i in ids):
        raise AppError(422, "Allowlisted resource IDs must be positive integers")
    if settings.get("enabled") and (not site.verified_at or not actions):
        raise AppError(422, "Enable execution only after ownership verification and explicit action allowlisting")
    if settings.get("enabled") and settings.get("environment") == "production":
        ev = settings.get("pilot_evidence", {})
        if not all(ev.get(k) for k in ("staging_verification", "rollback_drill", "approver", "approved_at")):
            raise AppError(422, "Production requires recorded staging verification, rollback drill and named approval")
    p = policy_for(db, ctx, site.id)
    if p is None:
        p = ExecutionPolicy(tenant_id=ctx.tenant.id, site_id=site.id, version=0)
        db.add(p)
    for key, value in settings.items():
        setattr(p, key, value)
    p.version += 1
    p.updated_by = ctx.user.id
    db.flush()
    _log(db, ctx, "execution.policy_changed", p, mode=p.mode, enabled=p.enabled, version=p.version)
    db.commit()
    return p


def proposal_digest(p: ChangeProposal) -> str:
    fields = {k: getattr(p, k) for k in ("tenant_id", "site_id", "connection_id", "author_id", "action", "risk",
                                       "resource_type", "resource_id", "target_url", "title", "rationale", "proposed",
                                       "before_snapshot", "policy_version", "evidence", "batch_id", "canary")}
    return hashlib.sha256(json.dumps(fields, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def transition(p: ChangeProposal, state: str, reason=""):
    if state not in TRANSITIONS.get(p.state, set()):
        raise AppError(409, f"Cannot move a change from {p.state} to {state}")
    previous, p.state = p.state, state
    p.history = [*(p.history or []), {"at": now().isoformat(), "from": previous, "to": state, "reason": reason[:1000]}]


def change_risk(action: str, profile: dict, before: dict, proposed: dict) -> str:
    if action not in ACTION_RISK:
        raise AppError(422, "Unknown change action")
    risk = ACTION_RISK[action]
    if profile.get("regulated") or before.get("status") == "publish" or proposed.get("status") == "publish":
        return "red"
    return risk


def validate_change(action: str, before: dict, proposed: dict, evidence: list) -> list[dict]:
    checks = []

    def add(name, passed, detail):
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    add("supported_action", action in WP_ACTIONS, "Only validated WordPress post/page operations are executable")
    if action == "metadata_update":
        return checks + _metadata_checks(before, proposed, evidence)
    add("supported_fields", bool(proposed) and not (set(proposed) - WRITE_FIELDS), "Allowed: title, content, excerpt, slug, status")
    add("evidence", bool(evidence) and all(isinstance(e, dict) and e.get("source") and e.get("observed_at") for e in evidence),
        "Each source record must include source and observed_at")
    status = proposed.get("status", before.get("status", "draft"))
    add("post_status", status in {"draft", "pending", "publish", "private"}, "Only draft, pending, private and publish are supported")
    add("draft_first", action not in {"create_draft", "update_draft"} or status in {"draft", "pending"},
        "Draft operations cannot publish")
    add("draft_target", action != "update_draft" or before.get("status") in {"draft", "pending"},
        "An update_draft cannot alter an already published/private post")
    add("publish_target", action != "publish" or status == "publish", "Publish action must explicitly request publish status")
    title = proposed.get("title", before.get("title", ""))
    add("title", isinstance(title, str) and 0 < len(title.strip()) <= 500, "A non-empty title up to 500 characters is required")
    html = proposed.get("content", before.get("content", ""))
    safe, detail = True, "No active, hidden, credential-bearing or index-control markup"
    if not isinstance(html, str) or len(html) > 500_000:
        safe = False
    elif html:
        try:
            doc = lxml.html.fragment_fromstring(html, create_parent="div")
            for el in doc.iter():
                is_jsonld = action == "schema_deploy" and el.tag == "script" and el.get("type") == "application/ld+json"
                if (el.tag in {"script", "iframe", "object", "embed", "form", "input", "meta", "link", "style", "base", "svg", "math"}
                        and not is_jsonld):
                    safe = False
                if is_jsonld and set(el.attrib) != {"type"}:
                    safe = False
                for key, value in el.attrib.items():
                    if key.lower().startswith("on") or key.lower() in {"srcdoc", "hidden"}:
                        safe = False
                    if key.lower() == "style" and re.search(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0", value, re.I):
                        safe = False
                    if key.lower() in {"href", "src"}:
                        u = urlsplit(value.strip())
                        if u.scheme.lower() not in {"", "https", "mailto", "tel"} or u.username or u.password:
                            safe = False
        except (ValueError, lxml.etree.ParserError):
            safe = False
    add("content_markup", safe, detail)
    add("human_content_review", action == "create_draft" or any(e.get("reviewed_by") and e.get("content_validated") for e in evidence),
        "Updates and publishing require recorded factual, brand and editorial review")
    if action == "schema_deploy":
        add("schema_only", set(proposed) == {"content"}, "Schema deployment may change JSON-LD blocks only")
        try:
            from .intelligence import validate_schema_graph

            old_visible, _ = _schema_blocks(before.get("content", ""))
            new_visible, graphs = _schema_blocks(proposed.get("content", ""))
            add("visible_content_unchanged", old_visible == new_visible, "Schema deployment preserves existing visible markup")
            errors = validate_schema_graph(graphs)
            add("schema_graph", bool(graphs) and not errors, "; ".join(errors) or "JSON-LD parses with valid supported entity IDs")
        except (ValueError, TypeError, lxml.etree.ParserError):
            add("schema_graph", False, "JSON-LD could not be parsed")
    return checks


def _metadata_checks(before: dict, proposed: dict, evidence: list) -> list[dict]:
    """Metadata-only writes: SEO plugin meta on posts/pages/products, or alt/title/caption on media. Text only, bounded length."""
    checks = []

    def add(name, passed, detail):
        checks.append({"check": name, "passed": bool(passed), "detail": detail})
    media = before.get("resource") == "media"
    allowed = MEDIA_FIELDS if media else {"meta"}
    add("supported_fields", bool(proposed) and not (set(proposed) - allowed),
        "Media: alt_text, title, caption. Posts/pages/products: registered SEO meta keys only")
    meta = proposed.get("meta", {})
    add("meta_keys", isinstance(meta, dict) and not (set(meta) - set(SEO_META_LIMITS)) and
        all(isinstance(v, str) and len(v) <= SEO_META_LIMITS[k] for k, v in meta.items()),
        f"Allowed meta keys: {', '.join(sorted(SEO_META_LIMITS))}; plain strings within length limits")
    if meta and not media and before.get("resource") != "products":
        add("meta_exposed", all(k in before.get("meta", {}) for k in meta),
            "The SEO plugin field must be readable through REST (registered with show_in_rest) so it can be verified and rolled back")
    texts = [v for k, v in proposed.items() if k != "meta"] + list(meta.values())
    add("plain_text", all(isinstance(v, str) and len(v) <= 1000 and "<" not in v and ">" not in v for v in texts),
        "Metadata values are plain text without markup (max 1,000 characters)")
    add("human_content_review", any(e.get("reviewed_by") and e.get("content_validated") for e in evidence),
        "Template output requires a recorded reviewer approval of the rule preview")
    return checks


def matches(observed: dict, expected: dict) -> bool:
    """Read-back comparison; meta is compared key by key because snapshots carry other registered keys too."""
    for k, v in expected.items():
        if k == "meta":
            if any((observed.get("meta") or {}).get(mk) != mv for mk, mv in v.items()):
                return False
        elif observed.get(k) != v:
            return False
    return True


def _schema_blocks(content):
    doc = lxml.html.fragment_fromstring(content or "", create_parent="div")
    graphs = []
    for block in doc.xpath('.//script[@type="application/ld+json"]'):
        graphs.append(json.loads(block.text or ""))
        block.drop_tree()
    visible = re.sub(r"\s+", " ", lxml.html.tostring(doc, encoding="unicode")).strip()
    return visible, graphs


def _schema_approval_checks(db, ctx, p, before):
    if p.action != "schema_deploy":
        return []
    from .intelligence import generate_schema
    from .intelligence_models import BrandKnowledge, ContentAsset

    try:
        ids = {str(e["schema_asset_id"]) for e in p.evidence if e.get("schema_asset_id")}
        if len(ids) != 1:
            raise AppError(422, "Schema deployment requires one approved schema_asset_id evidence reference")
        asset = scoped(db, ctx, ContentAsset, ids.pop())
        brand = scoped(db, ctx, BrandKnowledge, asset.brand_id)
        reviewer = db.get(User, asset.reviewed_by) if asset.reviewed_by else None
        membership = _membership(db, ctx.tenant.id, asset.reviewed_by) if reviewer else None
        if (asset.site_id != p.site_id or brand.site_id != p.site_id or asset.kind != "schema"
                or asset.state not in {"approved", "scheduled"}
                or not asset.validation.get("passed") or brand.state != "approved" or not reviewer or reviewer.disabled_at
                or not membership or membership.role not in {"owner", "admin", "specialist"}):
            raise AppError(409, "Schema asset and source facts require current scoped independent approval")
        if normalize_url(asset.target_url) != normalize_url(before.get("link", "")):
            raise AppError(409, "Schema asset targets a different page")
        visible, graphs = _schema_blocks(p.proposed.get("content", ""))
        actual_text = lxml.html.fromstring(visible).text_content()
        expected = generate_schema(asset.brief["schema_kind"], asset.brief["entity_id"], asset.brief["mappings"],
                                   brand.facts, actual_text, asset.brief.get("before"))
        approved = json.loads(asset.body)
        if not expected["passed"] or expected["jsonld"] != approved or graphs != [approved]:
            raise AppError(409, "Deployment JSON-LD must exactly match the approved source-grounded asset and current visible text")
        return [{"check": "schema_source_approval", "passed": True, "detail": f"Reviewed schema asset {asset.id} version {asset.version}"}]
    except (AppError, ValueError, KeyError, TypeError) as e:
        message = e.message if isinstance(e, AppError) else "Schema evidence or JSON-LD is invalid"
        return [{"check": "schema_source_approval", "passed": False, "detail": message}]


def exact_diff(before: dict, after: dict) -> str:
    a = json.dumps({k: before.get(k) for k in sorted(after)}, ensure_ascii=False, indent=2, sort_keys=True).splitlines()
    b = json.dumps(after, ensure_ascii=False, indent=2, sort_keys=True).splitlines()
    return "\n".join(difflib.unified_diff(a, b, fromfile="before", tofile="proposed", lineterm=""))


def publication_preflight(before, proposed, base_url, *, excluded_paths=(), fetcher=None, sleep=time.sleep, clock=time.monotonic):
    """Bounded public reads of changed internal links and an already published target.

    Drafts have no public target yet. That check is explicitly deferred to postflight;
    fragment-only draft links do not require inventing a future permalink.
    """
    from . import robots
    from .parse import extract

    checks, allowed_hosts = [], scope_hosts(urlsplit(base_url).hostname or "")
    origin_url = before.get("link") or base_url

    def hrefs(content):
        doc = lxml.html.fragment_fromstring(content or "", create_parent="div")
        return {a.get("href", "").strip() for a in doc.iter("a") if a.get("href")}

    try:
        old_links = hrefs(before.get("content", "")) | hrefs(before.get("excerpt", ""))
        new_links = hrefs(proposed.get("content", before.get("content", "")))
        new_links |= hrefs(proposed.get("excerpt", before.get("excerpt", "")))
    except (ValueError, TypeError, lxml.etree.ParserError):
        return [{"check": "internal_links", "passed": False, "detail": "Link markup could not be parsed"}]
    targets = set()
    for href in new_links - old_links:
        if href.startswith("#"):
            continue
        target = normalize_url(href, origin_url)
        if target and urlsplit(target).hostname in allowed_hosts:
            if before.get("status") != "publish" and normalize_url(origin_url) == target:
                continue
            targets.add(target)
    if len(targets) > 10:
        return [{"check": "internal_links", "passed": False,
                 "detail": "Split this proposal: at most 10 new internal link targets per change"}]
    own, used, started = fetcher is None, 0, clock()
    f = fetcher or Fetcher(get_settings().user_agent, timeout=5, max_bytes=1_000_000)
    robots_cache, last_reads = {}, {}

    def bounded_get(url, delay=0, max_bytes=1_000_000):
        nonlocal used
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.hostname not in allowed_hosts or parts.username or parts.password
                or parts.port not in {None, 443}):
            raise AppError(409, "Preflight target/redirect is outside the approved HTTPS website")
        if any(parts.path == prefix.rstrip("/") or parts.path.startswith(prefix.rstrip("/") + "/") for prefix in excluded_paths):
            raise AppError(409, "Public preflight target is excluded by the website's no-go path policy")
        wait = max(0, delay - (clock() - last_reads.get(parts.hostname, -1_000_000)))
        if used >= 32 or clock() - started + wait >= 30:
            raise AppError(409, "Public preflight read budget exhausted; split or review this change")
        if wait:
            sleep(wait)
        used += 1
        response = f.get(url, max_bytes=max_bytes)
        last_reads[parts.hostname] = clock()
        return response

    def checked_get(url):
        seen = set()
        for _ in range(4):
            parts = urlsplit(url)
            origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
            if origin not in robots_cache:
                response = bounded_get(origin + "/robots.txt", max_bytes=robots.MAX_ROBOTS_BYTES)
                # Redirected/unreachable robots require manual resolution, never inferred permission.
                robots_cache[origin] = (robots.Robots(mode="disallow_all") if response.status in {301, 302, 303, 307, 308}
                                        or response.blocked or response.error or response.truncated
                                        else robots.from_status(response.status, response.body.decode("utf-8", errors="replace")))
            policy = robots_cache[origin]
            if not policy.can_fetch(get_settings().robots_token, url):
                raise AppError(409, "Public preflight is blocked by robots or unavailable crawl policy")
            delay = max(get_settings().crawl_delay_s, policy.crawl_delay(get_settings().robots_token) or 0)
            response = bounded_get(url, delay)
            if response.blocked or response.error or response.truncated:
                raise AppError(409, "Public preflight could not safely read the complete target")
            if response.status not in {301, 302, 303, 307, 308}:
                return response
            if url in seen or not response.location:
                raise AppError(409, "Public preflight found a redirect loop or missing destination")
            seen.add(url)
            url = normalize_url(response.location, url)
            if not url:
                raise AppError(409, "Public preflight found an invalid redirect destination")
        raise AppError(409, "Public preflight redirect limit exceeded")

    try:
        if before.get("status") == "publish":
            try:
                response = checked_get(origin_url)
                data = extract(response.body, response.url, response.headers, response.charset) if response.is_html else {}
                canonicals = data.get("canonicals") or [response.url]
                passed = (response.status == 200 and bool(data) and not data.get("noindex")
                          and response.url == normalize_url(origin_url) and canonicals == [normalize_url(origin_url)])
                checks.append({"check": "public_target_preflight", "passed": passed, "url": origin_url,
                               "detail": "Current published page must be 200 HTML, indexable and self-canonical without redirects"})
            except AppError as exc:
                checks.append({"check": "public_target_preflight", "passed": False, "detail": exc.message})
        else:
            checks.append({"check": "public_target_preflight", "passed": True, "deferred": True,
                           "detail": "Unpublished target: public index/canonical verification occurs after publishing"})
        for target in sorted(targets):
            try:
                response = checked_get(target)
                checks.append({"check": "new_internal_link", "passed": 200 <= (response.status or 0) < 300,
                               "url": target, "final_url": response.url, "status": response.status,
                               "detail": "New internal target checked with bounded, robots-aware public reads"})
            except AppError as exc:
                checks.append({"check": "new_internal_link", "passed": False, "url": target, "detail": exc.message})
    finally:
        if own:
            f.close()
    return checks


class WordPressAdapter:
    """WordPress wp/v2 with application-password auth and explicit capability grants."""

    def __init__(self, db, ctx, proposal, *, transport=None):
        from .integrations import AdapterHTTP, connection_secrets, get_connection, require_connection

        self.connection = get_connection(db, ctx, proposal.connection_id, provider="wordpress", site_id=proposal.site_id)
        db.refresh(self.connection)
        require_connection(self.connection, required_scopes=(f"{proposal.resource_type}.read", f"{proposal.resource_type}.write"))
        self.db, self.ctx, self.proposal = db, ctx, proposal
        self.credential_fingerprint = hashlib.sha256((self.connection.credentials_enc or "").encode()).hexdigest()
        creds = connection_secrets(self.connection)
        self.base = self.connection.config.get("base_url", "").rstrip("/")
        site = tenancy.get_site(db, ctx, proposal.site_id)
        self.site = site
        if urlsplit(self.base).scheme != "https" or urlsplit(self.base).hostname not in scope_hosts(site.domain):
            raise AppError(422, "WordPress connection must use HTTPS on the verified site")
        self.auth = (creds.get("username", ""), creds.get("application_password", ""))
        if not all(self.auth):
            raise AppError(409, "WordPress application-password credentials are missing")
        self.resource = proposal.resource_type
        self.http = transport or AdapterHTTP()

    def close(self):
        self.http.close()

    def _json(self, method, suffix="", **kw):
        api = "wc/v3/products" if self.resource == "products" else f"wp/v2/{self.resource}"
        response = self.http.request(method, f"{self.base}/wp-json/{api}{suffix}", auth=self.auth, **kw)
        if response.status_code >= 400:
            raise AppError(502, f"WordPress returned HTTP {response.status_code}; no success was recorded")
        return response.json()

    def snapshot(self, data):
        if self.resource == "products":  # WooCommerce: normalise to the shared field names
            meta = {m.get("key"): m.get("value") for m in data.get("meta_data", []) if m.get("key") in SEO_META_LIMITS}
            return {"id": data.get("id"), "resource": "products", "status": data.get("status"), "slug": data.get("slug"),
                    "link": data.get("permalink"), "modified_gmt": data.get("date_modified_gmt"), "title": data.get("name", ""),
                    "content": data.get("description", ""), "excerpt": data.get("short_description", ""), "meta": meta}
        result = {"id": data.get("id"), "resource": self.resource, "status": data.get("status"), "slug": data.get("slug"),
                  "link": data.get("link"), "modified_gmt": data.get("modified_gmt")}
        names = ("title", "caption") if self.resource == "media" else ("title", "content", "excerpt")
        for name in names:
            field = data.get(name, {})
            if not isinstance(field, dict) or "raw" not in field:
                raise AppError(502, "WordPress did not return editable raw content; check edit-context permissions")
            result[name] = field["raw"]
        if self.resource == "media":
            result["alt_text"] = data.get("alt_text", "")
        else:
            result["meta"] = {k: v for k, v in (data.get("meta") or {}).items() if k in SEO_META_LIMITS}
        return result

    def _to_api(self, proposed):
        if self.resource != "products":
            return proposed
        mapping = {"title": "name", "content": "description", "excerpt": "short_description"}
        body = {mapping.get(k, k): v for k, v in proposed.items() if k != "meta"}
        if "meta" in proposed:
            body["meta_data"] = [{"key": k, "value": v} for k, v in proposed["meta"].items()]
        return body

    def read(self, resource_id):
        return self.snapshot(self._json("GET", f"/{resource_id}", params={"context": "edit"}))

    def preflight(self, before, proposed):
        self.db.refresh(self.site)
        return publication_preflight(before, proposed, self.base, excluded_paths=self.site.profile.get("excluded_paths", []))

    def write(self, resource_id, proposed):
        from .integrations import require_connection

        self.db.refresh(self.connection)
        require_connection(self.connection, required_scopes=(f"{self.resource}.read", f"{self.resource}.write"))
        fingerprint = hashlib.sha256((self.connection.credentials_enc or "").encode()).hexdigest()
        if fingerprint != self.credential_fingerprint or self.connection.config.get("base_url", "").rstrip("/") != self.base:
            raise AppError(409, "Connection credentials or target changed; obtain a fresh preview")
        method = "PUT" if self.resource == "products" else "POST"
        return self.snapshot(self._json(method, f"/{resource_id}" if resource_id else "", json=self._to_api(proposed)))

    def public_check(self, expected):
        if expected.get("status") != "publish":
            return {"check": "public_page", "passed": True, "detail": "Not public; edit-context verification applies"}
        url = expected.get("link", "")
        if urlsplit(url).hostname != urlsplit(self.base).hostname:
            return {"check": "public_page", "passed": False, "detail": "Unexpected public page host"}
        f = Fetcher(get_settings().user_agent)
        try:
            r = f.get(url)
        finally:
            f.close()
        from .parse import extract

        d = extract(r.body, url, r.headers, r.charset) if r.status == 200 and r.is_html else {}
        canonical = d.get("canonicals") or [url]
        ok = r.status == 200 and bool(d) and not d.get("noindex") and canonical == [url]
        meta = (self.proposal.proposed or {}).get("meta", {}) if self.proposal.action == "metadata_update" else {}
        literal = {k: v for k, v in meta.items() if "%%" not in v and "%" not in v}  # plugin variables render differently
        desc = next((v for k, v in literal.items() if k in ("_yoast_wpseo_metadesc", "rank_math_description")), None)
        title = next((v for k, v in literal.items() if k in ("_yoast_wpseo_title", "rank_math_title")), None)
        if desc is not None:
            ok = ok and (d.get("meta_description") or "").strip() == desc.strip()
        if title is not None:
            ok = ok and (d.get("title") or "").strip() == title.strip()
        try:
            _, intended_graphs = _schema_blocks(expected.get("content", ""))
            if intended_graphs:
                from .intelligence import validate_schema_graph

                observed_graphs = d.get("jsonld", [])
                ok = ok and all(g in observed_graphs for g in intended_graphs) and not validate_schema_graph(observed_graphs)
        except (ValueError, TypeError, lxml.etree.ParserError):
            ok = False
        return {"check": "public_page", "passed": ok, "detail": "Public 200 HTML, index directives and canonical checked",
                "url": url, "status": r.status, "observed_at": now().isoformat()}


def propose_change(db, ctx, *, site_id, connection_id, action, resource_type="posts", resource_id=None,
                   title, rationale, evidence, proposed, idempotency_key, batch_id=None, canary=True, commit=True) -> ChangeProposal:
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, _uuid(site_id))
    if resource_type not in RESOURCE_TYPES or not idempotency_key.strip():
        raise AppError(422, "Resource type must be posts, pages, media or products and an idempotency key is required")
    if resource_type in {"media", "products"} and action != "metadata_update":
        raise AppError(422, "Media and product resources support metadata updates only")
    if action not in ACTION_RISK or (action != "create_draft" and not resource_id):
        raise AppError(422, "A supported action and existing resource ID are required")
    if action == "create_draft" and resource_id:
        raise AppError(422, "Creating a draft must not specify an existing resource ID")
    from .integrations import get_connection

    get_connection(db, ctx, _uuid(connection_id), provider="wordpress", site_id=site.id)
    _lock(db, ctx.tenant.id, idempotency_key)
    existing = db.scalar(select(ChangeProposal).where(ChangeProposal.tenant_id == ctx.tenant.id,
                                                       ChangeProposal.idempotency_key == idempotency_key))
    if existing:
        request_fields = {"proposed": proposed, "action": action, "site_id": site.id, "connection_id": _uuid(connection_id),
                          "resource_type": resource_type, "title": title, "rationale": rationale, "evidence": evidence,
                          "batch_id": batch_id, "canary": canary}
        if action != "create_draft":
            request_fields["resource_id"] = resource_id
        if any(getattr(existing, key) != value for key, value in request_fields.items()):
            raise AppError(409, "Idempotency key was used for different content")
        return existing
    p = ChangeProposal(tenant_id=ctx.tenant.id, site_id=site.id, connection_id=_uuid(connection_id), author_id=ctx.user.id,
                       action=action, risk=change_risk(action, site.profile, {}, proposed), resource_type=resource_type,
                       resource_id=resource_id, title=title, rationale=rationale, evidence=evidence, proposed=proposed,
                       idempotency_key=idempotency_key, batch_id=batch_id, canary=canary, state="proposed")
    db.add(p)
    db.flush()
    _log(db, ctx, "change.proposed", p, action=action, risk=p.risk)
    if commit:
        db.commit()
    return p


def preview_change(db, ctx, proposal_id, *, adapter=None) -> ChangeProposal:
    ctx.require("site.manage")
    p = scoped(db, ctx, ChangeProposal, proposal_id, lock=True)
    transition(p, "validating")
    p.last_error = None
    policy = policy_for(db, ctx, p.site_id)
    p.policy_version = policy.version if policy else None
    p.approval_digest = p.approver_id = p.approved_at = None
    if p.action not in WP_ACTIONS:
        transition(p, "blocked_unsupported", "No validated adapter for this action; specialist implementation required")
        db.commit()
        return p
    own = adapter is None
    try:
        adapter = adapter or WordPressAdapter(db, ctx, p)
        before = adapter.read(p.resource_id) if p.resource_id else {"status": "absent"}
        p.before_snapshot = before
        p.target_url = before.get("link", "")
        site = tenancy.get_site(db, ctx, p.site_id)
        p.risk = change_risk(p.action, site.profile, before, p.proposed)
        p.validations = validate_change(p.action, before, p.proposed, p.evidence)
        p.validations += _schema_approval_checks(db, ctx, p, before)
        if all(c["passed"] for c in p.validations):
            p.validations += adapter.preflight(before, p.proposed)
        p.diff = exact_diff(before, p.proposed)
        transition(p, "awaiting_approval" if all(c["passed"] for c in p.validations) else "blocked_validation")
    except Exception as e:
        from .integrations import ProviderFailure

        if not isinstance(e, (AppError, ProviderFailure)):
            raise
        p.last_error = e.message if isinstance(e, AppError) else f"Provider connection is {e.state}"
        transition(p, "blocked_permission", p.last_error)
    finally:
        if own and adapter:
            adapter.close()
    _log(db, ctx, "change.previewed", p, state=p.state, digest=proposal_digest(p))
    if p.state == "awaiting_approval":
        reviewers = db.scalars(select(Membership.user_id).join(User, User.id == Membership.user_id).where(
            Membership.tenant_id == ctx.tenant.id, Membership.role.in_(("owner", "admin", "specialist")),
            Membership.user_id != p.author_id, User.disabled_at.is_(None))).all()
        for reviewer_id in reviewers:
            notify_member(db, ctx, reviewer_id, "approval_required", f"Independent review requested: {p.title}",
                          {"proposal_id": str(p.id), "risk": p.risk}, f"approval:{p.id}:{proposal_digest(p)}")
    db.commit()
    return p


def approve_change(db, ctx, proposal_id, reason: str) -> ChangeProposal:
    ctx.require("finding.triage")
    if ctx.role not in {"owner", "admin", "specialist"}:
        raise AppError(403, "A specialist, admin or owner must approve changes")
    p = scoped(db, ctx, ChangeProposal, proposal_id, lock=True)
    if p.author_id == ctx.user.id:
        raise AppError(403, "The proposal author cannot approve their own change")
    if not reason.strip() or not p.validations or not all(c["passed"] for c in p.validations):
        raise AppError(422, "Approval needs a reason and passing independent preflight checks")
    policy = policy_for(db, ctx, p.site_id)
    if policy is None or policy.version != p.policy_version:
        raise AppError(409, "Policy changed or is missing; preview the change again")
    transition(p, "approved")
    p.approver_id, p.approval_reason, p.approved_at = ctx.user.id, reason.strip(), now()
    p.approval_digest = proposal_digest(p)
    _log(db, ctx, "change.approved", p, digest=p.approval_digest, reason=reason)
    db.commit()
    return p


def policy_errors(p, policy, *, approved, count_today=0, hour=None, site_verified=True, canary_passed=False) -> list[str]:
    errors = []
    if policy is None or not policy.enabled or policy.mode in {"read_only", "recommendation_only"}:
        return ["External execution is disabled by site policy"]
    if not site_verified:
        errors.append("Site ownership verification is required")
    if policy.version != p.policy_version:
        errors.append("Policy version changed after preview")
    if p.action not in policy.allowed_actions:
        errors.append("Action is not allowlisted")
    if p.resource_id and p.resource_id not in policy.allowed_resource_ids:
        path = urlsplit(p.target_url).path
        if not any(path == prefix.rstrip("/") or path.startswith(prefix.rstrip("/") + "/") for prefix in policy.allowed_path_prefixes):
            errors.append("Resource is outside the allowlist")
    if count_today >= policy.max_changes_per_day:
        errors.append("Daily change budget exhausted")
    h = now().hour if hour is None else hour
    if not policy.window_start_hour_utc <= h < policy.window_end_hour_utc:
        errors.append("Outside the configured maintenance window")
    if not approved and not (policy.mode == "limited_auto" and p.risk == "green" and p.action == "create_draft"):
        errors.append("An independent approval of this exact snapshot and payload is required")
    if not p.canary and not canary_passed:
        errors.append("The batch canary has not passed independent verification")
    return errors


def _gate(db, ctx, p):
    site = tenancy.get_site(db, ctx, p.site_id)
    policy = policy_for(db, ctx, p.site_id)
    db.refresh(site)
    if policy:
        db.refresh(policy)
    if change_risk(p.action, site.profile, p.before_snapshot, p.proposed) != p.risk:
        raise AppError(409, "Site sensitivity changed; fresh preview and approval are required")
    if tenancy.is_paused(db, ctx.tenant.id, p.site_id, "execute"):
        raise AppError(423, "Execution is paused")
    author = _membership(db, ctx.tenant.id, p.author_id)
    author_user = db.get(User, p.author_id)
    if author_user:
        db.refresh(author_user)
    if not author or not author_user or author_user.disabled_at or author.role not in tenancy.PERMISSIONS["site.manage"]:
        raise AppError(403, "The requester's execution permission was revoked")
    approver = _membership(db, ctx.tenant.id, p.approver_id) if p.approver_id else None
    approver_user = db.get(User, p.approver_id) if p.approver_id else None
    if approver_user:
        db.refresh(approver_user)
    approved = bool(approver and approver_user and not approver_user.disabled_at and approver.role in {"owner", "admin", "specialist"}
                    and p.approver_id != p.author_id and p.approval_digest == proposal_digest(p))
    today = now().replace(hour=0, minute=0, second=0, microsecond=0)
    count = db.scalar(select(func.count()).select_from(ChangeProposal).where(ChangeProposal.tenant_id == ctx.tenant.id,
                       ChangeProposal.site_id == p.site_id, ChangeProposal.executed_at >= today))
    canaries = db.scalar(select(func.count()).select_from(ChangeProposal).where(ChangeProposal.tenant_id == ctx.tenant.id,
                       ChangeProposal.site_id == p.site_id, ChangeProposal.batch_id == p.batch_id,
                       ChangeProposal.policy_version == p.policy_version,
                       ChangeProposal.canary.is_(True), ChangeProposal.state == "completed")) if p.batch_id else 0
    errors = policy_errors(p, policy, approved=approved, count_today=count, site_verified=bool(site.verified_at),
                           canary_passed=bool(policy and canaries >= policy.canary_size))
    if p.canary and p.batch_id and policy:
        attempted = db.scalar(select(func.count()).select_from(ChangeProposal).where(ChangeProposal.tenant_id == ctx.tenant.id,
                              ChangeProposal.site_id == p.site_id, ChangeProposal.batch_id == p.batch_id,
                              ChangeProposal.policy_version == p.policy_version,
                              ChangeProposal.canary.is_(True), ChangeProposal.executed_at.is_not(None)))
        if attempted >= policy.canary_size:
            errors.append("Canary allocation for this batch is exhausted; use a rollout proposal")
    if errors:
        raise AppError(409, "; ".join(errors))
    return policy


def queue_change(db, ctx, proposal_id):
    ctx.require("site.manage")
    p = scoped(db, ctx, ChangeProposal, proposal_id, lock=True)
    if p.state in {"queued", "executing", "verifying", "completed"}:
        return p
    _lock(db, ctx.tenant.id, f"execution:{p.site_id}")
    policy = policy_for(db, ctx, p.site_id)
    if p.state == "awaiting_approval" and policy and policy.mode == "limited_auto" and p.risk == "green":
        transition(p, "approved", "Opted-in draft-only low-risk policy")
    _gate(db, ctx, p)
    transition(p, "queued")
    jobs.enqueue(db, "execute_change", {"proposal_id": str(p.id), "site_id": str(p.site_id)}, tenant_id=ctx.tenant.id,
                 key=f"execute:{p.id}", max_attempts=3)
    _log(db, ctx, "change.queued", p)
    db.commit()
    return p


def _postchecks(adapter, p, observed):
    checks = [{"check": f"field:{k}", "passed": matches(observed, {k: v}), "detail": "Read back from edit-context endpoint"}
              for k, v in p.proposed.items()]
    checks.append(adapter.public_check(observed))
    return checks


def _pause_after_failure(db, ctx, p, message):
    # Internal stop is independent of the actor's UI pause permission.
    from .models import PauseSwitch

    db.add(PauseSwitch(scope="site", tenant_id=ctx.tenant.id, site_id=p.site_id, kind="execute", reason=message[:500]))
    _log(db, ctx, "execution.automatic_pause", p, reason=message)


def execute_change(db, ctx, proposal_id, *, adapter=None):
    p = scoped(db, ctx, ChangeProposal, proposal_id, lock=True)
    if p.state in TERMINAL:
        return p
    if p.state in {"executing", "verifying", "rolling_back"}:
        if p.state == "rolling_back":
            transition(p, "rollback_failed", "Worker recovered during rollback; reconcile remotely before retry")
        else:
            transition(p, "needs_human", "Worker recovered after a possible write; reconcile before retry")
        _pause_after_failure(db, ctx, p, "Uncertain execution after worker recovery")
        db.commit()
        return p
    if p.state != "queued":
        raise AppError(409, "Change is not queued")
    _lock(db, ctx.tenant.id, f"execution:{p.site_id}")
    try:
        _gate(db, ctx, p)
    except AppError as e:
        transition(p, "blocked_permission", e.message)
        p.last_error = e.message
        db.commit()
        return p
    own = adapter is None
    try:
        adapter = adapter or WordPressAdapter(db, ctx, p)  # re-check connection revocation and scopes at execution
        current = adapter.read(p.resource_id) if p.resource_id else {"status": "absent"}
        if current != p.before_snapshot:
            transition(p, "awaiting_approval", "Remote content changed since preview; fresh snapshot and approval required")
            p.approval_digest = None
            db.commit()
            return p
        preflight = validate_change(p.action, current, p.proposed, p.evidence) + _schema_approval_checks(db, ctx, p, current)
        if all(c["passed"] for c in preflight):
            preflight += adapter.preflight(current, p.proposed)
        p.validations = preflight
        if not all(c["passed"] for c in preflight):
            p.last_error = "Independent preflight failed: " + "; ".join(c["detail"] for c in preflight if not c["passed"])
            transition(p, "blocked_permission", p.last_error)
            db.commit()
            return p
        _gate(db, ctx, p)  # A slow preview read must not outlive a new pause, policy change or permission revocation.
        transition(p, "executing")
        p.attempts += 1
        p.executed_at = now()
        _log(db, ctx, "change.write_started", p, snapshot_digest=proposal_digest(p))
        db.commit()  # Durable uncertainty marker BEFORE the external write.
        try:
            result = adapter.write(p.resource_id, p.proposed)
        except Exception:
            transition(p, "needs_human", "Write result is uncertain; automatic repetition is forbidden")
            p.last_error = "Provider write failed or timed out. Reconcile the external object before continuing."
            _pause_after_failure(db, ctx, p, p.last_error)
            db.commit()
            return p
        p.resource_id = result["id"]
        p.after_snapshot = result
        transition(p, "verifying")
        db.commit()
        observed = adapter.read(p.resource_id)
        p.postchecks = _postchecks(adapter, p, observed)
        if all(c["passed"] for c in p.postchecks):
            transition(p, "completed")
            p.verified_at = now()
            _log(db, ctx, "change.verified", p, resource_id=p.resource_id, checks=p.postchecks)
            meter_usage(db, ctx.tenant.id, "published_changes" if observed.get("status") == "publish" else "cms_drafts", 1,
                        source=f"change:{p.id}", key=f"change:{p.id}")
            db.commit()
            try:
                tenancy.request_crawl(db, ctx.tenant, tenancy.get_site(db, ctx, p.site_id), actor=ctx.user, trigger="post_publish")
            except AppError:
                db.rollback()  # Deployment verification remains valid; follow-up crawl may hit plan limits.
            if observed.get("status") == "publish" and observed.get("link"):
                from .aeo import indexnow_notify

                indexnow_notify(db, ctx, tenancy.get_site(db, ctx, p.site_id), [observed["link"]], reason=f"change:{p.id}")
        else:
            _pause_after_failure(db, ctx, p, "Post-deployment verification failed")
            db.commit()
            _rollback(db, ctx, p, adapter, "Automatic rollback after failed postcheck")
        return p
    except Exception as e:
        from .integrations import ProviderFailure

        if p.state == "queued" and isinstance(e, (AppError, ProviderFailure)):
            p.last_error = e.message if isinstance(e, AppError) else f"Provider connection is {e.state}"
            transition(p, "blocked_permission", p.last_error)
            db.commit()
            return p
        if p.state in {"executing", "verifying"}:
            transition(p, "needs_human", "Unable to independently determine the final provider state")
            p.last_error = type(e).__name__
            _pause_after_failure(db, ctx, p, "Verification failed; manual reconciliation required")
            db.commit()
            return p
        raise
    finally:
        if own and adapter:
            adapter.close()


def _rollback(db, ctx, p, adapter, reason):
    transition(p, "rolling_back", reason)
    _log(db, ctx, "change.rollback_started", p, reason=reason)
    db.commit()
    try:
        # Newly created drafts are preserved as drafts instead of destructively deleting unknown work.
        restore = {k: p.before_snapshot[k] for k in WRITE_FIELDS if k in p.before_snapshot}
        if p.action == "metadata_update":
            restore = {k: p.before_snapshot.get(k, "") for k in p.proposed if k != "meta"}
            if "meta" in p.proposed:
                restore["meta"] = {k: (p.before_snapshot.get("meta") or {}).get(k, "") for k in p.proposed["meta"]}
        if p.before_snapshot.get("status") == "absent":
            restore = {"status": "draft"}
        adapter.write(p.resource_id, restore)
        observed = adapter.read(p.resource_id)
        if not matches(observed, restore):
            raise ValueError("Rollback readback mismatch")
        transition(p, "rolled_back", "Restored fields independently verified; new draft retained when there was no previous object")
        p.rolled_back_at = now()
        _log(db, ctx, "change.rolled_back", p, restored_fields=sorted(restore))
    except Exception as e:
        transition(p, "rollback_failed", type(e).__name__)
        p.last_error = "Rollback could not be independently verified; operator recovery required"
        _pause_after_failure(db, ctx, p, p.last_error)
    db.commit()
    return p


def rollback_change(db, ctx, proposal_id, reason, *, adapter=None):
    _owner(ctx)
    if not reason.strip():
        raise AppError(422, "A rollback reason is required")
    p = scoped(db, ctx, ChangeProposal, proposal_id, lock=True)
    own = adapter is None
    try:
        adapter = adapter or WordPressAdapter(db, ctx, p)
        current = adapter.read(p.resource_id)
        if p.state == "completed" and current != p.after_snapshot:
            raise AppError(409, "The provider object changed after deployment; rollback would overwrite newer work")
        return _rollback(db, ctx, p, adapter, reason)
    finally:
        if own and adapter:
            adapter.close()


def handle_execute_change(db, job, fetcher=None, stop=None):
    p = db.scalar(select(ChangeProposal).where(ChangeProposal.id == _uuid(job.payload["proposal_id"]),
                                               ChangeProposal.tenant_id == job.tenant_id))
    if p is None:
        raise jobs.PermanentError("Proposal is missing from this tenant")
    user = db.get(User, p.author_id)
    if user is None or user.disabled_at:
        if p.state == "queued":
            transition(p, "blocked_permission", "Requesting user is disabled or deleted")
            db.commit()
        return "cancelled"
    try:
        ctx = tenancy.context_for(db, user, job.tenant_id)
    except AppError:
        if p.state == "queued":
            transition(p, "blocked_permission", "Requesting user's workspace access was revoked")
            db.commit()
        return "cancelled"
    execute_change(db, ctx, p.id)
    return "succeeded" if p.state == "completed" else "partial"


# ---------------------------------------------------------------- consented leads and deliveries


def _lead_hash_key():
    key = os.environ.get("SVE_LEAD_HASH_KEY", "")
    if key and len(key) < 32:
        raise AppError(503, "Lead hashing requires a stable dedicated key of at least 32 characters")
    if get_settings().env == "prod" and (not key or key == get_settings().secret_key):
        raise AppError(503, "Production lead capture requires a dedicated SVE_LEAD_HASH_KEY independent of the session secret")
    return key or get_settings().secret_key


def email_hash(email: str) -> str:
    return hmac.new(_lead_hash_key().encode(), email.strip().lower().encode(), "sha256").hexdigest()


def lead_score(data: dict, *, issue_severity: str | None = None) -> tuple[float, list[dict]]:
    """Only volunteered business fields and observed issues; no demographic inference."""
    factors = [
        {"factor": "contact_complete", "points": 20 if data.get("email") and data.get("name") else 0, "max": 20},
        {"factor": "business_context", "points": 20 if data.get("company") and data.get("website") else 0, "max": 20},
        {"factor": "stated_goal", "points": 20 if len(data.get("goal", "").strip()) >= 10 else 0, "max": 20},
        {"factor": "verified_contact", "points": 20 if data.get("verified") else 0, "max": 20},
        {"factor": "observed_need", "points": {"critical": 20, "high": 15, "medium": 10, "low": 5}.get(issue_severity, 0),
         "max": 20, "source": "crawl finding" if issue_severity else "not yet observed"},
    ]
    return float(sum(f["points"] for f in factors)), factors


def save_lead_policy(db, ctx, settings: dict):
    _owner(ctx)
    p = db.get(LeadPolicy, ctx.tenant.id)
    allowed = {"capture_enabled", "permitted_sources", "purpose", "privacy_notice_url", "sender_identity",
               "jurisdiction_policy", "max_contacts_per_30_days", "retention_days", "crm_connection_id", "crm_fields"}
    if set(settings) - allowed:
        raise AppError(422, "Unknown lead policy field")
    if not 1 <= settings.get("max_contacts_per_30_days", 1) <= 4 or not 7 <= settings.get("retention_days", 90) <= 730:
        raise AppError(422, "Contact cap must be 1-4 per 30 days; retention must be 7-730 days")
    fields = settings.get("crm_fields", ["email", "name", "company", "website", "status"])
    if set(fields) - {"email", "name", "company", "website", "goal", "status", "score", "source"}:
        raise AppError(422, "CRM fields must be explicitly supported lead fields")
    effective = {key: settings.get(key, getattr(p, key, None)) for key in allowed}
    if effective.get("capture_enabled"):
        _lead_hash_key()
        if not all(effective.get(k) for k in ("permitted_sources", "purpose", "privacy_notice_url", "jurisdiction_policy")):
            raise AppError(422, "Capture needs permitted sources, purpose, privacy notice and jurisdiction review")
        if urlsplit(effective["privacy_notice_url"]).scheme != "https":
            raise AppError(422, "Privacy notice must use HTTPS")
    if settings.get("crm_connection_id"):
        from .integrations import get_connection

        get_connection(db, ctx, _uuid(settings["crm_connection_id"]), provider="webhook")
        settings = {**settings, "crm_connection_id": _uuid(settings["crm_connection_id"])}
    if p is None:
        p = LeadPolicy(tenant_id=ctx.tenant.id)
        db.add(p)
    for key, value in settings.items():
        setattr(p, key, value)
    p.approved_by, p.approved_at = ctx.user.id, now()
    _log(db, ctx, "lead.policy_changed", p, capture_enabled=p.capture_enabled, fields=fields)
    db.commit()
    return p


def _secret_box():
    import base64

    from cryptography.fernet import Fernet

    key = hashlib.sha256(b"sve-delivery:" + get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def queue_delivery(db, tenant_id, *, kind, payload, key, lead_id=None):
    _lock(db, tenant_id, f"delivery:{key}")
    old = db.scalar(select(Delivery).where(Delivery.tenant_id == tenant_id, Delivery.idempotency_key == key))
    if old:
        return old
    row = Delivery(tenant_id=tenant_id, lead_id=lead_id, kind=kind, payload=payload, idempotency_key=key)
    db.add(row)
    db.flush()
    jobs.enqueue(db, "deliver_outbox", {"delivery_id": str(row.id)}, tenant_id=tenant_id, key=f"delivery:{row.id}")
    return row


def capture_lead(db, tenant_id, data: dict, *, ip: str, honeypot="") -> dict:
    """Public form entry. Always returns the same response for duplicates/suppression."""
    response = {"status": "verification_requested", "message": "If eligible, a verification message will be sent."}
    tid = _uuid(tenant_id)
    tenant = db.get(Tenant, tid)
    if tenant is None or tenant.status != "active":
        raise AppError(404, "Not found")
    bind_tenant(db, tid)
    policy = db.get(LeadPolicy, tid)
    if not policy or not policy.capture_enabled:
        raise AppError(409, "Lead capture is not enabled")
    if honeypot:
        return response
    email = data.get("email", "").strip().lower()
    if not re.fullmatch(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}", email) or len(email) > 320:
        raise AppError(422, "Enter a valid email")
    if data.get("source") not in policy.permitted_sources:
        raise AppError(422, "This collection source has not been approved")
    if not data.get("consent") or not data.get("notice_version"):
        raise AppError(422, "Accept the displayed privacy notice and provide its version")
    website = normalize_url(data.get("website", ""))
    if not website or not tenancy._public_host(urlsplit(website).hostname or ""):
        raise AppError(422, "A public business website URL is required")
    source_url = normalize_url(data.get("source_url", ""))
    if not source_url:
        raise AppError(422, "Record the form or approved source URL")
    hashed, ip_digest = email_hash(email), email_hash(f"ip:{ip}")
    _lock(db, tid, f"capture:{ip_digest}")
    rate = db.scalar(select(func.count()).select_from(Lead).where(Lead.tenant_id == tid, Lead.ip_hash == ip_digest,
                       Lead.created_at >= now() - timedelta(hours=1)))
    if rate >= 5:
        raise AppError(429, "Too many requests from this network; try again later")
    _lock(db, tid, f"lead:{hashed}")
    if db.scalar(select(Suppression.id).where(Suppression.tenant_id == tid, Suppression.email_hash == hashed)):
        return response
    lead = db.scalar(select(Lead).where(Lead.tenant_id == tid, Lead.email_hash == hashed))
    if lead:
        return response
    token, unsubscribe = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    lead = Lead(tenant_id=tid, email=email, email_hash=hashed, name=data.get("name", "")[:200],
                company=data.get("company", "")[:200], website=website, goal=data.get("goal", "")[:2000],
                source=data["source"], source_url=source_url, collection_purpose=policy.purpose, ip_hash=ip_digest,
                consent={"at": now().isoformat(), "notice_version": data["notice_version"], "lawful_basis": "consent",
                         "contact_opt_in": bool(data.get("contact_opt_in")), "audit_authorized": bool(data.get("audit_authorized")),
                         "privacy_notice_url": policy.privacy_notice_url},
                verification_hash=auth.token_hash(token), verification_expires_at=now() + timedelta(hours=24),
                unsubscribe_hash=auth.token_hash(unsubscribe), status="pending_verification")
    lead.score, lead.score_explanation = lead_score({**data, "email": email})
    db.add(lead)
    db.flush()
    queue_delivery(db, tid, kind="lead_verification", lead_id=lead.id, key=f"verify:{lead.id}",
                   payload={"token_enc": _secret_box().encrypt(token.encode()).decode(),
                            "unsubscribe_enc": _secret_box().encrypt(unsubscribe.encode()).decode()})
    audit.record(db, tid, "lead.captured", actor_type="public", actor_id="form", object_type="lead", object_id=lead.id,
                 detail={"source": lead.source, "notice_version": data["notice_version"]})
    db.commit()
    return response


def verify_lead(db, tenant_id, token: str):
    tid = _uuid(tenant_id)
    bind_tenant(db, tid)
    lead = db.scalar(select(Lead).where(Lead.tenant_id == tid, Lead.verification_hash == auth.token_hash(token)).with_for_update())
    if lead is None or lead.verification_expires_at <= now() or lead.status != "pending_verification":
        raise AppError(400, "Verification link is invalid or expired")
    if db.scalar(select(Suppression.id).where(Suppression.tenant_id == tid, Suppression.email_hash == lead.email_hash)):
        raise AppError(400, "Verification link is invalid or expired")
    lead.verified_at, lead.verification_hash, lead.status = now(), None, "verified"
    values = {k: getattr(lead, k) for k in ("name", "email", "company", "website", "goal")}
    lead.score, lead.score_explanation = lead_score({**values, "verified": True})
    audit.record(db, tid, "lead.verified", actor_type="public", actor_id="email_link", object_type="lead", object_id=lead.id)
    db.commit()
    return {"status": "verified", "lead_id": str(lead.id)}


def suppress_lead(db, ctx, lead_id, reason="opt_out", *, purge=False):
    ctx.require("site.manage")
    lead = scoped(db, ctx, Lead, lead_id, lock=True)
    _suppress(db, lead, reason)
    _log(db, ctx, "lead.deleted" if purge else "lead.suppressed", lead, reason=reason)
    if purge:
        db.delete(lead)  # outbox FK cascade removes message/CRM payloads too
    db.commit()
    return {"status": "deleted" if purge else "suppressed", "suppression_retained": True}


def _suppress(db, lead, reason):
    _lock(db, lead.tenant_id, f"lead:{lead.email_hash}")
    if not db.scalar(select(Suppression.id).where(Suppression.tenant_id == lead.tenant_id, Suppression.email_hash == lead.email_hash)):
        db.add(Suppression(tenant_id=lead.tenant_id, email_hash=lead.email_hash, reason=reason[:200]))
    lead.status = "suppressed"
    lead.verification_hash = None
    for delivery in db.scalars(select(Delivery).where(Delivery.tenant_id == lead.tenant_id, Delivery.lead_id == lead.id,
                                                      Delivery.state.in_(("queued", "retry", "blocked_configuration")))):
        delivery.state, delivery.last_error = "cancelled", "Contact suppressed"


def unsubscribe_lead(db, tenant_id, token):
    tid = _uuid(tenant_id)
    bind_tenant(db, tid)
    lead = db.scalar(select(Lead).where(Lead.tenant_id == tid, Lead.unsubscribe_hash == auth.token_hash(token)).with_for_update())
    if lead:
        _suppress(db, lead, "self_service_unsubscribe")
        audit.record(db, tid, "lead.unsubscribed", actor_type="public", actor_id="unsubscribe_link", object_type="lead", object_id=lead.id)
        db.commit()
    return {"status": "unsubscribed"}


def lead_audit(db, ctx, lead_id):
    ctx.require("site.manage")
    lead = scoped(db, ctx, Lead, lead_id)
    if not lead.verified_at or not lead.consent.get("audit_authorized") or lead.status == "suppressed":
        raise AppError(409, "A verified contact and website audit authorization are required")
    site = tenancy.get_site(db, ctx, lead.audit_site_id) if lead.audit_site_id else None
    if site is None:
        domain = (urlsplit(lead.website).hostname or "").removeprefix("www.")
        site = db.scalar(select(Site).where(Site.tenant_id == ctx.tenant.id, Site.domain == domain))
        if site is None:
            site = tenancy.create_site(db, ctx, url=lead.website, name=lead.company or domain, authorized=True,
                                       profile={"lead_id": str(lead.id), "goals": [lead.goal]})
        lead.audit_site_id = site.id
    run = tenancy.start_crawl(db, ctx, site)
    _log(db, ctx, "lead.audit_requested", lead, run_id=str(run.id), scope="Unverified-site and plan page limits apply")
    db.commit()
    return run


def route_lead(db, ctx, lead_id, *, owner_id=None):
    ctx.require("site.manage")
    lead = scoped(db, ctx, Lead, lead_id)
    if not lead.verified_at or lead.status == "suppressed" or not lead.consent.get("contact_opt_in"):
        raise AppError(409, "CRM routing requires a verified, unsuppressed contact with contact consent")
    policy = db.get(LeadPolicy, ctx.tenant.id)
    if not policy or not policy.crm_connection_id:
        raise AppError(409, "CRM webhook is not configured")
    if owner_id:
        if not _membership(db, ctx.tenant.id, _uuid(owner_id)):
            raise AppError(422, "Lead owner must belong to this workspace")
        lead.owner_id = _uuid(owner_id)
    row = queue_delivery(db, ctx.tenant.id, kind="crm_handoff", lead_id=lead.id, key=f"crm:{lead.id}",
                         payload={"connection_id": str(policy.crm_connection_id)})
    _log(db, ctx, "lead.crm_queued", lead, delivery_id=str(row.id), fields=policy.crm_fields)
    db.commit()
    return row


def queue_outreach(db, ctx, lead_id, *, subject, body, approval_reason, idempotency_key):
    """Explicit, individually reviewed outreach; never enrolls a lead automatically."""
    _owner(ctx)
    lead = scoped(db, ctx, Lead, lead_id)
    policy = db.get(LeadPolicy, ctx.tenant.id)
    if not policy or not policy.sender_identity or not policy.jurisdiction_policy:
        raise AppError(409, "Outreach needs a sender identity and approved jurisdiction policy")
    if not lead.verified_at or not lead.consent.get("contact_opt_in") or lead.status == "suppressed":
        raise AppError(409, "Outreach needs a verified, opted-in, unsuppressed recipient")
    if not subject.strip() or "\n" in subject or "\r" in subject or not body.strip() or not approval_reason.strip():
        raise AppError(422, "Review and approve a subject, message and reason")
    _lock(db, ctx.tenant.id, f"outreach:{lead.id}")
    key = f"outreach:{lead.id}:{idempotency_key}"
    old = db.scalar(select(Delivery).where(Delivery.tenant_id == ctx.tenant.id, Delivery.idempotency_key == key))
    if old:
        return old
    count = db.scalar(select(func.count()).select_from(Delivery).where(
        Delivery.tenant_id == ctx.tenant.id, Delivery.lead_id == lead.id, Delivery.kind == "outreach",
        Delivery.created_at >= now() - timedelta(days=30), Delivery.state.in_(("queued", "retry", "sending", "sent", "needs_human"))))
    if count >= policy.max_contacts_per_30_days:
        raise AppError(429, "Recipient contact frequency cap reached")
    row = queue_delivery(db, ctx.tenant.id, kind="outreach", lead_id=lead.id, key=key,
                         payload={"subject": subject[:200], "body": body[:10_000], "approved_by": str(ctx.user.id),
                                  "approval_reason": approval_reason[:2000], "sender": policy.sender_identity})
    _log(db, ctx, "lead.outreach_approved", lead, delivery_id=str(row.id), reason=approval_reason)
    db.commit()
    return row


def lead_report(db, ctx, lead_id):
    ctx.require("site.manage")
    lead = scoped(db, ctx, Lead, lead_id)
    if not lead.audit_site_id:
        raise AppError(409, "This lead has no authorized audit")
    site = tenancy.get_site(db, ctx, lead.audit_site_id)
    run = db.scalar(select(CrawlRun).where(CrawlRun.tenant_id == ctx.tenant.id, CrawlRun.site_id == site.id,
                                          CrawlRun.state.in_(("completed", "partial")))
                    .order_by(CrawlRun.created_at.desc()).limit(1))
    if not run:
        raise AppError(409, "No completed sample audit is available")
    findings = db.scalars(select(Finding).where(Finding.tenant_id == ctx.tenant.id, Finding.site_id == site.id,
                                               Finding.last_seen_run_id == run.id)
                         .order_by(Finding.priority.desc()).limit(10)).all()
    lead.score, lead.score_explanation = lead_score(
        {"email": lead.email, "name": lead.name, "company": lead.company, "website": lead.website,
         "goal": lead.goal, "verified": bool(lead.verified_at)},
        issue_severity=next((sev for sev in ("critical", "high", "medium", "low")
                             if any(f.severity == sev for f in findings)), None))
    db.commit()
    return {"lead_id": lead.id, "site": site.domain, "observed_at": run.finished_at, "run_id": run.id,
            "coverage": run.scorecard.get("coverage", {}), "technical_health": run.scorecard.get("technical_health", {}),
            "findings": [{"id": f.id, "title": f.title, "observation": f.observation, "severity": f.severity,
                          "evidence": f.evidence, "recommendation": f.recommendation, "validation": f.validation_method}
                         for f in findings],
            "proposed_scope": [f"Review and address {f.rule_id}: {f.title}" for f in findings[:5]],
            "limitations": "Bounded raw HTML sample; no guarantee of indexing, ranking, citations or commercial outcomes",
            "service_note": OUTCOME_NOTE}


def attribute_lead(db, ctx, lead_id, *, event, relation, source, occurred_at, evidence):
    ctx.require("site.manage")
    if event not in {"audit_signup", "booked_call", "sale"} or relation not in {"sourced", "influenced", "unknown"}:
        raise AppError(422, "Invalid attribution event or relation")
    if relation != "unknown" and (not source or not evidence):
        raise AppError(422, "Attribution needs a source and evidence")
    lead = scoped(db, ctx, Lead, lead_id)
    lead.attribution = [*lead.attribution, {"event": event, "relation": relation, "source": source,
                                          "occurred_at": occurred_at.isoformat(), "evidence": evidence,
                                          "recorded_at": now().isoformat(), "recorded_by": str(ctx.user.id)}]
    _log(db, ctx, "lead.attribution_recorded", lead, event=event, relation=relation)
    db.commit()
    return lead


def inspect_conversion_paths(html: str, url: str) -> dict:
    """Read-only form analysis. Never submits fields or infers conversion counts."""
    try:
        doc = lxml.html.document_fromstring(html)
    except (ValueError, lxml.etree.ParserError):
        return {"url": url, "forms": [], "calls": [], "emails": [], "limitations": "HTML could not be parsed"}
    forms = []
    for form in doc.iter("form"):
        fields = list(form.iter("input", "select", "textarea"))
        visible = [f for f in fields if f.get("type", "text") not in {"hidden", "submit", "button"}]
        labels = {label.get("for") for label in form.iter("label") if label.get("for")}
        unlabeled = [f.get("name", f.get("id", "unnamed")) for f in visible
                     if not f.get("aria-label") and not f.get("aria-labelledby") and f.get("id") not in labels
                     and not any(a.tag == "label" for a in f.iterancestors())]
        forms.append({"action": normalize_url(form.get("action", ""), url), "method": form.get("method", "get").lower(),
                      "fields": len(visible), "required_fields": sum("required" in f.attrib for f in visible),
                      "unlabelled_fields": unlabeled, "contains_password": any(f.get("type") == "password" for f in fields),
                      "has_submit": bool(form.xpath('.//button[not(@type) or @type="submit"]|.//input[@type="submit"]'))})
    links = [a.get("href", "") for a in doc.iter("a")]
    return {"url": url, "forms": forms, "calls": [u for u in links if u.startswith("tel:")],
            "emails": [u for u in links if u.startswith("mailto:")],
            "limitations": "Raw HTML observations only; no submissions, usability outcomes or conversion totals inferred"}


def _deliver_email(lead, delivery, policy):
    if os.environ.get("SVE_EMAIL_DELIVERY_ENABLED", "false").lower() != "true" or not get_settings().smtp_host:
        raise AppError(409, "Email delivery is disabled or SMTP is unconfigured")
    if delivery.kind == "lead_verification":
        token = _secret_box().decrypt(delivery.payload["token_enc"].encode()).decode()
        unsubscribe = _secret_box().decrypt(delivery.payload["unsubscribe_enc"].encode()).decode()
        base = get_settings().base_url.rstrip("/")
        body = (f"Confirm the website audit request using this link within 24 hours:\n"
                f"{base}/api/v1/public/leads/{lead.tenant_id}/verify?token={token}\n\n"
                f"Unsubscribe: {base}/api/v1/public/leads/{lead.tenant_id}/unsubscribe?token={unsubscribe}\n"
                f"Purpose: {policy.purpose}\nPrivacy: {policy.privacy_notice_url}")
        auth.send_email(lead.email, "Confirm your website audit request", body)
    else:
        raise AppError(409, "Unsupported email type")


def process_delivery(db, ctx, delivery_id, *, sender=None):
    row = scoped(db, ctx, Delivery, delivery_id, lock=True)
    if row.state in {"sent", "cancelled", "dead_letter", "needs_human"}:
        return row
    if row.state == "sending":
        row.state, row.last_error = "needs_human", "Delivery outcome is uncertain after worker recovery; reconcile before retry"
        db.commit()
        return row
    if row.run_after and row.run_after > now():
        return row
    if tenancy.is_paused(db, ctx.tenant.id, kind="deliver") or tenancy.is_paused(db, ctx.tenant.id, kind="execute"):
        row.state, row.last_error = "blocked_configuration", "External delivery is paused by a workspace/platform kill switch"
        db.commit()
        return row
    lead = scoped(db, ctx, Lead, row.lead_id) if row.lead_id else None
    policy = db.get(LeadPolicy, ctx.tenant.id)
    if lead and (lead.status == "suppressed" or db.scalar(select(Suppression.id).where(
            Suppression.tenant_id == ctx.tenant.id, Suppression.email_hash == lead.email_hash))):
        row.state, row.last_error = "cancelled", "Contact suppressed before delivery"
        db.commit()
        return row
    if row.kind == "lead_verification" and (not policy or not policy.capture_enabled):
        row.state, row.last_error = "cancelled", "Capture consent policy disabled"
        db.commit()
        return row
    if row.kind == "lead_verification" and (not lead or not lead.verification_expires_at or lead.verification_expires_at <= now()):
        row.state, row.last_error = "cancelled", "Verification request expired before delivery"
        db.commit()
        return row
    if row.kind in {"crm_handoff", "outreach"} and (not lead or not lead.verified_at or not lead.consent.get("contact_opt_in")):
        row.state, row.last_error = "cancelled", "Verified contact consent is required"
        db.commit()
        return row
    row.attempts += 1
    if row.attempts > row.max_attempts:
        row.state = "dead_letter"
        db.commit()
        return row
    try:
        if row.kind in {"lead_verification", "outreach"}:
            if sender is None and (os.environ.get("SVE_EMAIL_DELIVERY_ENABLED", "false").lower() != "true"
                                   or not get_settings().smtp_host):
                raise AppError(409, "Email delivery is disabled or SMTP is unconfigured")
            if row.kind == "outreach":
                _lock(db, ctx.tenant.id, f"outreach:{lead.id}")
                approver = _membership(db, ctx.tenant.id, _uuid(row.payload.get("approved_by")))
                approver_user = db.get(User, _uuid(row.payload.get("approved_by")))
                if not policy or not approver or not approver_user or approver_user.disabled_at or approver.role not in {"owner", "admin"}:
                    raise AppError(409, "Outreach approval was revoked")
                sent_count = db.scalar(select(func.count()).select_from(Delivery).where(
                    Delivery.tenant_id == ctx.tenant.id, Delivery.lead_id == lead.id, Delivery.kind == "outreach",
                    Delivery.id != row.id, Delivery.state.in_(("sending", "sent", "needs_human")),
                    Delivery.created_at >= now() - timedelta(days=30)))
                if sent_count >= policy.max_contacts_per_30_days:
                    raise AppError(409, "Current contact frequency limit has been reached")
                if policy.sender_identity != row.payload.get("sender"):
                    raise AppError(409, "Sender policy changed after approval")
                if sender is None and policy.sender_identity.casefold() != get_settings().smtp_from.casefold():
                    raise AppError(409, "Configured SMTP identity differs from approved sender")
                verification = db.scalar(select(Delivery).where(Delivery.tenant_id == ctx.tenant.id,
                                            Delivery.lead_id == lead.id, Delivery.kind == "lead_verification"))
                if verification is None or not verification.payload.get("unsubscribe_enc"):
                    raise AppError(409, "Unsubscribe credential is unavailable")
            row.state = "sending"
            db.commit()
            if sender:
                result = sender(lead, row, policy)
            elif row.kind == "lead_verification":
                _deliver_email(lead, row, policy)
                result = {"accepted": True}
            else:
                token = _secret_box().decrypt(verification.payload["unsubscribe_enc"].encode()).decode()
                unsubscribe_url = (f"{get_settings().base_url.rstrip('/')}/api/v1/public/leads/"
                                   f"{lead.tenant_id}/unsubscribe?token={token}")
                body = (row.payload["body"] + f"\n\nSender: {policy.sender_identity}\n"
                        f"Unsubscribe: {unsubscribe_url}\n"
                        f"Privacy: {policy.privacy_notice_url}")
                auth.send_email(lead.email, row.payload["subject"], body)
                result = {"accepted": True}
        elif row.kind == "crm_handoff":
            from .integrations import AdapterHTTP, connection_secrets, get_connection, require_connection

            if not policy or str(policy.crm_connection_id) != row.payload.get("connection_id"):
                raise AppError(409, "CRM destination was revoked or changed")
            connection = get_connection(db, ctx, policy.crm_connection_id, provider="webhook")
            require_connection(connection, required_scopes=("leads.write",))
            creds = connection_secrets(connection)
            fields = {field: getattr(lead, field) for field in policy.crm_fields}
            payload = {"event": "lead.verified", "event_id": str(row.id), "external_id": str(lead.id), "fields": fields}
            row.state = "sending"
            db.commit()
            if sender:
                result = sender(lead, row, policy)
            else:
                body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
                stamp = str(int(time.time()))
                signature = hmac.new(creds["signing_secret"].encode(), f"{stamp}.{body}".encode(), "sha256").hexdigest()
                with AdapterHTTP() as client:
                    response = client.request("POST", connection.config["endpoint"], data=body.encode(),
                                              headers={"Content-Type": "application/json", "Idempotency-Key": str(row.id),
                                                       "X-Artificia-Timestamp": stamp, "X-Artificia-Signature": signature})
                if response.status_code in {429, 502, 503, 504}:
                    # Webhook receivers contractually deduplicate event_id/Idempotency-Key.
                    raise AppError(503, f"CRM temporary HTTP {response.status_code}")
                if not 200 <= response.status_code < 300:
                    raise AppError(400, f"CRM rejected delivery with HTTP {response.status_code}")
                result = {"http_status": response.status_code}
        elif row.kind == "notification_channel":
            from . import channels
            from .integrations import connection_secrets
            from .integrations_models import NotificationChannel

            channel = db.get(NotificationChannel, _uuid(row.payload["channel_id"]))
            if not channel or channel.tenant_id != ctx.tenant.id or not channel.active or row.payload["event"] not in channel.events:
                row.state, row.last_error = "cancelled", "Channel was removed, disabled or unsubscribed"
                db.commit()
                return row
            if channel.kind == "email" and sender is None and (
                    os.environ.get("SVE_EMAIL_DELIVERY_ENABLED", "false").lower() != "true" or not get_settings().smtp_host):
                raise AppError(409, "Email delivery is disabled or SMTP is unconfigured")
            sealed = SimpleNamespace(tenant_id=channel.tenant_id, credentials_enc=channel.secret_enc)
            secrets_ = connection_secrets(sealed) if channel.secret_enc else {}
            row.state = "sending"
            db.commit()
            try:
                result = sender(channel, row, secrets_) if sender else channels.send(
                    channel, secrets_, row.payload["event"], row.payload["message"], row.payload.get("detail", {}), ctx.tenant.name)
            except AppError as e:
                channel.last_error = e.message
                row.state = "queued"  # the provider answered: the outcome is known, so a retry is safe
                raise
            channel.last_delivery_at, channel.last_error = now(), None
        elif row.kind == "browser_push":
            from .catalog_extras import push_to_tenant

            row.state = "sending"
            db.commit()
            receipts = sender(None, row, {}) if sender else push_to_tenant(
                db, ctx.tenant.id, f"{ctx.tenant.name}: {row.payload['event'].replace('_', ' ').replace('.', ' ')}",
                row.payload["message"], row.payload["event"])
            if receipts and all(r.get("state") == "failed" for r in receipts):
                row.state = "queued"
                raise AppError(503, "Every push service rejected or failed the delivery")
            result = {"receipts": receipts, "devices": len(receipts)}
        elif row.kind == "notification":
            row.state, row.response = "sent", {"channel": "in_app"}
            row.sent_at = now()
            db.commit()
            return row
        elif row.kind == "notification_email":
            recipient_id = _uuid(row.payload["recipient_id"])
            recipient = db.get(User, recipient_id)
            pref = db.scalar(select(NotificationPreference).where(NotificationPreference.tenant_id == ctx.tenant.id,
                                                                   NotificationPreference.user_id == recipient_id))
            if not recipient or recipient.disabled_at or not _membership(db, ctx.tenant.id, recipient_id):
                row.state, row.last_error = "cancelled", "Recipient access was revoked"
                db.commit()
                return row
            if not pref or not pref.email_enabled or row.payload["event"] not in pref.events:
                row.state, row.last_error = "cancelled", "Recipient email preference was disabled"
                db.commit()
                return row
            if sender is None and (os.environ.get("SVE_EMAIL_DELIVERY_ENABLED", "false").lower() != "true"
                                   or not get_settings().smtp_host):
                raise AppError(409, "Email delivery is disabled or SMTP is unconfigured")
            row.state = "sending"
            db.commit()
            if sender:
                result = sender(None, row, pref)
            else:
                body = (row.payload["message"] + f"\n\nWorkspace: {ctx.tenant.name}\n"
                        f"Review: {get_settings().base_url.rstrip('/')}/t/{ctx.tenant.id}/workflows?area=managed\n"
                        "You can disable these emails in your workspace notification preferences.")
                auth.send_email(recipient.email, f"Workspace update: {row.payload['event'].replace('_', ' ')}", body)
                result = {"accepted": True}
        else:
            raise AppError(400, "Unsupported delivery kind")
        row.state, row.sent_at, row.response, row.last_error = "sent", now(), result or {}, None
        if row.kind == "crm_handoff":
            lead.external_ids = {**lead.external_ids, "webhook_event_id": str(row.id)}
        _log(db, ctx, "delivery.sent", row, kind=row.kind)
    except AppError as e:
        row.last_error = e.message
        if e.status == 409 and row.state != "sending":
            row.state = "blocked_configuration"
            row.attempts -= 1
        elif e.status == 503 and row.kind in ("crm_handoff", "notification_channel") and row.attempts < row.max_attempts:
            row.state, row.run_after = "retry", now() + timedelta(seconds=30 * 2 ** row.attempts)
            jobs.enqueue(db, "deliver_outbox", {"delivery_id": str(row.id)}, tenant_id=ctx.tenant.id,
                         key=f"delivery:{row.id}:retry:{row.attempts}", run_after=row.run_after)
        else:
            row.state = "dead_letter"
    except Exception as e:
        from .integrations import ProviderFailure

        row.last_error = type(e).__name__
        if isinstance(e, ProviderFailure) and row.kind == "crm_handoff" and e.state in {"rate_limited", "failed"}:
            if row.attempts < row.max_attempts:
                row.state = "retry"
                row.run_after = now() + timedelta(seconds=max(30 * 2 ** row.attempts, e.retry_after_s))
                jobs.enqueue(db, "deliver_outbox", {"delivery_id": str(row.id)}, tenant_id=ctx.tenant.id,
                             key=f"delivery:{row.id}:retry:{row.attempts}", run_after=row.run_after)
            else:
                row.state = "dead_letter"
        else:
            row.state = "needs_human" if row.state == "sending" else "dead_letter"
    db.commit()
    return row


def handle_deliver_outbox(db, job, fetcher=None, stop=None):
    # Reconstruct the current recipient/policy authority, never a captured historical role.
    row = db.scalar(select(Delivery).where(Delivery.tenant_id == job.tenant_id,
                                           Delivery.id == _uuid(job.payload["delivery_id"])))
    if row is None:
        return "cancelled"
    policy = db.get(LeadPolicy, job.tenant_id)
    authority = _uuid(row.payload["recipient_id"]) if row.kind.startswith("notification") else (policy.approved_by if policy else None)
    if authority is None:
        return "cancelled"
    user = db.get(User, authority)
    if user is None or user.disabled_at:
        return "cancelled"
    try:
        ctx = tenancy.context_for(db, user, job.tenant_id)
    except AppError:
        return "cancelled"
    row = process_delivery(db, ctx, job.payload["delivery_id"])
    return "succeeded" if row.state == "sent" else "partial"


# ---------------------------------------------------------------- managed service collaboration


def create_task(db, ctx, *, title, description="", kind="review", site_id=None, owner_id=None, due_at=None,
                priority="normal", evidence=None, dependencies=None, acceptance_criteria="", source_key=None):
    ctx.require("finding.triage")
    if not title.strip() or priority not in {"critical", "high", "normal", "low"}:
        raise AppError(422, "Task title and valid priority are required")
    if kind not in {"review", "implementation", "client_review", "incident", "quarterly_plan", "onboarding"}:
        raise AppError(422, "Unknown managed task kind")
    if site_id:
        tenancy.get_site(db, ctx, _uuid(site_id))
    if owner_id and not _membership(db, ctx.tenant.id, _uuid(owner_id)):
        raise AppError(422, "Assignee must belong to this workspace")
    if due_at and due_at.tzinfo is None:
        raise AppError(422, "Due date must include a timezone")
    for dep in dependencies or []:
        scoped(db, ctx, ServiceTask, dep)
    if source_key:
        _lock(db, ctx.tenant.id, source_key)
        old = db.scalar(select(ServiceTask).where(ServiceTask.tenant_id == ctx.tenant.id, ServiceTask.source_key == source_key))
        if old:
            return old
    task = ServiceTask(tenant_id=ctx.tenant.id, site_id=_uuid(site_id) if site_id else None, title=title.strip()[:250],
                       description=description, kind=kind, priority=priority, owner_id=_uuid(owner_id) if owner_id else None,
                       created_by=ctx.user.id, due_at=due_at, evidence=evidence or [], dependencies=[str(d) for d in dependencies or []],
                       acceptance_criteria=acceptance_criteria, source_key=source_key)
    db.add(task)
    db.flush()
    _log(db, ctx, "service.task_created", task, owner_id=str(owner_id) if owner_id else None, due_at=due_at)
    if owner_id:
        notify_member(db, ctx, owner_id, "task_assigned", f"Assigned: {task.title}", {"task_id": str(task.id)}, f"task:{task.id}")
    db.commit()
    return task


def update_task(db, ctx, task_id, *, status, evidence=None):
    ctx.require("finding.triage")
    task = scoped(db, ctx, ServiceTask, task_id, lock=True)
    allowed = {"open": {"in_progress", "blocked", "cancelled"}, "in_progress": {"awaiting_review", "blocked", "cancelled"},
               "awaiting_review": {"completed", "in_progress", "blocked"}, "blocked": {"open", "in_progress", "cancelled"},
               "completed": {"open"}, "cancelled": {"open"}}
    if status not in allowed.get(task.status, set()):
        raise AppError(409, f"Cannot move a task from {task.status} to {status}")
    if status == "completed":
        if not task.acceptance_criteria or not evidence:
            raise AppError(422, "Completion requires acceptance criteria and verification evidence")
        if task.owner_id == ctx.user.id or ctx.role not in {"owner", "admin", "specialist"}:
            raise AppError(403, "A different specialist, owner or admin must accept completed work")
        if any(scoped(db, ctx, ServiceTask, dep).status != "completed" for dep in task.dependencies):
            raise AppError(409, "Task dependencies are incomplete")
        task.completed_at = now()
    if status == "in_progress" and not task.acknowledged_at:
        task.acknowledged_at = now()
    if status == "open":
        task.completed_at = None
    previous, task.status = task.status, status
    if evidence:
        task.evidence = [*task.evidence, *evidence]
    _log(db, ctx, "service.task_status", task, before=previous, after=status)
    db.commit()
    return task


def add_note(db, ctx, task_id, *, text, kind="comment", client_visible=False):
    ctx.require("finding.triage")
    task = scoped(db, ctx, ServiceTask, task_id)
    if kind not in {"comment", "decision", "approval", "risk", "next_step", "meeting"} or not text.strip():
        raise AppError(422, "A note needs text and a supported kind")
    note = ServiceNote(tenant_id=ctx.tenant.id, task_id=task.id, author_id=ctx.user.id, kind=kind,
                       text=text.strip()[:10_000], client_visible=client_visible)
    db.add(note)
    db.flush()
    _log(db, ctx, "service.note_added", note, kind=kind, client_visible=client_visible)
    db.commit()
    return note


def task_sla(task, *, at=None):
    current = at or now()
    return {"due_at": task.due_at, "overdue": bool(task.due_at and task.due_at < current and task.status not in {"completed", "cancelled"}),
            "acknowledged_at": task.acknowledged_at, "completed_at": task.completed_at,
            "response_hours": round((task.acknowledged_at - task.created_at).total_seconds() / 3600, 2)
            if task.acknowledged_at else None, "note": OUTCOME_NOTE}


def set_notification_preferences(db, ctx, *, email_enabled=False, events=None, digest="weekly"):
    allowed = {"task_assigned", "approval_required", "incident", "crawl_completed", "weekly_digest"}
    if digest not in {"off", "daily", "weekly"} or set(events or []) - allowed:
        raise AppError(422, "Invalid notification event or cadence")
    pref = db.scalar(select(NotificationPreference).where(NotificationPreference.tenant_id == ctx.tenant.id,
                                                           NotificationPreference.user_id == ctx.user.id))
    if pref is None:
        pref = NotificationPreference(tenant_id=ctx.tenant.id, user_id=ctx.user.id)
        db.add(pref)
    pref.email_enabled, pref.events, pref.digest = email_enabled, events or [], digest
    db.commit()
    return pref


def notify_member(db, ctx, user_id, event, message, detail, key):
    if not _membership(db, ctx.tenant.id, _uuid(user_id)):
        raise AppError(404, "Not found")
    from .channels import dispatch

    dispatch(db, ctx.tenant.id, event, message, detail, key)
    pref = db.scalar(select(NotificationPreference).where(NotificationPreference.tenant_id == ctx.tenant.id,
                                                           NotificationPreference.user_id == _uuid(user_id)))
    if pref and event not in pref.events:
        return None
    row = queue_delivery(db, ctx.tenant.id, kind="notification", key=f"notify:{user_id}:{key}",
                         payload={"recipient_id": str(user_id), "event": event, "message": message, "detail": detail,
                                  "email_requested": bool(pref and pref.email_enabled)})
    # In-app delivery is complete as soon as the tenant-scoped inbox row is available.
    row.state, row.sent_at, row.response = "sent", now(), {"channel": "in_app", "email_status": "not_sent"}
    if pref and pref.email_enabled:
        email = queue_delivery(db, ctx.tenant.id, kind="notification_email", key=f"notify-email:{user_id}:{key}",
                               payload={"recipient_id": str(user_id), "event": event, "message": message, "detail": detail})
        row.response = {"channel": "in_app", "email_delivery_id": str(email.id), "email_status": email.state}
    return row


def queue_service_digests(db, tenant, *, at=None):
    current = at or now()
    preferences = db.scalars(select(NotificationPreference).where(NotificationPreference.tenant_id == tenant.id,
                                                                   NotificationPreference.digest != "off")).all()
    for pref in preferences:
        if "weekly_digest" not in pref.events or (pref.digest == "weekly" and current.weekday() != 0):
            continue
        user = db.get(User, pref.user_id)
        if user is None or user.disabled_at or not _membership(db, tenant.id, user.id):
            continue
        ctx = tenancy.context_for(db, user, tenant.id)
        tasks = db.scalars(select(ServiceTask).where(ServiceTask.tenant_id == tenant.id,
                                                     ServiceTask.owner_id == user.id,
                                                     ServiceTask.status.not_in(("completed", "cancelled")))).all()
        overdue = sum(bool(task.due_at and task.due_at < current) for task in tasks)
        key = current.strftime("%Y-%m-%d") if pref.digest == "daily" else f"{current.isocalendar().year}-W{current.isocalendar().week}"
        notify_member(db, ctx, user.id, "weekly_digest", f"You have {len(tasks)} open tasks, including {overdue} overdue.",
                      {"open_tasks": len(tasks), "overdue_tasks": overdue, "period": pref.digest}, f"digest:{key}")


# ---------------------------------------------------------------- subscription lifecycle and usage


def meter_usage(db, tenant_id, metric, quantity, *, source, key, cost_usd=0.0):
    if not math.isfinite(quantity) or quantity < 0 or not math.isfinite(cost_usd) or cost_usd < 0:
        raise AppError(422, "Usage and cost must be finite non-negative values")
    _lock(db, tenant_id, f"usage:{key}")
    old = db.scalar(select(UsageEvent).where(UsageEvent.tenant_id == tenant_id, UsageEvent.idempotency_key == key))
    if old:
        if old.metric != metric or old.quantity != quantity or old.cost_usd != cost_usd:
            raise AppError(409, "Usage key has a different measurement")
        return old
    row = UsageEvent(tenant_id=tenant_id, metric=metric, quantity=quantity, source=source,
                     idempotency_key=key, cost_usd=cost_usd)
    db.add(row)
    return row


def usage_summary(db, ctx):
    start = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    totals = {metric: {"quantity": float(quantity), "cost_usd": float(cost)} for metric, quantity, cost in db.execute(
        select(UsageEvent.metric, func.sum(UsageEvent.quantity), func.sum(UsageEvent.cost_usd))
        .where(UsageEvent.tenant_id == ctx.tenant.id, UsageEvent.created_at >= start).group_by(UsageEvent.metric))}
    for metric, source in db.execute(select(UsageEvent.metric, UsageEvent.source).where(
            UsageEvent.tenant_id == ctx.tenant.id, UsageEvent.created_at >= start).distinct()):
        totals[metric].setdefault("sources", []).append(source)
    totals["crawled_urls"] = {"quantity": db.scalar(select(func.count()).select_from(Page).where(
        Page.tenant_id == ctx.tenant.id, Page.fetched_at >= start, Page.fetch_state == "fetched")), "source": "page snapshots"}
    totals["seats"] = {"quantity": db.scalar(select(func.count()).select_from(Membership).where(Membership.tenant_id == ctx.tenant.id)),
                      "source": "current memberships", "type": "gauge"}
    from .integrations_models import Connection

    totals["integrations"] = {"quantity": db.scalar(select(func.count()).select_from(Connection).where(
        Connection.tenant_id == ctx.tenant.id, Connection.revoked_at.is_(None))),
        "source": "current unrevoked connections", "type": "gauge"}
    return {"period_start": start, "period_end": now(), "metrics": totals,
            "cost_note": "Ledger costs retain their source labels and may include configured rate-card estimates. "
                         "They are not provider invoices; missing infrastructure costs are excluded."}


def _billing_config():
    enabled = os.environ.get("SVE_BILLING_ENABLED", "false").lower() == "true"
    api_key = os.environ.get("SVE_STRIPE_SECRET_KEY", "")
    secret = os.environ.get("SVE_STRIPE_WEBHOOK_SECRET", "")
    try:
        prices = json.loads(os.environ.get("SVE_STRIPE_PRICE_MAP", "{}"))
    except json.JSONDecodeError:
        raise AppError(503, "Billing price map is invalid") from None
    if not isinstance(prices, dict) or any(k not in {"pro", "managed"} or not isinstance(v, str) for k, v in prices.items()):
        raise AppError(503, "Billing price map must map supported paid plans to provider price IDs")
    return enabled, api_key, secret, prices


def create_checkout(db, ctx, plan, *, idempotency_key):
    _owner(ctx)
    enabled, key, secret, prices = _billing_config()
    if not enabled or not key or not secret or plan not in prices:
        raise AppError(409, "Billing is unconfigured or this plan has no configured price; no subscription was activated")
    _lock(db, ctx.tenant.id, f"checkout:{idempotency_key}")
    old = db.scalar(select(BillingEvent).where(BillingEvent.tenant_id == ctx.tenant.id,
                                             BillingEvent.provider_event_id == f"checkout:{idempotency_key}"))
    if old:
        return old.detail
    sub = db.get(Subscription, ctx.tenant.id)
    if sub and sub.status in {"active", "trialing", "past_due"}:
        raise AppError(409, "Manage the existing subscription through the billing portal")
    from .integrations import AdapterHTTP

    base = get_settings().base_url.rstrip("/")
    data = {"mode": "subscription", "line_items[0][price]": prices[plan], "line_items[0][quantity]": "1",
            "client_reference_id": str(ctx.tenant.id), "metadata[tenant_id]": str(ctx.tenant.id), "metadata[plan]": plan,
            "subscription_data[metadata][tenant_id]": str(ctx.tenant.id), "subscription_data[metadata][plan]": plan,
            "success_url": f"{base}/t/{ctx.tenant.id}/settings", "cancel_url": f"{base}/t/{ctx.tenant.id}/settings",
            "customer_email": ctx.user.email, "allow_promotion_codes": "true"}  # coupons/promotion codes are managed in Stripe
    with AdapterHTTP() as client:
        response = client.request("POST", "https://api.stripe.com/v1/checkout/sessions", auth=(key, ""), data=data,
                                  headers={"Idempotency-Key": f"{ctx.tenant.id}:{idempotency_key}"})
    if response.status_code >= 400:
        raise AppError(502, f"Billing provider returned HTTP {response.status_code}")
    payload = response.json()
    result = {"url": payload.get("url"), "session_id": payload.get("id"), "status": "awaiting_payment", "plan": plan}
    db.add(BillingEvent(tenant_id=ctx.tenant.id, provider_event_id=f"checkout:{idempotency_key}", event_type="checkout.requested",
                        state="awaiting_payment", detail=result))
    if sub is None:
        db.add(Subscription(tenant_id=ctx.tenant.id, provider="stripe", plan="free", status="free"))
    _log(db, ctx, "billing.checkout_created", ctx.tenant, plan=plan, session_id=payload.get("id"))
    db.commit()
    return result


def billing_portal(db, ctx):
    _owner(ctx)
    enabled, key, _, _ = _billing_config()
    sub = db.get(Subscription, ctx.tenant.id)
    if not enabled or not key or sub is None or not sub.provider_customer_id:
        raise AppError(409, "No configured provider subscription exists")
    from .integrations import AdapterHTTP

    with AdapterHTTP() as client:
        response = client.request("POST", "https://api.stripe.com/v1/billing_portal/sessions", auth=(key, ""),
                                  data={"customer": sub.provider_customer_id,
                                        "return_url": f"{get_settings().base_url.rstrip('/')}/t/{ctx.tenant.id}/settings"})
    if response.status_code >= 400:
        raise AppError(502, "Billing portal request failed")
    return {"url": response.json().get("url")}


def reconcile_subscription(db, ctx, *, transport=None):
    """Explicitly reconcile ambiguous/out-of-order events against Stripe's current object."""
    _owner(ctx)
    enabled, key, _, prices = _billing_config()
    sub = db.get(Subscription, ctx.tenant.id)
    if not enabled or not key or sub is None or not sub.provider_subscription_id:
        raise AppError(409, "A configured Stripe subscription is required for reconciliation")
    from .integrations import AdapterHTTP

    client = transport or AdapterHTTP()
    try:
        response = client.request("GET", f"https://api.stripe.com/v1/subscriptions/{sub.provider_subscription_id}", auth=(key, ""))
        payload = response.json()
    finally:
        if transport is None:
            client.close()
    if (payload.get("metadata", {}).get("tenant_id") != str(ctx.tenant.id)
            or payload.get("id") != sub.provider_subscription_id or payload.get("customer") != sub.provider_customer_id):
        raise AppError(409, "Provider subscription does not match this workspace")
    stamp = max(int(time.time()), sub.last_event_created + 1)
    return apply_billing_event(db, {"id": f"reconcile:{uuid.uuid4()}", "created": stamp,
                                   "type": "customer.subscription.updated", "data": {"object": payload}}, prices)


def verify_stripe_signature(body: bytes, header: str, secret: str, *, timestamp=None):
    if not secret or len(body) > 1_000_000:
        raise AppError(400, "Invalid billing webhook")
    entries = [part.split("=", 1) for part in header.split(",") if "=" in part]
    stamps = [v for k, v in entries if k == "t"]
    signatures = [v for k, v in entries if k == "v1"]
    try:
        stamp = int(stamps[0]) if len(stamps) == 1 else 0
    except ValueError:
        stamp = 0
    if abs((time.time() if timestamp is None else timestamp) - stamp) > 300:
        raise AppError(400, "Billing webhook timestamp is outside the replay window")
    expected = hmac.new(secret.encode(), str(stamp).encode() + b"." + body, "sha256").hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in signatures):
        raise AppError(400, "Invalid billing webhook signature")
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        raise AppError(400, "Invalid billing event JSON") from None


def subscription_entitlement(status, plan, *, grace_until=None, current_period_end=None, at=None):
    current = at or now()
    if status in {"active", "trialing"}:
        return plan if current_period_end is None or current_period_end > current else "free"
    if status == "past_due" and grace_until and grace_until > current:
        return plan
    return "free"


def apply_billing_event(db, event: dict, prices: dict):
    """Called only after raw-body signature verification; metadata scopes the RLS context."""
    obj = event.get("data", {}).get("object", {})
    metadata = obj.get("metadata") or {}
    try:
        tid = _uuid(metadata["tenant_id"])
    except (KeyError, ValueError, TypeError):
        return {"status": "ignored", "reason": "No workspace metadata"}
    tenant = db.get(Tenant, tid)
    if tenant is None or tenant.status != "active":
        return {"status": "ignored", "reason": "Workspace unavailable"}
    bind_tenant(db, tid)
    _lock(db, tid, "billing")
    event_id = event.get("id", "")
    if not event_id or not isinstance(event.get("created"), int):
        raise AppError(400, "Billing event needs an ID and creation time")
    old = db.scalar(select(BillingEvent).where(BillingEvent.tenant_id == tid, BillingEvent.provider_event_id == event_id))
    if old:
        return {"status": "duplicate"}
    kind, stamp = event.get("type", ""), event["created"]
    sub = db.get(Subscription, tid)
    if sub is None:
        sub = Subscription(tenant_id=tid, provider="stripe", plan="free", status="free", last_event_created=0)
        db.add(sub)
    state = "ignored"
    if kind in {"customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"}:
        if stamp < sub.last_event_created:
            state = "stale"
        elif stamp == sub.last_event_created:
            # Stripe creation timestamps have second precision and do not order two distinct events.
            # Do not let arrival order grant paid access; fetch the current object before restoring it.
            state = "needs_reconciliation"
            sub.status, tenant.plan = "needs_reconciliation", "free"
        else:
            items = obj.get("items", {}).get("data", [])
            price_ids = {item.get("price", {}).get("id") for item in items}
            plans = [p for p, price in prices.items() if price in price_ids]
            status = "canceled" if kind.endswith("deleted") else obj.get("status")
            if status not in {"trialing", "active", "past_due", "unpaid", "canceled", "incomplete", "incomplete_expired", "paused"}:
                raise AppError(400, "Unknown provider subscription status")
            if status in {"active", "trialing", "past_due"} and len(plans) != 1:
                raise AppError(409, "Provider price is not mapped to exactly one supported plan")
            if sub.provider_customer_id and sub.provider_customer_id != obj.get("customer"):
                raise AppError(409, "Provider customer does not match this workspace")
            if (sub.provider_subscription_id and sub.provider_subscription_id != obj.get("id")
                    and sub.status not in {"canceled", "free", "incomplete_expired"}):
                raise AppError(409, "A different provider subscription is already associated with this workspace")
            sub.provider_customer_id, sub.provider_subscription_id = obj.get("customer"), obj.get("id")
            sub.plan = plans[0] if plans else sub.plan
            previous_status = sub.status
            sub.status = status
            period = obj.get("current_period_end") or max((item.get("current_period_end", 0) for item in items), default=0)
            sub.current_period_end = datetime.fromtimestamp(period, UTC) if period else None
            sub.trial_end = datetime.fromtimestamp(obj["trial_end"], UTC) if obj.get("trial_end") else None
            sub.cancel_at_period_end = bool(obj.get("cancel_at_period_end"))
            if status == "past_due" and previous_status != "past_due":
                sub.grace_until = sub.grace_until or now() + timedelta(days=7)
            elif status != "past_due":
                sub.grace_until = None
            sub.last_event_created = stamp
            tenant.plan = subscription_entitlement(status, sub.plan, grace_until=sub.grace_until,
                                                   current_period_end=sub.trial_end if status == "trialing" else sub.current_period_end)
            state = "applied"
    elif kind == "checkout.session.completed":
        if sub.provider_customer_id and sub.provider_customer_id != obj.get("customer"):
            raise AppError(409, "Provider customer does not match this workspace")
        sub.provider_customer_id = obj.get("customer")
        # Payment-page completion alone never grants a paid plan.
        state = "recorded"
    db.add(BillingEvent(tenant_id=tid, provider_event_id=event_id, event_type=kind, state=state,
                        detail={"provider_created": stamp, "subscription_status": sub.status, "plan": tenant.plan}))
    audit.record(db, tid, "billing.event", actor_type="service", actor_id="stripe_webhook",
                 object_type="subscription", object_id=tid, detail={"event_id": event_id, "state": state, "plan": tenant.plan})
    db.commit()
    return {"status": state}


def handle_billing_webhook(db, body, signature):
    enabled, _, secret, prices = _billing_config()
    if not enabled or not secret:
        raise AppError(409, "Billing webhooks are disabled or unconfigured")
    return apply_billing_event(db, verify_stripe_signature(body, signature, secret), prices)


# ---------------------------------------------------------------- progress and recurring maintenance


def recommend_next_actions(db, ctx, *, limit=5):
    findings = db.scalars(select(Finding).where(Finding.tenant_id == ctx.tenant.id,
                                                Finding.status.in_(("open", "in_progress")))
                         .order_by(Finding.priority.desc(), Finding.id).limit(100)).all()
    tasks = db.scalars(select(ServiceTask).where(ServiceTask.tenant_id == ctx.tenant.id,
                                                 ServiceTask.source_key.is_not(None))).all()
    task_by_key = {task.source_key: task for task in tasks}
    result = []
    for finding in findings:
        task = task_by_key.get(f"finding:{finding.id}")
        dependencies = []
        if task:
            dependencies = [{"task_id": str(dep.id), "title": dep.title, "status": dep.status}
                            for key in task.dependencies if (dep := scoped(db, ctx, ServiceTask, key)).status != "completed"]
        result.append({"finding_id": str(finding.id), "title": finding.title, "priority": finding.priority,
                       "score_factors": finding.score_explanation, "confidence": finding.confidence,
                       "reason": finding.observation, "evidence": finding.evidence, "effort": finding.effort,
                       "requires_review": finding.fix_risk != "green", "depends_on": dependencies,
                       "existing_task_id": str(task.id) if task else None, "existing_task_state": task.status if task else None,
                       "next_step": ("Complete dependencies" if dependencies else
                                     "Continue existing review" if task else "Review recommendation"),
                       "task_source_key": f"finding:{finding.id}", "plan": ctx.tenant.plan,
                       "delivery_scope": SERVICE_PLANS.get(ctx.tenant.plan, SERVICE_PLANS["free"])["deliverables"],
                       "outcome_note": "Priority estimates usefulness; completed work does not prove a search outcome"})
        if len(result) >= limit:
            break
    return result


def progress_summary(db, ctx):
    sites = db.scalars(select(Site).where(Site.tenant_id == ctx.tenant.id)).all()
    verified = sum(bool(s.verified_at) for s in sites)
    baseline = db.scalar(select(func.count(func.distinct(CrawlRun.site_id))).where(
        CrawlRun.tenant_id == ctx.tenant.id, CrawlRun.state == "completed"))
    resolved = db.scalar(select(func.count()).select_from(Finding).where(
        Finding.tenant_id == ctx.tenant.id, Finding.status == "resolved", Finding.resolved_run_id.is_not(None)))
    changes = db.scalar(select(func.count()).select_from(ChangeProposal).where(
        ChangeProposal.tenant_id == ctx.tenant.id, ChangeProposal.state == "completed", ChangeProposal.verified_at.is_not(None)))
    goals = sum(bool(s.profile.get("goals")) for s in sites)
    from .integrations_models import Connection

    connected = db.scalar(select(func.count()).select_from(Connection).where(
        Connection.tenant_id == ctx.tenant.id, Connection.last_success_at.is_not(None), Connection.revoked_at.is_(None)))
    steps = [{"key": "website_added", "done": bool(sites), "evidence_count": len(sites)},
             {"key": "ownership_verified", "done": verified > 0, "evidence_count": verified},
             {"key": "goals_recorded", "done": goals > 0, "evidence_count": goals},
             {"key": "baseline_crawl", "done": baseline > 0, "evidence_count": baseline},
             {"key": "data_connected", "done": connected > 0, "evidence_count": connected}]
    badges = []
    if verified:
        badges.append({"name": "Ownership verified", "basis": f"{verified} verified site(s)"})
    if baseline:
        badges.append({"name": "Baseline recorded", "basis": f"{baseline} site(s) with completed crawls"})
    if resolved:
        badges.append({"name": "Verified maintenance", "basis": f"{resolved} finding(s) resolved by a later crawl"})
    if changes:
        badges.append({"name": "Verified implementation", "basis": f"{changes} change(s) passed post-deployment verification"})
    dates = db.scalars(select(CrawlRun.finished_at).where(CrawlRun.tenant_id == ctx.tenant.id, CrawlRun.state == "completed",
                                                        CrawlRun.finished_at >= now() - timedelta(days=84))).all()
    weeks = {d.isocalendar()[:2] for d in dates if d}
    streak, cursor = 0, now()
    # A current incomplete week does not erase a prior maintenance streak.
    if cursor.isocalendar()[:2] not in weeks:
        cursor -= timedelta(days=7)
    while cursor.isocalendar()[:2] in weeks:
        streak += 1
        cursor -= timedelta(days=7)
    return {"onboarding": steps, "progress": {"value": sum(s["done"] for s in steps) * 20,
             "formula": "Completed onboarding steps / 5 × 100", "limitation": "Setup progress only; not search performance"},
            "badges": badges, "maintenance_weeks": streak, "streak_note": "No penalties or lost points for inactivity",
            "next_actions": recommend_next_actions(db, ctx),
            "milestones": {"baseline_sites": baseline, "verified_resolutions": resolved, "verified_changes": changes,
                           "business_outcomes": "Use sourced analytics; no outcome is inferred from completed work"}}


def handle_commercial_maintenance(db, job, fetcher=None, stop=None):
    tenants = db.scalars(select(Tenant).where(Tenant.status == "active")).all()
    for tenant in tenants:
        bind_tenant(db, tenant.id)
        sub = db.get(Subscription, tenant.id)
        if sub and sub.provider == "stripe":
            tenant.plan = subscription_entitlement(sub.status, sub.plan, grace_until=sub.grace_until,
                                                   current_period_end=sub.trial_end if sub.status == "trialing" else sub.current_period_end)
        policy = db.get(LeadPolicy, tenant.id)
        if policy:
            cutoff = now() - timedelta(days=policy.retention_days)
            expired = db.scalars(select(Lead).where(Lead.tenant_id == tenant.id, Lead.created_at < cutoff)).all()
            for lead in expired:
                _suppress(db, lead, "retention_expired")
                db.delete(lead)
            pending = db.scalars(select(Lead).where(Lead.tenant_id == tenant.id, Lead.status == "pending_verification",
                                                   Lead.verification_expires_at < now())).all()
            for lead in pending:
                db.delete(lead)
        queue_service_digests(db, tenant)
        db.commit()
    bind_tenant(db, None)
    nxt = now() + timedelta(days=1)
    jobs.enqueue(db, "commercial_maintenance", {}, key=f"commercial-maintenance:{nxt:%Y-%m-%d}", run_after=nxt)
    db.commit()
    return "succeeded"
