"""Provider adapters and measured outcomes. External data is never filled with estimates.

The source API, filters and retrieval time accompany every point. Model answers imported
here are observations of an explicitly declared interface, not a proxy for consumer search.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import io
import json
import math
import os
import re
import secrets
import threading
import time
import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi.encoders import jsonable_encoder
from lxml import etree
from lxml import html as lxml_html
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import audit, tenancy
from .auth import utcnow
from .config import get_settings
from .db import bind_tenant
from .errors import AppError
from .integrations_models import (
    BaselineSnapshot,
    Benchmark,
    BenchmarkQuery,
    Connection,
    MeasurementAlert,
    MeasurementAnnotation,
    MetricPoint,
    OAuthState,
    ReportArtifact,
    ReportSchedule,
    SyncRun,
    VisibilityObservation,
    WebhookReceipt,
)
from .logs import redact
from .models import CrawlRun, Finding, User
from .net import UnsafeURL, normalize_url, resolve_public, system_resolver

GOOGLE_SCOPES = {
    "gsc": "https://www.googleapis.com/auth/webmasters.readonly",
    "ga4": "https://www.googleapis.com/auth/analytics.readonly",
    "gbp": "https://www.googleapis.com/auth/business.manage",
}
CAPABILITIES = {
    "gsc": {
        "actions": ["search_analytics.read"],
        "scopes": [GOOGLE_SCOPES["gsc"]],
        "docs": "https://developers.google.com/webmaster-tools/v1/searchanalytics/query",
        "limits": "25,000 rows per page; this adapter caps one run at 100,000 returned rows.",
        "gaps": "Top rows only; anonymised queries and delayed data prevent reconciliation to all UI totals.",
    },
    "ga4": {
        "actions": ["reports.read"],
        "scopes": [GOOGLE_SCOPES["ga4"]],
        "docs": "https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport",
        "limits": "Property quotas returned by the API; adapter caps one run at 100,000 rows.",
        "gaps": "Thresholding, consent, attribution and cardinality limitations are preserved in metadata.",
    },
    "gbp": {
        "actions": ["locations.read", "performance.read"],
        "scopes": [GOOGLE_SCOPES["gbp"]],
        "docs": "https://developers.google.com/my-business/reference/performance/rest/v1/locations/fetchMultiDailyMetricsTimeSeries",
        "limits": "Approved Google Business Profile project and location access required; provider quota applies.",
        "gaps": "Adapter only reads. Google requires business.manage scope. Call clicks are not completed calls or qualified leads.",
    },
    "pagespeed": {
        "actions": ["performance.read"],
        "scopes": [],
        "docs": "https://developers.google.com/speed/docs/insights/v5/reference/pagespeedapi/runpagespeed",
        "limits": "One URL/device per request; project quota applies.",
        "gaps": "Lab results are not field Core Web Vitals; unavailable field data stays unavailable.",
    },
    "wordpress": {
        "actions": ["pages.read", "posts.read", "media.read", "products.read",
                    "pages.write", "posts.write", "media.write", "products.write"],
        "scopes": ["pages.read", "posts.read"],
        "docs": "https://developer.wordpress.org/rest-api/reference/pages/",
        "limits": "100 objects per page; host-level limits apply.",
        "gaps": "Application-password access requires HTTPS and a scoped WordPress user; writes use execution policy.",
    },
    "bing": {
        "actions": ["traffic.read", "urls.submit"],
        "scopes": [],
        "docs": "https://learn.microsoft.com/en-us/dotnet/api/microsoft.bing.webmaster.api.interfaces.iwebmasterapi",
        "limits": "Daily URL submission quota reported by GetUrlSubmissionQuota; API key per Bing Webmaster user.",
        "gaps": "Bing reports its own clicks/impressions (Bing, Copilot surfaces vary); they are not comparable with Google data.",
    },
    "dataforseo": {
        "actions": ["keywords.read", "serp.read", "backlinks.read", "content.read", "maps.read"],
        "scopes": [],
        "docs": "https://docs.dataforseo.com/v3/",
        "limits": "Pay-per-task account balance; live endpoints return one task per request.",
        "gaps": "Licensed third-party estimates (volumes, ranks, backlinks); not Google data.",
    },
    "moz": {"actions": ["authority.read"], "scopes": [], "docs": "https://moz.com/api/docs/links/url-metrics",
            "limits": "Moz API row quota.", "gaps": "Domain/Page Authority are Moz estimates, not Google signals."},
    "ahrefs": {"actions": ["authority.read"], "scopes": [], "docs": "https://docs.ahrefs.com/docs/api/site-explorer/operations/get-domain-rating",
               "limits": "Ahrefs API units (enterprise plans).", "gaps": "Domain Rating is an Ahrefs estimate, not a Google signal."},
    "webhook": {
        "actions": ["events.receive", "leads.write"],
        "scopes": ["events.receive", "leads.write"],
        "docs": "local:docs/integrations.md#webhook-protocol",
        "limits": "1 MB payload; five-minute signature window.",
        "gaps": "Vendor-neutral signed transport; each downstream CRM field map requires customer validation.",
    },
}
ANSWER_ENGINE_PROVIDERS: set[str] = set()
ANSWER_ENGINE_CREDENTIALS: dict[str, set[str]] = {}


def _register_answer_engines():
    from .answer_engines import API_LIMITATION, ENGINES

    for name, e in ENGINES.items():
        ANSWER_ENGINE_PROVIDERS.add(name)
        ANSWER_ENGINE_CREDENTIALS[name] = e["credentials"]
        CAPABILITIES[name] = {"actions": ["answers.collect"], "scopes": [], "docs": e["docs"],
                              "limits": "Provider rate limits and the tenant's own API billing apply; one call per query per run.",
                              "gaps": API_LIMITATION}


_register_answer_engines()
METRIC_DICTIONARY = {
    "gsc.clicks": {"unit": "count", "aggregation": "sum", "definition": "Search Console clicks in the selected rows."},
    "gsc.impressions": {"unit": "count", "aggregation": "sum", "definition": "Search Console impressions in the selected rows."},
    "gsc.ctr": {"unit": "ratio", "aggregation": "clicks / impressions", "definition": "Clicks divided by impressions, not mean row CTR."},
    "gsc.position": {"unit": "position", "aggregation": "impression_weighted", "definition": "Impression-weighted row average position."},
    "ga4.sessions": {"unit": "count", "aggregation": "sum", "definition": "Sessions attributed to the selected dimensions and filters."},
    "ga4.keyEvents": {"unit": "count", "aggregation": "sum", "definition": "Configured key events; not necessarily qualified leads."},
    "ga4.totalRevenue": {
        "unit": "property_currency",
        "aggregation": "sum",
        "definition": "Revenue reported by the configured GA4 property.",
    },
    "psi.performance": {"unit": "score_0_100", "aggregation": "latest", "definition": "Lighthouse lab performance score for URL/device."},
    "psi.lcp": {"unit": "milliseconds", "aggregation": "latest", "definition": "Lighthouse largest contentful paint, lab measurement."},
    "psi.cls": {"unit": "ratio", "aggregation": "latest", "definition": "Lighthouse cumulative layout shift, lab measurement."},
    "psi.field_lcp": {"unit": "milliseconds", "aggregation": "latest", "definition": "CrUX 75th-percentile LCP from real Chrome users."},
    "psi.field_inp": {"unit": "milliseconds", "aggregation": "latest", "definition": "CrUX 75th-percentile INP from real Chrome users."},
    "psi.field_cls": {"unit": "ratio", "aggregation": "latest", "definition": "CrUX 75th-percentile CLS from real Chrome users."},
    "bing.clicks": {"unit": "count", "aggregation": "sum", "definition": "Bing Webmaster Tools daily clicks."},
    "bing.impressions": {"unit": "count", "aggregation": "sum", "definition": "Bing Webmaster Tools daily impressions."},
    "visibility.mention_rate": {
        "unit": "ratio",
        "aggregation": "mentioned answers / successful answers",
        "definition": "Sampled answer mention rate.",
    },
    "visibility.citation_rate": {
        "unit": "ratio",
        "aggregation": "citing answers / successful answers",
        "definition": "Sampled linked citation rate.",
    },
}
GBP_METRICS = {
    "BUSINESS_IMPRESSIONS_DESKTOP_MAPS",
    "BUSINESS_IMPRESSIONS_DESKTOP_SEARCH",
    "BUSINESS_IMPRESSIONS_MOBILE_MAPS",
    "BUSINESS_IMPRESSIONS_MOBILE_SEARCH",
    "BUSINESS_DIRECTION_REQUESTS",
    "CALL_CLICKS",
    "WEBSITE_CLICKS",
    "BUSINESS_BOOKINGS",
    "MESSAGING_CLICKS",
}
for _name in GBP_METRICS:
    METRIC_DICTIONARY[f"gbp.{_name}"] = {
        "unit": "count",
        "aggregation": "sum",
        "definition": f"Business Profile {_name.lower().replace('_', ' ')} for one location; not verified leads.",
    }
for _name, _metric in METRIC_DICTIONARY.items():
    _provider = "pagespeed" if _name.startswith("psi.") else _name.split(".")[0]
    _metric.update(
        source=CAPABILITIES[_provider]["docs"] if _provider in CAPABILITIES else "Approved answer observations and extraction evidence",
        formula=_metric["aggregation"],
        owner="Analytics / domain lead",
        cadence="per successful sync or observation import",
        window="explicit request period",
        limitations=CAPABILITIES[_provider]["gaps"]
        if _provider in CAPABILITIES
        else "Observed sample only; no causal or ranking guarantee.",
    )


class ProviderFailure(Exception):
    def __init__(self, state: str, message: str, retry_after_s: int = 0):
        super().__init__(message)
        self.state, self.retry_after_s = state, retry_after_s


class ProviderThrottle:
    """Conservative host budgets shared by clients in one worker process; bounded queueing."""

    INTERVALS = {
        "www.googleapis.com": 0.5,
        "analyticsdata.googleapis.com": 0.5,
        "businessprofileperformance.googleapis.com": 1.0,
        "mybusinessbusinessinformation.googleapis.com": 1.0,
        "oauth2.googleapis.com": 0.2,
    }

    def __init__(self, clock=time.monotonic):
        self.clock, self.next_at, self.lock = clock, {}, threading.Lock()

    def reserve(self, host):
        with self.lock:
            now = self.clock()
            wait = max(0, self.next_at.get(host, now) - now)
            if wait > 30:
                raise ProviderFailure("rate_limited", "Local provider request budget is busy; retry later", 30)
            self.next_at[host] = now + wait + self.INTERVALS.get(host, 1.0)
            return wait


_PROVIDER_THROTTLE = ProviderThrottle()


class AdapterHTTP:
    """HTTPS public-egress client, IP pinned with Host/SNI; redirects never receive credentials."""

    def __init__(self, *, transport=None, resolver=system_resolver, sleep=time.sleep, timeout=30.0, throttle=None):
        self.transport, self.timeout, self.clients = transport, timeout, {}
        self.resolver, self.sleep = resolver, sleep
        self.throttle = throttle or _PROVIDER_THROTTLE

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        for client in self.clients.values():
            client.close()
        self.clients.clear()

    def _client(self, hostname):
        # Separate pools keep TLS sessions from being reused for a different hostname at the same pinned IP.
        if hostname not in self.clients:
            self.clients[hostname] = httpx.Client(transport=self.transport, timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self.clients[hostname]

    def request(self, method, url, *, headers=None, json=None, params=None, auth=None, data=None, retry=None):
        p = urlsplit(url)
        if p.scheme != "https" or not p.hostname or p.username or p.password or p.port not in (None, 443):
            raise ProviderFailure("blocked", "Provider endpoint must be a public HTTPS URL on port 443")
        attempts = 3 if (retry if retry is not None else method.upper() == "GET") else 1
        for attempt in range(attempts):
            try:
                ip = resolve_public(p.hostname, 443, self.resolver)
                wait = self.throttle.reserve(p.hostname)
                if wait:
                    self.sleep(wait)
                host = f"[{ip}]" if ":" in ip else ip
                target = urlunsplit(("https", host, p.path or "/", p.query, ""))
                client = self._client(p.hostname)
                req = client.build_request(
                    method,
                    target,
                    headers={**(headers or {}), "Host": p.netloc},
                    json=json,
                    params=params,
                    data=data,
                    extensions={"sni_hostname": p.hostname},
                )
                response = client.send(req, stream=True, auth=auth)
                try:
                    buf = bytearray()
                    for chunk in response.iter_bytes(chunk_size=65536):
                        if len(buf) + len(chunk) > 10_000_000:
                            raise ProviderFailure("failed", "Provider response exceeds 10 MB")
                        buf.extend(chunk)
                    result = httpx.Response(response.status_code, headers=response.headers, content=bytes(buf), request=req)
                finally:
                    response.close()
            except UnsafeURL as exc:
                raise ProviderFailure("blocked", "Provider resolves to a non-public address") from exc
            except (httpx.HTTPError, OSError) as exc:
                if attempt + 1 < attempts:
                    self.sleep(2**attempt)
                    continue
                raise ProviderFailure("failed", "Provider network request failed; retry later") from exc
            if result.status_code == 429 or result.status_code >= 500:
                after = min(
                    int(result.headers.get("retry-after", "0")) if result.headers.get("retry-after", "").isdigit() else 2**attempt, 60
                )
                if attempt + 1 < attempts:
                    self.sleep(after)
                    continue
                raise ProviderFailure("rate_limited" if result.status_code == 429 else "failed", "Provider temporarily unavailable", after)
            if result.status_code == 401:
                raise ProviderFailure("expired", "Provider rejected the credential; reconnect")
            if result.status_code == 403:
                raise ProviderFailure("permission_missing", "Provider denied access; verify granted scopes and property permissions")
            if result.status_code >= 300:
                raise ProviderFailure("failed", f"Provider returned HTTP {result.status_code}; redirects are disabled")
            return result
        raise ProviderFailure("failed", "Provider request did not complete")


def _cipher() -> Fernet:
    raw = os.environ.get("SVE_CONNECTION_KEY")
    if raw:
        return Fernet(raw.encode())
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"sve-connections:" + get_settings().secret_key.encode()).digest()))


def encrypt_credentials(tenant_id, data: dict) -> str:
    return _cipher().encrypt(json.dumps({"tenant_id": str(tenant_id), "credentials": data}).encode()).decode()


def connection_secrets(connection: Connection) -> dict:
    if not connection.credentials_enc:
        return {}
    try:
        payload = json.loads(_cipher().decrypt(connection.credentials_enc.encode()))
    except (InvalidToken, ValueError) as exc:
        raise AppError(503, "Connection key cannot decrypt credentials; restore the configured encryption key") from exc
    if payload.get("tenant_id") != str(connection.tenant_id):
        raise AppError(403, "Credential tenant mismatch")
    return payload["credentials"]


def get_connection(db: Session, ctx, connection_id, *, provider=None, site_id=None) -> Connection:
    row = db.scalar(select(Connection).where(Connection.id == connection_id, Connection.tenant_id == ctx.tenant.id))
    if row is None or (provider and row.provider != provider) or (site_id and str(row.site_id) != str(site_id)):
        raise AppError(404, "Connection not found")
    return row


def require_connection(connection: Connection, required_scopes=()) -> None:
    if connection.revoked_at or connection.status == "disconnected":
        raise AppError(409, "Connection is disconnected")
    if connection.retry_after and connection.retry_after > utcnow():
        raise AppError(429, "Provider backoff is active; retry after the displayed time")
    if connection.expires_at and connection.expires_at <= utcnow():
        raise AppError(409, "Connection credential expired; refresh or reconnect")
    if not set(required_scopes) <= set(connection.granted_scopes):
        raise AppError(403, "Connection is missing required scopes")
    if not connection.credentials_enc:
        raise AppError(409, "Connection has no credential; connect the provider first")


def public_connection(c: Connection) -> dict:
    status = "expired" if c.expires_at and c.expires_at <= utcnow() and not c.revoked_at else c.status
    return {
        "id": c.id,
        "site_id": c.site_id,
        "provider": c.provider,
        "name": c.name,
        "config": redact(c.config),
        "granted_scopes": c.granted_scopes,
        "status": status,
        "expires_at": c.expires_at,
        "last_success_at": c.last_success_at,
        "last_attempt_at": c.last_attempt_at,
        "last_error": c.last_error,
        "retry_after": c.retry_after,
        "stale": c.last_success_at is None or c.last_success_at < utcnow() - timedelta(days=3),
        "credential_present": bool(c.credentials_enc),
    }


def _idempotency_lock(db, tenant_id, key):
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"measurement:{tenant_id}:{key}"})


def create_connection(db, ctx, site_id, provider, name, config, credentials, scopes, expires_at=None):
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    if expires_at is not None and expires_at.tzinfo is None:
        raise AppError(422, "Credential expiration must include a timezone")
    if provider not in CAPABILITIES:
        raise AppError(422, "Unsupported provider")
    for key in ("property", "base_url", "endpoint"):
        raw = config.get(key, "")
        if raw and isinstance(raw, str) and not raw.startswith("sc-domain:"):
            try:
                parts = urlsplit(raw)
                if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
                    raise AppError(
                        422, "Connection URLs must not contain user information, query parameters or fragments; use credential fields"
                    )
            except ValueError as exc:
                raise AppError(422, "Invalid connection URL") from exc
    if provider == "gsc":
        prop = config.get("property", "")
        if not (
            prop == f"sc-domain:{site.domain}" or (normalize_url(prop) and urlsplit(prop).hostname in {site.domain, f"www.{site.domain}"})
        ):
            raise AppError(422, "Search Console property must belong to this site")
        config = {"property": prop}
    elif provider == "ga4":
        if not str(config.get("property_id", "")).isdigit():
            raise AppError(422, "GA4 property_id must be numeric")
        config = {"property_id": str(config["property_id"])}
    elif provider == "gbp":
        if not str(config.get("location_id", "")).isdigit():
            raise AppError(422, "Business Profile location_id must be numeric")
        config = {"location_id": str(config["location_id"])}
    elif provider == "bing":
        u = normalize_url(config.get("site_url", ""))
        if not u or urlsplit(u).hostname not in {site.domain, f"www.{site.domain}"}:
            raise AppError(422, "Bing site_url must be this site's verified Bing Webmaster property")
        config = {"site_url": u}
    elif provider == "dataforseo":
        codes = config.get("location_codes") or {}
        if not isinstance(codes, dict) or len(codes) > 50 or not all(str(v).isdigit() for v in codes.values()):
            raise AppError(422, "location_codes must map country codes to numeric DataForSEO location codes")
        config = {"location_codes": {str(k).upper(): str(v) for k, v in codes.items()}}
    elif provider in ANSWER_ENGINE_PROVIDERS:
        model = str(config.get("model", "")).strip()
        codes = config.get("location_codes") or {}
        if not provider.startswith("dataforseo") and not 1 <= len(model) <= 100:
            raise AppError(422, "Set the exact provider model name for this answer engine")
        if not isinstance(codes, dict) or len(codes) > 50 or not all(str(v).isdigit() for v in codes.values()):
            raise AppError(422, "location_codes must map country codes to numeric provider location codes")
        config = {"model": model, "location_codes": {str(k).upper(): str(v) for k, v in codes.items()},
                  "device": "mobile" if config.get("device") == "mobile" else "desktop",
                  "max_tokens": min(max(int(config.get("max_tokens", 1500)), 256), 8000)}
    elif provider in ("wordpress", "webhook"):
        key = "base_url" if provider == "wordpress" else "endpoint"
        u = normalize_url(config.get(key, ""))
        if not u or urlsplit(u).scheme != "https" or urlsplit(u).port not in (None, 443):
            raise AppError(422, "A public HTTPS endpoint is required")
        if provider == "wordpress" and urlsplit(u).hostname not in {site.domain, f"www.{site.domain}"}:
            raise AppError(422, "WordPress endpoint must be on this site")
        config = {key: u.rstrip("/")}
    else:
        config = {}
    allowed_keys = {
        "gsc": {"access_token", "refresh_token"},
        "ga4": {"access_token", "refresh_token"},
        "gbp": {"access_token", "refresh_token"},
        "pagespeed": {"api_key"},
        "wordpress": {"username", "application_password"},
        "webhook": {"signing_secret"},
        "bing": {"api_key"},
        "dataforseo": {"login", "password"},
        "moz": {"access_id", "secret_key"},
        "ahrefs": {"api_key"},
        **{name: ANSWER_ENGINE_CREDENTIALS[name] for name in ANSWER_ENGINE_PROVIDERS},
    }[provider]
    if set(credentials) - allowed_keys or any(not isinstance(v, str) or len(v) > 10000 for v in credentials.values()):
        raise AppError(422, "Unexpected credential fields")
    allowed_scopes = set(CAPABILITIES[provider]["scopes"]) | set(CAPABILITIES[provider]["actions"])
    if set(scopes) - allowed_scopes:
        raise AppError(422, "Unsupported connection scope")
    c = Connection(
        tenant_id=ctx.tenant.id,
        site_id=site.id,
        provider=provider,
        name=name.strip(),
        config=config,
        credentials_enc=encrypt_credentials(ctx.tenant.id, credentials) if credentials else None,
        granted_scopes=scopes,
        expires_at=expires_at,
        created_by=ctx.user.id,
        status="unverified",
    )
    db.add(c)
    db.flush()
    tenancy.log(db, ctx, "connection.created", "connection", c.id, provider=provider, scopes=scopes)
    db.commit()
    return c


def rotate_connection(db, ctx, connection_id, credentials, scopes, expires_at=None):
    ctx.require("site.manage")
    c = get_connection(db, ctx, connection_id)
    if expires_at is not None and expires_at.tzinfo is None:
        raise AppError(422, "Credential expiration must include a timezone")
    if any(not isinstance(v, str) or len(v) > 10000 for v in credentials.values()):
        raise AppError(422, "Invalid credential value")
    if set(scopes) - (set(CAPABILITIES[c.provider]["scopes"]) | set(CAPABILITIES[c.provider]["actions"])):
        raise AppError(422, "Unsupported connection scope")
    c.credentials_enc, c.granted_scopes = encrypt_credentials(c.tenant_id, credentials), scopes
    c.expires_at, c.revoked_at, c.status, c.last_error, c.retry_after = expires_at, None, "unverified", None, None
    tenancy.log(db, ctx, "connection.rotated", "connection", c.id, scopes=scopes)
    db.commit()
    return c


def disconnect(db, ctx, c, http=None):
    ctx.require("site.manage")
    revocation = "local_only"
    if c.provider in GOOGLE_SCOPES:
        creds = connection_secrets(c)
        token = creds.get("refresh_token") or creds.get("access_token")
        if token:
            owned = http is None
            http = http or AdapterHTTP()
            try:
                http.request("POST", "https://oauth2.googleapis.com/revoke", data={"token": token}, retry=False)
                revocation = "provider_revoked"
            except ProviderFailure:
                revocation = "provider_revocation_failed_revoke_in_google_account"
            finally:
                if owned:
                    http.close()
    c.credentials_enc, c.status, c.revoked_at = None, "disconnected", utcnow()
    c.last_error = "Provider revocation could not be confirmed; revoke access in your Google account" if "failed" in revocation else None
    tenancy.log(db, ctx, "connection.disconnected", "connection", c.id, revocation=revocation)
    db.commit()


def _google_config():
    client = os.environ.get("SVE_GOOGLE_CLIENT_ID", "")
    secret = os.environ.get("SVE_GOOGLE_CLIENT_SECRET", "")
    redirect = os.environ.get("SVE_GOOGLE_REDIRECT_URI", "")
    if not client or not secret or not redirect:
        raise AppError(503, "Google OAuth client and registered redirect URI are not configured")
    return client, secret, redirect


def oauth_start(db, ctx, c):
    ctx.require("site.manage")
    if c.provider not in GOOGLE_SCOPES:
        raise AppError(422, "OAuth is supported for Google measurement providers")
    client, _, redirect = _google_config()
    # The authenticated browser callback can resolve tenant context before reading the RLS-protected state row.
    raw, verifier = f"{ctx.tenant.id}.{secrets.token_urlsafe(32)}", secrets.token_urlsafe(64)
    state = OAuthState(
        tenant_id=ctx.tenant.id,
        connection_id=c.id,
        user_id=ctx.user.id,
        state_hash=hashlib.sha256(raw.encode()).hexdigest(),
        verifier_enc=encrypt_credentials(ctx.tenant.id, {"verifier": verifier}),
        expires_at=utcnow() + timedelta(minutes=10),
    )
    db.add(state)
    db.commit()
    query = {
        "client_id": client,
        "redirect_uri": redirect,
        "response_type": "code",
        "access_type": "offline",
        "scope": GOOGLE_SCOPES[c.provider],
        "state": raw,
        "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode(),
        "code_challenge_method": "S256",
        "prompt": "consent",
    }
    return {"authorization_url": "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(query), "expires_at": state.expires_at}


def oauth_complete(db, ctx, c, state, code, http=None):
    ctx.require("site.manage")
    st = db.scalar(
        select(OAuthState)
        .where(
            OAuthState.tenant_id == ctx.tenant.id,
            OAuthState.connection_id == c.id,
            OAuthState.user_id == ctx.user.id,
            OAuthState.state_hash == hashlib.sha256(state.encode()).hexdigest(),
        )
        .with_for_update()
    )
    if not st or st.used_at or st.expires_at <= utcnow():
        raise AppError(400, "OAuth state is invalid, expired or already used")
    client, secret, redirect = _google_config()
    dummy = Connection(tenant_id=ctx.tenant.id, credentials_enc=st.verifier_enc)
    verifier = connection_secrets(dummy)["verifier"]
    st.used_at = utcnow()
    db.commit()  # a failed/uncertain exchange must not permit replay of a code
    owned = http is None
    http = http or AdapterHTTP()
    try:
        result = http.request(
            "POST",
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": client,
                "client_secret": secret,
                "redirect_uri": redirect,
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": verifier,
            },
            retry=False,
        ).json()
    except ProviderFailure as exc:
        raise AppError(502, str(exc)) from exc
    finally:
        if owned:
            http.close()
    if not result.get("access_token"):
        raise AppError(502, "OAuth response did not include an access token")
    c.credentials_enc = encrypt_credentials(c.tenant_id, {k: result[k] for k in ("access_token", "refresh_token") if k in result})
    c.granted_scopes = result.get("scope", "").split()
    c.expires_at = utcnow() + timedelta(seconds=int(result.get("expires_in", 3600)))
    c.status, c.revoked_at = "connected", None
    tenancy.log(db, ctx, "connection.oauth_completed", "connection", c.id, provider=c.provider)
    db.commit()
    return c


def refresh_google(db, c, http):
    creds = connection_secrets(c)
    if not c.expires_at or c.expires_at > utcnow() + timedelta(minutes=2):
        return
    if not creds.get("refresh_token"):
        raise ProviderFailure("expired", "Access token expired and no refresh token is available")
    client, secret, _ = _google_config()
    result = http.request(
        "POST",
        "https://oauth2.googleapis.com/token",
        data={"client_id": client, "client_secret": secret, "refresh_token": creds["refresh_token"], "grant_type": "refresh_token"},
        retry=False,
    ).json()
    if not result.get("access_token"):
        raise ProviderFailure("expired", "OAuth refresh did not return a credential")
    creds["access_token"] = result["access_token"]
    c.credentials_enc = encrypt_credentials(c.tenant_id, creds)
    c.expires_at = utcnow() + timedelta(seconds=int(result.get("expires_in", 3600)))
    if result.get("scope"):
        c.granted_scopes = result["scope"].split()
    db.flush()


def _date_window(request):
    try:
        start, end = date.fromisoformat(request["start_date"]), date.fromisoformat(request["end_date"])
    except (KeyError, ValueError, TypeError) as exc:
        raise AppError(422, "start_date and end_date must be ISO dates") from exc
    if end < start or (end - start).days > 366 or end > utcnow().date():
        raise AppError(422, "Date window must be ordered, at most 367 days and not in the future")
    return start, end


def fetch_metrics(c, request, http):
    """Return (normalised rows, provider metadata). Contract tests use an injected HTTP transport."""
    start, end = _date_window(request)
    creds = connection_secrets(c)
    if c.provider in GOOGLE_SCOPES and not creds.get("access_token"):
        raise AppError(409, "Google access token is missing; authorize or reconnect this source")
    points, metadata = (
        [],
        {
            "provider": c.provider,
            "complete": True,
            "permitted_use": {"connection_id": str(c.id), "granted_scopes": list(c.granted_scopes), "method": "official read API"},
            "geography": "Source dimensions where provided; otherwise provider aggregate, not an inferred location",
        },
    )
    headers = {"Authorization": f"Bearer {creds.get('access_token', '')}"}
    if c.provider == "gsc":
        require_connection(c, [GOOGLE_SCOPES["gsc"]])
        dims = request.get("dimensions", ["date", "page", "query", "country", "device"])
        if not dims or set(dims) - {"date", "page", "query", "country", "device", "searchAppearance"} or len(dims) != len(set(dims)):
            raise AppError(422, "Invalid Search Console dimensions")
        body = {
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "dimensions": dims,
            "type": request.get("search_type", "web"),
            "dataState": "final",
            "rowLimit": 25000,
        }
        if body["type"] not in {"web", "image", "video", "news", "discover", "googleNews"}:
            raise AppError(422, "Invalid Search Console search type")
        if request.get("dimension_filter_groups"):
            body["dimensionFilterGroups"] = request["dimension_filter_groups"]
        url = f"https://www.googleapis.com/webmasters/v3/sites/{quote(c.config['property'], safe='')}/searchAnalytics/query"
        for offset in range(0, 100000, 25000):
            result = http.request("POST", url, headers=headers, json={**body, "startRow": offset}, retry=True).json()
            rows = result.get("rows", [])
            for row in rows:
                dimensions = dict(zip(dims, row.get("keys", []), strict=True))
                day = date.fromisoformat(dimensions["date"]) if "date" in dimensions else start
                for name in ("clicks", "impressions", "ctr", "position"):
                    if name in row:
                        points.append(
                            {
                                "metric": f"gsc.{name}",
                                "value": float(row[name]),
                                "dimensions": dimensions,
                                "start": day,
                                "end": day if "date" in dimensions else end,
                            }
                        )
            if len(rows) < 25000:
                break
        else:
            metadata["complete"] = False
        metadata.update(
            aggregation=result.get("responseAggregationType"),
            quota="Google project/property quotas",
            limitations=[CAPABILITIES["gsc"]["gaps"], "All rows in this run share one dimension/filter definition."],
        )
    elif c.provider == "ga4":
        require_connection(c, [GOOGLE_SCOPES["ga4"]])
        dims = request.get("dimensions", ["date", "landingPagePlusQueryString", "sessionDefaultChannelGroup", "country"])
        metric_names = request.get("metrics", ["sessions", "keyEvents", "totalRevenue"])
        if set(dims) - {
            "date",
            "landingPagePlusQueryString",
            "sessionDefaultChannelGroup",
            "country",
            "language",
            "deviceCategory",
            "eventName",
            "sessionSourceMedium",
            "sessionSource",
            "sessionMedium",
            "sessionCampaignName",
            "sourceMedium",
        }:
            raise AppError(422, "Unsupported GA4 dimensions")
        if not metric_names or set(metric_names) - {"sessions", "keyEvents", "totalRevenue"}:
            raise AppError(422, "Unsupported GA4 metrics")
        body = {
            "dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
            "dimensions": [{"name": n} for n in dims],
            "metrics": [{"name": n} for n in metric_names],
            "limit": "10000",
            "returnPropertyQuota": True,
        }
        if request.get("dimension_filter"):
            body["dimensionFilter"] = request["dimension_filter"]
        url = f"https://analyticsdata.googleapis.com/v1beta/properties/{c.config['property_id']}:runReport"
        for offset in range(0, 100000, 10000):
            result = http.request("POST", url, headers=headers, json={**body, "offset": str(offset)}, retry=True).json()
            for row in result.get("rows", []):
                dimensions = dict(zip(dims, [v["value"] for v in row["dimensionValues"]], strict=True))
                day = datetime.strptime(dimensions["date"], "%Y%m%d").date() if "date" in dimensions else start
                for name, value in zip(metric_names, row["metricValues"], strict=True):
                    points.append(
                        {
                            "metric": f"ga4.{name}",
                            "value": float(value["value"]),
                            "dimensions": dimensions,
                            "start": day,
                            "end": day if "date" in dimensions else end,
                        }
                    )
            if offset + 10000 >= int(result.get("rowCount", 0)):
                break
        else:
            metadata["complete"] = False
        metadata.update(
            quota=result.get("propertyQuota", {}),
            reporting_metadata=result.get("metadata", {}),
            limitations=[CAPABILITIES["ga4"]["gaps"], "Key events are configured events, not verified sales or qualified leads."],
        )
    elif c.provider == "gbp":
        require_connection(c, [GOOGLE_SCOPES["gbp"]])
        names = request.get("metrics", ["CALL_CLICKS", "WEBSITE_CLICKS", "BUSINESS_DIRECTION_REQUESTS"])
        if not names or set(names) - GBP_METRICS:
            raise AppError(422, "Unsupported Business Profile metrics")
        params = [("dailyMetrics", name) for name in names]
        for label, day in (("start_date", start), ("end_date", end)):
            params.extend((f"dailyRange.{label}.{part}", str(getattr(day, part))) for part in ("year", "month", "day"))
        result = http.request(
            "GET",
            f"https://businessprofileperformance.googleapis.com/v1/locations/{c.config['location_id']}:fetchMultiDailyMetricsTimeSeries",
            headers=headers,
            params=params,
        ).json()
        for group in result.get("multiDailyMetricTimeSeries", []):
            for series in group.get("dailyMetricTimeSeries", []):
                name = series.get("dailyMetric")
                if name not in names:
                    continue
                dims = {"location_id": c.config["location_id"], "sub_entity": series.get("dailySubEntityType", {})}
                for point in series.get("timeSeries", {}).get("datedValues", []):
                    # Missing values are unavailable, never silently converted to zero.
                    if "value" not in point:
                        continue
                    day = date(**point["date"])
                    points.append({"metric": f"gbp.{name}", "value": float(point["value"]), "dimensions": dims, "start": day, "end": day})
        metadata.update(location_id=c.config["location_id"], limitations=[CAPABILITIES["gbp"]["gaps"]])
    elif c.provider == "pagespeed":
        require_connection(c)
        if not creds.get("api_key"):
            raise AppError(409, "PageSpeed API key is not configured")
        url = normalize_url(request.get("url", ""))
        strategy = request.get("strategy", "mobile")
        if not url or strategy not in {"mobile", "desktop"}:
            raise AppError(422, "PageSpeed requires a URL and mobile/desktop strategy")
        result = http.request(
            "GET",
            "https://www.googleapis.com/pagespeedonline/v5/runPagespeed",
            params={"url": url, "strategy": strategy},
            headers={"X-Goog-Api-Key": creds["api_key"]},
        ).json()
        lighthouse = result.get("lighthouseResult", {})
        dims = {"url": url, "device": strategy, "measurement": "lab"}
        score = lighthouse.get("categories", {}).get("performance", {}).get("score")
        if score is not None:
            points.append(
                {
                    "metric": "psi.performance",
                    "value": float(score) * 100,
                    "dimensions": dims,
                    "start": utcnow().date(),
                    "end": utcnow().date(),
                }
            )
        for metric, key in (("lcp", "largest-contentful-paint"), ("cls", "cumulative-layout-shift")):
            value = lighthouse.get("audits", {}).get(key, {}).get("numericValue")
            if value is not None:
                points.append(
                    {"metric": f"psi.{metric}", "value": float(value), "dimensions": dims, "start": utcnow().date(), "end": utcnow().date()}
                )
        field = result.get("loadingExperience") or {}
        field_dims = {"url": url, "device": strategy, "measurement": "field", "scope": field.get("id"),
                      "origin_fallback": bool(field.get("origin_fallback"))}
        for metric, key, scale in (("field_lcp", "LARGEST_CONTENTFUL_PAINT_MS", 1), ("field_inp", "INTERACTION_TO_NEXT_PAINT", 1),
                                   ("field_cls", "CUMULATIVE_LAYOUT_SHIFT_SCORE", 100)):
            value = (field.get("metrics", {}).get(key) or {}).get("percentile")
            if value is not None:  # CrUX reports CLS x100
                points.append({"metric": f"psi.{metric}", "value": float(value) / scale, "dimensions": field_dims,
                               "start": utcnow().date(), "end": utcnow().date()})
        metadata.update(
            lighthouse_version=lighthouse.get("lighthouseVersion"),
            analysis_time=result.get("analysisUTCTimestamp"),
            field_data=result.get("loadingExperience"),
            limitations=[CAPABILITIES["pagespeed"]["gaps"]],
        )
    elif c.provider == "bing":
        require_connection(c)
        result = http.request("GET", "https://ssl.bing.com/webmaster/api.svc/json/GetRankAndTrafficStats",
                              params={"siteUrl": c.config["site_url"], "apikey": creds.get("api_key", "")}, retry=True).json()
        for row in result.get("d") or []:
            m = re.search(r"/Date\((-?\d+)", str(row.get("Date", "")))
            if not m:
                continue
            day = datetime.fromtimestamp(int(m[1]) / 1000, UTC).date()
            if start <= day <= end:
                for name in ("Clicks", "Impressions"):
                    if row.get(name) is not None:
                        points.append({"metric": f"bing.{name.lower()}", "value": float(row[name]),
                                       "dimensions": {"site_url": c.config["site_url"]}, "start": day, "end": day})
        metadata.update(limitations=[CAPABILITIES["bing"]["gaps"]])
    else:
        raise AppError(422, "This connection does not provide numeric metric sync")
    if any(not math.isfinite(p["value"]) for p in points):
        raise ProviderFailure("failed", "Provider returned a non-finite metric")
    return points, metadata


def inspect_url(c, url, http) -> dict:
    """Search Console URL Inspection: Google's own index verdict for one URL in the connected property."""
    require_connection(c, [GOOGLE_SCOPES["gsc"]])
    target = normalize_url(url)
    if not target:
        raise AppError(422, "Enter an absolute URL inside the property")
    creds = connection_secrets(c)
    body = http.request("POST", "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect",
                        headers={"Authorization": f"Bearer {creds.get('access_token', '')}"},
                        json={"inspectionUrl": target, "siteUrl": c.config["property"]}).json()
    result = body.get("inspectionResult", {})
    index = result.get("indexStatusResult", {})
    return {"url": target, "verdict": index.get("verdict"), "coverage_state": index.get("coverageState"),
            "indexing_state": index.get("indexingState"), "robots_txt_state": index.get("robotsTxtState"),
            "page_fetch_state": index.get("pageFetchState"), "last_crawl_time": index.get("lastCrawlTime"),
            "crawled_as": index.get("crawledAs"), "google_canonical": index.get("googleCanonical"),
            "user_canonical": index.get("userCanonical"), "referring_urls": index.get("referringUrls", [])[:20],
            "sitemaps": index.get("sitemap", []), "rich_results": result.get("richResultsResult", {}).get("verdict"),
            "inspection_link": result.get("inspectionResultLink"), "checked_at": utcnow().isoformat(),
            "note": "Google's indexed-version data; it can lag the live page. Quota: about 2,000 inspections per property per day."}


def bing_submit_urls(c, urls: list[str], http) -> dict:
    require_connection(c)
    clean = [u for u in (normalize_url(x) for x in urls[:500]) if u and urlsplit(u).hostname == urlsplit(c.config["site_url"]).hostname]
    if not clean:
        raise AppError(422, "No URLs on this Bing property")
    key = connection_secrets(c).get("api_key", "")
    http.request("POST", "https://ssl.bing.com/webmaster/api.svc/json/SubmitUrlBatch", params={"apikey": key},
                 json={"siteUrl": c.config["site_url"], "urlList": clean})
    return {"submitted": len(clean), "submitted_at": utcnow().isoformat(),
            "note": "Submission requests crawling; it does not guarantee indexing."}


def queue_sync(db, ctx, c, request, key):
    ctx.require("site.manage")
    _date_window(request)
    if c.provider not in {"gsc", "ga4", "gbp", "pagespeed", "bing"}:
        raise AppError(422, "Provider does not support metric sync")
    if c.revoked_at:
        raise AppError(409, "Connection is disconnected")
    _idempotency_lock(db, ctx.tenant.id, f"sync:{c.id}:{key}")
    old = db.scalar(select(SyncRun).where(SyncRun.connection_id == c.id, SyncRun.idempotency_key == key))
    if old:
        if old.request != request:
            raise AppError(409, "Idempotency key was already used for a different request")
        return old
    site = tenancy.get_site(db, ctx, c.site_id)
    if c.provider == "pagespeed":
        u = normalize_url(request.get("url", ""))
        if not u or urlsplit(u).hostname not in {site.domain, f"www.{site.domain}"}:
            raise AppError(422, "PageSpeed URL must belong to the connected site")
    run = SyncRun(tenant_id=ctx.tenant.id, connection_id=c.id, requested_by=ctx.user.id, request=request, idempotency_key=key)
    db.add(run)
    db.flush()
    from .jobs import enqueue

    enqueue(
        db,
        "integration_sync",
        {"sync_run_id": str(run.id), "site_id": str(c.site_id)},
        tenant_id=ctx.tenant.id,
        key=f"integration-sync:{run.id}",
    )
    tenancy.log(db, ctx, "sync.queued", "sync_run", run.id, provider=c.provider)
    db.commit()
    return run


def execute_sync(db, run, c, http=None):
    if run.state in ("succeeded", "partial"):
        return run.state
    run.state, c.last_attempt_at = "running", utcnow()
    db.commit()
    owned = http is None
    http = http or AdapterHTTP()
    try:
        if c.provider in GOOGLE_SCOPES and not c.revoked_at:
            refresh_google(db, c, http)
        rows, metadata = fetch_metrics(c, run.request, http)
        filters = {k: v for k, v in run.request.items() if k not in {"start_date", "end_date"}}
        now = utcnow()
        for row in rows:
            identity = [row["metric"], row["start"].isoformat(), row["end"].isoformat(), row["dimensions"], filters]
            fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
            values = dict(
                id=uuid.uuid4(),
                tenant_id=run.tenant_id,
                site_id=c.site_id,
                connection_id=c.id,
                sync_run_id=run.id,
                fingerprint=fingerprint,
                metric=row["metric"],
                value=row["value"],
                unit=METRIC_DICTIONARY[row["metric"]]["unit"],
                period_start=row["start"],
                period_end=row["end"],
                dimensions=row["dimensions"],
                filters=filters,
                source=CAPABILITIES[c.provider]["docs"],
                retrieved_at=now,
                limitations=metadata.get("limitations", []),
            )
            stmt = insert(MetricPoint).values(**values)
            db.execute(
                stmt.on_conflict_do_update(
                    index_elements=["connection_id", "fingerprint"],
                    set_={k: v for k, v in values.items() if k not in {"id", "tenant_id", "connection_id", "fingerprint"}},
                )
            )
        run.row_count, run.source_metadata = len(rows), metadata
        run.state, run.finished_at, run.error = "succeeded" if metadata.get("complete") else "partial", now, None
        c.last_success_at, c.status, c.last_error, c.retry_after = now, "connected", None, None
        audit.record(
            db,
            c.tenant_id,
            "sync.finished",
            actor_type="service",
            actor_id="integrations",
            object_type="sync_run",
            object_id=run.id,
            detail={"state": run.state, "points": len(rows), "provider": c.provider},
        )
        db.commit()
        return run.state
    except (ProviderFailure, AppError, ValueError, KeyError, TypeError) as exc:
        db.rollback()
        state = exc.state if isinstance(exc, ProviderFailure) else "failed"
        safe_error = str(exc) if isinstance(exc, (ProviderFailure, AppError)) else "Provider response did not match its documented contract"
        run.state, run.error, run.finished_at = state, safe_error, utcnow()
        c.status, c.last_error = state, safe_error
        c.retry_after = (
            utcnow() + timedelta(seconds=max(60, exc.retry_after_s))
            if isinstance(exc, ProviderFailure) and state == "rate_limited"
            else None
        )
        audit.record(
            db,
            c.tenant_id,
            "sync.failed",
            actor_type="service",
            actor_id="integrations",
            object_type="sync_run",
            object_id=run.id,
            detail={"state": state, "provider": c.provider},
        )
        db.commit()
        return "failed"
    finally:
        if owned:
            http.close()


def wordpress_snapshot(c, resource_id, resource="pages", http=None):
    if c.provider != "wordpress" or resource not in {"pages", "posts"} or not str(resource_id).isdigit():
        raise AppError(422, "Invalid WordPress resource")
    require_connection(c, [f"{resource}.read"])
    creds = connection_secrets(c)
    if not creds.get("username") or not creds.get("application_password"):
        raise AppError(409, "WordPress application password is not configured")
    owned = http is None
    http = http or AdapterHTTP()
    try:
        result = http.request(
            "GET",
            f"{c.config['base_url']}/wp-json/wp/v2/{resource}/{resource_id}",
            params={"context": "edit"},
            auth=(creds["username"], creds["application_password"]),
        ).json()
        return {
            "resource": resource,
            "id": result["id"],
            "link": result.get("link"),
            "modified_gmt": result.get("modified_gmt"),
            "status": result.get("status"),
            "title": result.get("title", {}).get("raw"),
            "content": result.get("content", {}).get("raw"),
            "excerpt": result.get("excerpt", {}).get("raw"),
            "retrieved_at": utcnow().isoformat(),
        }
    finally:
        if owned:
            http.close()


def business_profile_snapshot(c, http=None):
    if c.provider != "gbp":
        raise AppError(422, "A Business Profile connection is required")
    require_connection(c, [GOOGLE_SCOPES["gbp"]])
    owned = http is None
    http = http or AdapterHTTP()
    try:
        result = http.request(
            "GET",
            f"https://mybusinessbusinessinformation.googleapis.com/v1/locations/{c.config['location_id']}",
            headers={"Authorization": f"Bearer {connection_secrets(c)['access_token']}"},
            params={"readMask": "name,title,phoneNumbers,storefrontAddress,websiteUri,regularHours,categories,serviceArea"},
        ).json()
        return {
            "profile": result,
            "retrieved_at": utcnow().isoformat(),
            "source": "https://developers.google.com/my-business/reference/businessinformation/rest/v1/locations/get",
            "connection_id": str(c.id),
        }
    finally:
        if owned:
            http.close()


def _scoped(db, ctx, model, object_id):
    obj = db.scalar(select(model).where(model.id == object_id, model.tenant_id == ctx.tenant.id))
    if obj is None:
        raise AppError(404, "Not found")
    return obj


def create_benchmark(db, ctx, site_id, name, brands, methods, schedule_days=None):
    ctx.require("site.manage")
    tenancy.get_site(db, ctx, site_id)
    if not brands or len(brands) > 20 or sum(bool(b.get("client")) for b in brands) != 1:
        raise AppError(422, "Define exactly one client brand and up to 19 competitors")
    names = set()
    for b in brands:
        if not b.get("name") or b["name"].casefold() in names or len(b["name"]) > 200:
            raise AppError(422, "Brand names must be unique and nonempty")
        names.add(b["name"].casefold())
        if not b.get("domains") or len(b.get("aliases", [])) > 20:
            raise AppError(422, "Each brand needs domains and at most 20 aliases")
        for domain in b["domains"]:
            if not isinstance(domain, str) or "/" in domain or ":" in domain or "." not in domain:
                raise AppError(422, "Use bare brand domain names")
    if not methods or len(methods) > 20:
        raise AppError(422, "Define the permitted observation interfaces")
    for method in methods:
        if not all(method.get(k) for k in ("platform", "method", "terms_url", "authorization_basis")):
            raise AppError(422, "Each interface needs platform, method, terms URL and authorization basis")
        if not normalize_url(method["terms_url"]) or not 1 <= int(method.get("retention_days", 30)) <= 365:
            raise AppError(422, "Invalid terms URL or retention period")
    if schedule_days is not None and not 1 <= schedule_days <= 90:
        raise AppError(422, "Sample cadence must be 1-90 days")
    row = Benchmark(tenant_id=ctx.tenant.id, site_id=site_id, name=name, brands=brands, methods=methods, schedule_days=schedule_days)
    db.add(row)
    db.flush()
    tenancy.log(db, ctx, "benchmark.created", "benchmark", row.id, brands=len(brands), interfaces=len(methods))
    db.commit()
    return row


def add_query(db, ctx, benchmark_id, data):
    ctx.require("site.manage")
    bench = _scoped(db, ctx, Benchmark, benchmark_id)
    if bench.state != "draft":
        raise AppError(409, "Approved query sets are immutable; create a new benchmark version")
    query = data.get("query", "").strip()
    if not query or len(query) > 2000 or not data.get("country") or not data.get("language") or not data.get("intent"):
        raise AppError(422, "Query, intent, country and language are required")
    if not 0 < float(data.get("weight", 1)) <= 100:
        raise AppError(422, "Query weight must be greater than zero and at most 100")
    payload = {k: data.get(k, "") for k in ("intent", "country", "language", "region", "audience", "product", "funnel_stage")}
    fingerprint = hashlib.sha256(json.dumps([query, payload], sort_keys=True).encode()).hexdigest()
    _idempotency_lock(db, ctx.tenant.id, f"query:{bench.id}:{fingerprint}")
    old = db.scalar(select(BenchmarkQuery).where(BenchmarkQuery.benchmark_id == bench.id, BenchmarkQuery.fingerprint == fingerprint))
    if old:
        return old
    row = BenchmarkQuery(
        tenant_id=ctx.tenant.id, benchmark_id=bench.id, fingerprint=fingerprint, query=query, weight=float(data.get("weight", 1)), **payload
    )
    db.add(row)
    db.flush()
    tenancy.log(db, ctx, "benchmark.query_added", "benchmark", bench.id, query_id=str(row.id))
    db.commit()
    return row


def approve_benchmark(db, ctx, benchmark_id, rationale):
    ctx.require("site.manage")
    bench = _scoped(db, ctx, Benchmark, benchmark_id)
    if not rationale.strip():
        raise AppError(422, "Record the representativeness and access review rationale")
    if not db.scalar(select(BenchmarkQuery.id).where(BenchmarkQuery.benchmark_id == bench.id).limit(1)):
        raise AppError(422, "A benchmark needs at least one query")
    bench.state, bench.approved_at, bench.approved_by = "approved", utcnow(), ctx.user.id
    tenancy.log(db, ctx, "benchmark.approved", "benchmark", bench.id, rationale=rationale)
    db.commit()
    return bench


_POSITIVE = re.compile(r"\b(recommend(?:ed|s)?|best|top|leading|excellent|great|trusted|reliable|popular|favou?rite|"
                       r"standout|well[- ]regarded|highly rated|strong choice|go-to)\b", re.I)
_NEGATIVE = re.compile(r"\b(avoid|poor|worst|complaints?|lawsuits?|scam|unreliable|overpriced|expensive|issues|problems|"
                       r"critici[sz]ed|downside|drawbacks?|not recommended|outdated|slow)\b", re.I)
_RECOMMEND = re.compile(r"\b(recommend|suggest|consider|try|go with|best (?:option|choice|pick)|top pick|you (?:can|could|should) use)\b",
                        re.I)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")
_LIST_ITEM = re.compile(r"\s*(?:[-*•]|\d+[.)])\s")
ASSESSMENT_METHOD = ("Lexical cue candidates in sentences that mention the brand; negation, sarcasm and comparisons are not "
                     "understood. Candidates never replace the reviewed sentiment/recommendation fields.")


def assess_mentions(answer: str, mentions: list[dict]) -> dict:
    """Disclosed lexical sentiment/recommendation candidates for one brand's mention sentences."""
    sentences = [m.group().strip() for m in _SENTENCE.finditer(answer) if any(m.start() <= x["start"] < m.end() for x in mentions)]
    pos = sum(len(_POSITIVE.findall(x)) for x in sentences)
    neg = sum(len(_NEGATIVE.findall(x)) for x in sentences)
    listed = any(_LIST_ITEM.match(answer[answer.rfind("\n", 0, x["start"]) + 1:x["start"]] + " ") for x in mentions)
    recommended = bool(sentences) and (any(_RECOMMEND.search(x) for x in sentences) or (listed and pos > neg))
    label = "not_mentioned" if not sentences else "mixed" if pos and neg else "positive" if pos else "negative" if neg else "neutral"
    rec = "not_mentioned" if not sentences else "recommended" if recommended else "not_recommended"
    return {"sentiment_candidate": label, "recommendation_candidate": rec, "cue_counts": {"positive": pos, "negative": neg},
            "evidence_sentences": sentences[:5], "listed": listed}


_MARKDOWN_LINK = re.compile(r"\[[^\]]+\]\((https?://[^\s)]+)\)")
_BARE_URL = re.compile(r"https?://[^\s<>\[\]\"']+")


def extract_answer(answer, brands, citations=None):
    """Conservative deterministic extraction: mentions, links and recommendation are distinct."""
    found = []
    for item in citations or []:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            raise AppError(422, "Citations must contain a URL")
        u = normalize_url(item["url"])
        if u:
            found.append({"url": u, "kind": item.get("kind", "source_reference"), "origin": "provider_metadata"})
    for match in _MARKDOWN_LINK.finditer(answer):
        u = normalize_url(match[1])
        if u:
            found.append({"url": u, "kind": "linked_citation", "origin": "answer_markdown"})
    for match in _BARE_URL.finditer(answer):
        u = normalize_url(match[0].rstrip(".,;:!)"))
        if u and not any(x["url"] == u for x in found):
            found.append({"url": u, "kind": "source_reference", "origin": "answer_text"})
    unique = {}
    for item in found:
        if item["kind"] not in {"linked_citation", "source_reference"}:
            raise AppError(422, "Citation kind must be linked_citation or source_reference")
        key = item["url"]
        if key not in unique or item["kind"] == "linked_citation":
            unique[key] = {**item, "verification": {"state": "not_checked"}}
    records = []
    # A domain occurring only in a URL is a source reference, not a textual brand mention.
    mention_text = _BARE_URL.sub(lambda m: " " * len(m.group()), answer)
    for brand in brands:
        aliases = [brand["name"], *brand.get("aliases", [])]
        mentions = []
        for alias in aliases:
            if not isinstance(alias, str) or not alias.strip():
                continue
            for match in re.finditer(r"(?<!\w)" + re.escape(alias.strip()) + r"(?!\w)", mention_text, re.I):
                mentions.append(
                    {
                        "text": match.group(),
                        "start": match.start(),
                        "end": match.end(),
                        "context": answer[max(0, match.start() - 80) : match.end() + 80],
                    }
                )
        links = []
        domains = [d.lower().removeprefix("www.") for d in brand["domains"]]
        for item in unique.values():
            host = (urlsplit(item["url"]).hostname or "").lower().removeprefix("www.")
            if any(host == d or host.endswith("." + d) for d in domains):
                links.append(item["url"])
        records.append(
            {
                "brand": brand["name"],
                "client": bool(brand.get("client")),
                "mentioned": bool(mentions),
                "mentions": mentions[:100],
                "source_urls": links,
                "citation_urls": [u for u in links if unique[u]["kind"] == "linked_citation"],
                "recommendation": "not_assessed",
                "sentiment": "not_assessed",
                "factual_accuracy": "not_reviewed",
                "first_offset": min((x["start"] for x in mentions), default=None),
                "assessment": {**assess_mentions(answer, mentions), "method": ASSESSMENT_METHOD, "review_required": True},
            }
        )
    order = sorted((r for r in records if r["mentioned"]), key=lambda r: r["first_offset"])
    for r in records:
        r["mention_position"] = next((i + 1 for i, x in enumerate(order) if x is r), None)
        r.pop("first_offset")
    return {
        "version": "deterministic-1.1",
        "confidence": "exact alias/domain matching; entity ambiguity requires review",
        "brands": records,
        "citations": list(unique.values()),
        "answer_hash": hashlib.sha256(answer.encode()).hexdigest(),
    }


def import_observation(db, ctx, benchmark_id, data):
    ctx.require("site.manage")
    bench = _scoped(db, ctx, Benchmark, benchmark_id)
    if bench.state != "approved":
        raise AppError(409, "Approve the benchmark and observation access before importing results")
    query = _scoped(db, ctx, BenchmarkQuery, data["query_id"])
    if query.benchmark_id != bench.id:
        raise AppError(404, "Query not found in this benchmark")
    if data["exact_query"] != query.query:
        raise AppError(422, "The observed prompt must exactly match the approved query")
    method = next((m for m in bench.methods if m["platform"] == data["platform"] and m["method"] == data["method"]), None)
    if method is None:
        raise AppError(422, "Observation method is not approved for this benchmark")
    context = data["context"]
    if any(context.get(k) != getattr(query, k) for k in ("country", "language", "region")):
        raise AppError(422, "Observation country, language and region must match the query")
    when = data["observed_at"]
    if when.tzinfo is None or when > utcnow() + timedelta(minutes=5):
        raise AppError(422, "Use a timezone-aware observation time that is not in the future")
    _idempotency_lock(db, ctx.tenant.id, f"observation:{bench.id}:{data['external_id']}")
    old = db.scalar(
        select(VisibilityObservation).where(
            VisibilityObservation.benchmark_id == bench.id, VisibilityObservation.external_id == data["external_id"]
        )
    )
    if old:
        incoming_hash = hashlib.sha256((data.get("answer") or "").encode()).hexdigest()
        if (
            old.query_id != query.id
            or old.platform != data["platform"]
            or old.observed_at != when
            or old.method != data["method"]
            or old.state != data["state"]
            or (old.state == "succeeded" and old.extraction.get("answer_hash") != incoming_hash)
        ):
            raise AppError(409, "Observation external_id was already used for a different observation")
        return old
    state, answer = data["state"], data.get("answer") or ""
    if state == "succeeded" and (not answer.strip() or not data.get("evidence_url") or not data.get("model_version")):
        raise AppError(422, "Successful observations require answer evidence, source reference and model/product version")
    if state != "succeeded" and not data.get("error"):
        raise AppError(422, "Failed, blocked or absent observations must state the reason")
    extraction = extract_answer(answer, bench.brands, data.get("citations", [])) if state == "succeeded" else {}
    row = VisibilityObservation(
        tenant_id=ctx.tenant.id,
        benchmark_id=bench.id,
        query_id=query.id,
        external_id=data["external_id"],
        platform=data["platform"],
        method=data["method"],
        model_version=data.get("model_version", "unknown"),
        run_label=data["run_label"],
        state=state,
        context={**context, "exact_query": query.query, "benchmark_version": bench.version},
        evidence_url=data.get("evidence_url", ""),
        answer=answer or None,
        extraction=extraction,
        error=data.get("error"),
        observed_at=when,
        retained_until=when + timedelta(days=int(method.get("retention_days", 30))),
    )
    if row.retained_until <= utcnow():
        row.answer = None
        row.context = {k: value for k, value in row.context.items() if k != "search_queries"}
        for brand in row.extraction.get("brands", []):
            brand["mentions"] = []
    db.add(row)
    db.flush()
    tenancy.log(db, ctx, "visibility.imported", "observation", row.id, state=state, platform=row.platform, method=row.method)
    if state == "succeeded":
        from .execution import meter_usage

        meter_usage(db, ctx.tenant.id, "tracked_queries", 1, source="authorized_evidence_import", key=f"observation:{row.id}")
    db.commit()
    return row


def verify_citations(db, ctx, observation_id, fetcher):
    ctx.require("site.manage")
    obs = _scoped(db, ctx, VisibilityObservation, observation_id)
    extraction = json.loads(json.dumps(obs.extraction))
    for citation in extraction.get("citations", [])[:50]:
        response = fetcher.follow(citation["url"], max_bytes=50000)
        citation["verification"] = {
            "state": "reachable" if response.status == 200 else "failed",
            "status": response.status,
            "final_url": response.url,
            "domain": urlsplit(response.url).hostname,
            "checked_at": utcnow().isoformat(),
            "error": response.error,
            "relevance": "requires_human_review",
        }
        if response.status == 200:
            citation["verification"]["page_evidence"] = citation_page_evidence(response, obs.context.get("exact_query", ""))
    obs.extraction = extraction
    tenancy.log(db, ctx, "visibility.citations_checked", "observation", obs.id)
    db.commit()
    return obs


def citation_page_evidence(response, query):
    """A disclosed lexical relevance signal, never a factual or semantic verification claim."""
    title, text = "", ""
    try:
        doc = lxml_html.fromstring(response.body)
        for node in doc.xpath("//script|//style|//nav|//footer"):
            node.drop_tree()
        title = " ".join(doc.xpath("//title/text()"))[:300]
        text = " ".join(doc.itertext())
    except (ValueError, TypeError, etree.ParserError):
        text = response.body.decode("utf-8", errors="replace")
    text = re.sub(r"\s+", " ", text).strip()
    terms = sorted(
        set(re.findall(r"\w{3,}", query.casefold())) - {"the", "and", "for", "what", "which", "where", "how", "are", "with", "best"}
    )
    matched = [term for term in terms if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, re.I)]
    return {
        "title": title,
        "excerpt": text[:500],
        "content_hash": hashlib.sha256(response.body).hexdigest(),
        "method": "query_term_overlap",
        "query_terms": terms,
        "matched_terms": matched,
        "overlap": len(matched) / len(terms) if terms else None,
        "truncated": response.truncated,
        "limitation": "Lexical overlap is a review aid, not proof that a cited page supports the answer.",
    }


def review_citation(db, ctx, observation_id, url, relevance, rationale):
    ctx.require("finding.triage")
    obs = _scoped(db, ctx, VisibilityObservation, observation_id)
    if relevance not in {"relevant", "irrelevant", "uncertain"} or not rationale.strip():
        raise AppError(422, "Citation review needs relevance and supporting rationale")
    extracted = json.loads(json.dumps(obs.extraction))
    citation = next((c for c in extracted.get("citations", []) if c["url"] == url), None)
    if not citation:
        raise AppError(404, "Citation not found in this observation")
    citation["relevance_review"] = {
        "result": relevance,
        "rationale": rationale,
        "reviewer": str(ctx.user.id),
        "reviewed_at": utcnow().isoformat(),
    }
    obs.extraction = extracted
    tenancy.log(db, ctx, "visibility.citation_reviewed", "observation", obs.id, url=url, relevance=relevance)
    db.commit()
    return obs


def review_brand_assessment(db, ctx, observation_id, brand, sentiment, recommendation, rationale):
    """Human decision that replaces not_assessed; the lexical candidate stays alongside for audit."""
    ctx.require("finding.triage")
    obs = _scoped(db, ctx, VisibilityObservation, observation_id)
    valid = sentiment in {"positive", "neutral", "mixed", "negative"} and recommendation in {"recommended", "not_recommended"}
    if not valid or not rationale.strip():
        raise AppError(422, "Review needs sentiment, recommendation and rationale")
    extracted = json.loads(json.dumps(obs.extraction))
    record = next((b for b in extracted.get("brands", []) if b["brand"] == brand and b.get("mentioned")), None)
    if record is None:
        raise AppError(404, "Brand is not mentioned in this observation")
    record.update(sentiment=sentiment, recommendation=recommendation,
                  assessment_review={"rationale": rationale, "reviewer": str(ctx.user.id), "reviewed_at": utcnow().isoformat()})
    obs.extraction = extracted
    tenancy.log(db, ctx, "visibility.assessment_reviewed", "observation", obs.id, brand=brand, sentiment=sentiment,
                recommendation=recommendation)
    db.commit()
    return obs


def review_observation(db, ctx, observation_id, accuracy, rationale, evidence_refs):
    ctx.require("finding.triage")
    obs = _scoped(db, ctx, VisibilityObservation, observation_id)
    if accuracy not in {"accurate", "inaccurate", "mixed", "uncertain"} or not rationale.strip() or not evidence_refs:
        raise AppError(422, "Review needs accuracy, rationale and factual source references")
    obs.accuracy_review = {
        "result": accuracy,
        "rationale": rationale,
        "evidence_refs": evidence_refs,
        "reviewer": str(ctx.user.id),
        "reviewed_at": utcnow().isoformat(),
    }
    tenancy.log(db, ctx, "visibility.reviewed", "observation", obs.id, result=accuracy)
    db.commit()
    return obs


def summarize_observations(observations, queries, brands):
    """Group by comparable interface/locale/model; count failed observations in coverage only."""
    groups = defaultdict(list)
    query_map = {str(q.id): q for q in queries}
    for o in observations:
        key = (o.platform, o.method, o.model_version, o.context.get("country"), o.context.get("language"), o.context.get("region", ""))
        groups[key].append(o)
    output = []
    for key, rows in sorted(groups.items()):
        success = [o for o in rows if o.state == "succeeded"]
        expected_queries = {str(q.id) for q in queries if (q.country, q.language, q.region) == key[3:]}
        sampled = {str(o.query_id) for o in success}
        results, all_mentions, all_citations = {}, 0, 0
        for b in brands:
            records = [(o, next((x for x in o.extraction.get("brands", []) if x["brand"] == b["name"]), {})) for o in success]
            mentions = sum(bool(x.get("mentioned")) for _, x in records)
            citations = sum(bool(x.get("citation_urls")) for _, x in records)
            refs = sum(bool(x.get("source_urls")) for _, x in records)
            denominator = len(success)
            assessed = [x.get("assessment", {}) for _, x in records if x.get("mentioned")]
            positions = [x["mention_position"] for _, x in records if x.get("mention_position")]
            weights = [(query_map[str(o.query_id)].weight, x) for o, x in records if str(o.query_id) in query_map]
            weight_total = sum(w for w, _ in weights)
            results[b["name"]] = {
                "client": bool(b.get("client")),
                "mention_answers": mentions,
                "citation_answers": citations,
                "source_reference_answers": refs,
                "denominator_successful_answers": denominator,
                "mention_rate": mentions / denominator if denominator else None,
                "citation_rate": citations / denominator if denominator else None,
                "source_reference_rate": refs / denominator if denominator else None,
                "weighted_mention_rate": sum(w for w, x in weights if x.get("mentioned")) / weight_total if weight_total else None,
                "average_mention_position": round(sum(positions) / len(positions), 2) if positions else None,
                "first_position_answers": positions.count(1),
                "sentiment_candidates": {k: sum(a.get("sentiment_candidate") == k for a in assessed)
                                         for k in ("positive", "neutral", "mixed", "negative")},
                "recommended_candidate_answers": sum(a.get("recommendation_candidate") == "recommended" for a in assessed),
                "reviewed_sentiment": dict(Counter(x["sentiment"] for _, x in records
                                                   if x.get("mentioned") and x.get("sentiment") != "not_assessed")),
                "reviewed_recommendation": dict(Counter(x["recommendation"] for _, x in records
                                                        if x.get("mentioned") and x.get("recommendation") != "not_assessed")),
            }
            all_mentions += mentions
            all_citations += citations
        for value in results.values():
            value["mention_share"] = value["mention_answers"] / all_mentions if all_mentions else None
            value["citation_share"] = value["citation_answers"] / all_citations if all_citations else None
            value["share_denominators"] = {"all_defined_brand_mentions": all_mentions, "all_defined_brand_citations": all_citations}
        domains = Counter((c.get("verification", {}).get("domain") or urlsplit(c["url"]).hostname or "").removeprefix("www.")
                          for o in success for c in o.extraction.get("citations", []))
        owners = {d.lower().removeprefix("www."): b["name"] for b in brands for d in b["domains"]}
        citation_sources = [{"domain": d, "answers_citing": n,
                             "owner": next((owners[k] for k in owners if d == k or d.endswith("." + k)), "third_party")}
                            for d, n in domains.most_common(25) if d]
        repeats = defaultdict(list)
        for o in success:
            repeats[str(o.query_id)].append(o)
        client_names = {b["name"] for b in brands if b.get("client")}
        gaps, source_gaps, matchups = [], Counter(), defaultdict(Counter)
        for qid, samples in repeats.items():
            question = query_map.get(qid)
            missed, rivals = 0, Counter()
            for sample in samples:
                mentioned = {b["brand"]: b.get("mention_position") for b in sample.extraction.get("brands", []) if b.get("mentioned")}
                client_positions = [position for name, position in mentioned.items() if name in client_names and position]
                rival_names = mentioned.keys() - client_names
                for name in rival_names:
                    if client_positions and mentioned[name]:
                        matchups[name]["compared"] += 1
                        if min(client_positions) < mentioned[name]:
                            matchups[name]["client_first"] += 1
                if client_names.intersection(mentioned) or not rival_names:
                    continue
                missed += 1
                rivals.update(rival_names)
                source_gaps.update({c["url"] for c in sample.extraction.get("citations", []) if c["kind"] == "linked_citation"})
            if missed and question:
                gaps.append({"query": question.query, "funnel_stage": question.funnel_stage, "missed": missed,
                             "sampled": len(samples), "rivals": sorted(rivals), "priority": question.weight * missed / len(samples)})
        gaps.sort(key=lambda gap: (-gap["priority"], gap["query"]))
        diffs = []
        for qid, samples in repeats.items():
            samples.sort(key=lambda o: o.observed_at)
            if len(samples) > 1:
                first, last = samples[0], samples[-1]
                before_links = {c["url"] for c in first.extraction.get("citations", []) if c["kind"] == "linked_citation"}
                after_links = {c["url"] for c in last.extraction.get("citations", []) if c["kind"] == "linked_citation"}
                before_mentions = {b["brand"] for b in first.extraction.get("brands", []) if b.get("mentioned")}
                after_mentions = {b["brand"] for b in last.extraction.get("brands", []) if b.get("mentioned")}
                diffs.append(
                    {
                        "query_id": qid,
                        "samples": len(samples),
                        "unique_answers": len({o.extraction.get("answer_hash") for o in samples}),
                        "changed_between_first_and_last": samples[0].extraction.get("answer_hash")
                        != samples[-1].extraction.get("answer_hash"),
                        "first": samples[0].observed_at,
                        "last": samples[-1].observed_at,
                        "first_run": getattr(first, "run_label", ""),
                        "last_run": getattr(last, "run_label", ""),
                        "citations_added": sorted(after_links - before_links),
                        "citations_removed": sorted(before_links - after_links),
                        "brand_mentions_added": sorted(after_mentions - before_mentions),
                        "brand_mentions_removed": sorted(before_mentions - after_mentions),
                    }
                )
        output.append(
            {
                "platform": key[0],
                "method": key[1],
                "model_version": key[2],
                "country": key[3],
                "language": key[4],
                "region": key[5],
                "observations": len(rows),
                "successful": len(success),
                "failed_or_blocked": len([o for o in rows if o.state in ("failed", "blocked")]),
                "feature_absent": len([o for o in rows if o.state == "absent"]),
                "query_coverage": {"observed": len(sampled), "expected": len(expected_queries)},
                "brands": results,
                "citation_sources": citation_sources,
                "prompt_gaps": gaps,
                "source_gaps": [{"url": url, "answers": count} for url, count in source_gaps.most_common(25)],
                "head_to_head": [{"rival": name, "compared": counts["compared"], "client_first": counts["client_first"]}
                                 for name, counts in sorted(matchups.items())],
                "repeatability": diffs,
            }
        )
    return {
        "groups": output,
        "methodology": "One observation is one answer. Mention/citation shares count qualifying brand-answer pairs.",
        "limitations": [
            "API/model observations do not represent every consumer product or personalized search answer.",
            "Results are stratified by platform, method, model and locale; failed samples are excluded from rates and shown in coverage.",
            "Repeated answers are not independent statistical trials; no population confidence interval is claimed.",
            "Association over time does not establish that a site change caused visibility movement.",
            "Sentiment and recommendation candidates are lexical cues awaiting review; reviewed counts are listed separately.",
            "Absent means the engine answered without the feature (for example no AI Overview); it is not a failure.",
        ],
    }


def observation_plan(bench, queries, observations, start=None, end=None) -> dict:
    """Planned vs collected answers, so a rate is never shown without how much of the plan it rests on."""
    collection = bench.collection or {}
    channels = len(collection.get("connection_ids") or []) or len(bench.methods or []) or 1
    interval = collection.get("interval_days")
    if interval and start and end:
        rounds = max(1, ((end - start).days + 1) // int(interval))
    else:
        rounds = max(1, len({getattr(o, "run_label", "") or o.observed_at.date().isoformat() for o in observations}))
    planned = len(queries) * channels * rounds
    successful = sum(o.state == "succeeded" for o in observations)
    return {"planned": planned, "attempted": len(observations), "successful": successful,
            "failed_or_blocked": sum(o.state in ("failed", "blocked") for o in observations),
            "completion": round(successful / planned, 3) if planned else None,
            "basis": f"{len(queries)} questions × {channels} engine/interface(s) × {rounds} collection round(s)"}


def visibility_summary(db, ctx, benchmark_id, start=None, end=None, *, platform=None, country=None, language=None, query_id=None):
    bench = _scoped(db, ctx, Benchmark, benchmark_id)
    q = select(VisibilityObservation).where(VisibilityObservation.benchmark_id == bench.id)
    if start:
        q = q.where(VisibilityObservation.observed_at >= datetime.combine(start, datetime.min.time(), tzinfo=UTC))
    if end:
        q = q.where(VisibilityObservation.observed_at < datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=UTC))
    if platform:
        q = q.where(VisibilityObservation.platform == platform)
    if query_id:
        question = _scoped(db, ctx, BenchmarkQuery, query_id)
        if question.benchmark_id != bench.id:
            raise AppError(404, "Query not found in this benchmark")
        q = q.where(VisibilityObservation.query_id == query_id)
    observations = list(db.scalars(q))
    observations = [
        o
        for o in observations
        if (not country or o.context.get("country") == country) and (not language or o.context.get("language") == language)
    ]
    queries = list(db.scalars(select(BenchmarkQuery).where(BenchmarkQuery.benchmark_id == bench.id)))
    if query_id:
        queries = [q for q in queries if q.id == query_id]
    out = summarize_observations(observations, queries, bench.brands)
    out.update(
        benchmark_id=str(bench.id),
        benchmark_version=bench.version,
        approved=bench.state == "approved",
        window={"start": str(start) if start else None, "end": str(end) if end else None},
        interfaces=[{**m, "collection": "authorized evidence import; no consumer-interface scraping"} for m in bench.methods],
        observation_plan=observation_plan(bench, queries, observations, start, end),
    )
    return out


def metric_rows(db, ctx, site_id, start, end, *, connection_id=None, metric=None, page=None, query=None, country=None, language=None):
    tenancy.get_site(db, ctx, site_id)
    q = select(MetricPoint).where(
        MetricPoint.tenant_id == ctx.tenant.id,
        MetricPoint.site_id == site_id,
        MetricPoint.period_start >= start,
        MetricPoint.period_end <= end,
    )
    if connection_id:
        q = q.where(MetricPoint.connection_id == connection_id)
    if metric:
        q = q.where(MetricPoint.metric == metric)
    rows = list(db.scalars(q.order_by(MetricPoint.period_start, MetricPoint.metric)))
    return [
        r
        for r in rows
        if (not page or r.dimensions.get("page", r.dimensions.get("landingPagePlusQueryString", r.dimensions.get("url"))) == page)
        and (not query or r.dimensions.get("query") == query)
        and (not country or r.dimensions.get("country") == country)
        and (not language or r.dimensions.get("language") == language)
    ]


def aggregate_metrics(rows):
    """Never sum overlapping windows or distinct dimension/filter definitions together."""
    groups = defaultdict(list)
    for r in rows:
        key = (str(r.connection_id), json.dumps(r.filters, sort_keys=True), tuple(sorted(r.dimensions)))
        groups[key].append(r)
    out = []
    for key, points in groups.items():
        metrics = defaultdict(list)
        for p in points:
            metrics[p.metric].append(p)
        totals = {}
        overlaps = []
        for name, values in metrics.items():
            by_dim = defaultdict(list)
            for p in values:
                by_dim[json.dumps(p.dimensions, sort_keys=True)].append(p)
            overlapping = any(
                any(
                    a.period_end >= b.period_start
                    for a, b in zip(sorted(v, key=lambda x: x.period_start), sorted(v, key=lambda x: x.period_start)[1:], strict=False)
                )
                for v in by_dim.values()
            )
            if overlapping:
                overlaps.append(name)
                continue
            definition = METRIC_DICTIONARY.get(name, {})
            if definition.get("aggregation") == "sum":
                totals[name] = sum(p.value for p in values)
            elif definition.get("aggregation") == "latest":
                totals[name] = [
                    {"dimensions": p.dimensions, "value": p.value, "retrieved_at": p.retrieved_at}
                    for p in values
                    if p.retrieved_at == max(x.retrieved_at for x in values)
                ]
        if totals.get("gsc.impressions", 0) > 0 and "gsc.clicks" in totals:
            totals["gsc.ctr"] = totals["gsc.clicks"] / totals["gsc.impressions"]
            weights = {
                (p.period_start, p.period_end, json.dumps(p.dimensions, sort_keys=True)): p.value for p in metrics["gsc.impressions"]
            }
            pos = metrics.get("gsc.position", [])
            if pos and "gsc.position" not in overlaps:
                total_weight = sum(weights.get((p.period_start, p.period_end, json.dumps(p.dimensions, sort_keys=True)), 0) for p in pos)
                totals["gsc.position"] = (
                    sum(p.value * weights.get((p.period_start, p.period_end, json.dumps(p.dimensions, sort_keys=True)), 0) for p in pos)
                    / total_weight
                    if total_weight
                    else None
                )
        out.append(
            {
                "connection_id": key[0],
                "filters": json.loads(key[1]),
                "dimension_keys": list(key[2]),
                "totals": totals,
                "point_count": len(points),
                "not_aggregated_overlapping_windows": overlaps,
                "last_retrieved_at": max(p.retrieved_at for p in points),
                "source": sorted({p.source for p in points}),
            }
        )
    return out


def build_report(db, ctx, site_id, start, end):
    site = tenancy.get_site(db, ctx, site_id)
    if end < start:
        raise AppError(422, "Report period must be ordered")
    rows = metric_rows(db, ctx, site_id, start, end)
    connections = list(db.scalars(select(Connection).where(Connection.site_id == site.id)))
    metrics = aggregate_metrics(rows)
    ga4_settings = {str(c.id): (c.config or {}).get("attribution") for c in connections if c.provider == "ga4"}
    for group in metrics:
        if {"ga4.keyEvents", "ga4.totalRevenue"}.isdisjoint(group["totals"]):
            continue
        settings = ga4_settings.get(group["connection_id"])
        if not settings:
            group["attribution_note"] = "GA4 property attribution settings have not been retrieved."
            continue
        model = (settings.get("reporting_model") or "unavailable").replace("_", " ").lower()
        acquisition = (settings.get("acquisition_lookback") or "unavailable").removeprefix("ACQUISITION_CONVERSION_EVENT_LOOKBACK_WINDOW_")
        other = (settings.get("other_lookback") or "unavailable").removeprefix("OTHER_CONVERSION_EVENT_LOOKBACK_WINDOW_")
        group["ga4_attribution"] = settings
        group["attribution_note"] = (
            f"GA4 property settings read on {(settings.get('read_at') or 'an unknown date')[:10]}. "
            f"Reporting model: {model}. Acquisition lookback: {acquisition.replace('_', ' ').lower()}. "
            f"Other key events: {other.replace('_', ' ').lower()}. Settings describe event attribution. "
            "Session and first-user dimensions use their own attribution rules."
        )
    latest = db.scalar(
        select(CrawlRun)
        .where(CrawlRun.site_id == site.id, CrawlRun.state.in_(("completed", "partial")))
        .order_by(CrawlRun.created_at.desc())
        .limit(1)
    )
    findings = list(
        db.scalars(
            select(Finding)
            .where(Finding.site_id == site.id, Finding.status.in_(("open", "in_progress")))
            .order_by(Finding.priority.desc())
            .limit(10)
        )
    )
    benchmarks = list(db.scalars(select(Benchmark).where(Benchmark.site_id == site.id)))
    annotations = list(
        db.scalars(
            select(MeasurementAnnotation).where(
                MeasurementAnnotation.site_id == site.id,
                MeasurementAnnotation.occurred_at >= datetime.combine(start, datetime.min.time(), tzinfo=UTC),
                MeasurementAnnotation.occurred_at < datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=UTC),
            )
        )
    )
    result = {
        "site": {"id": str(site.id), "name": site.name, "domain": site.domain},
        "brand": (ctx.tenant.branding or {}).get("company_name") or ctx.tenant.name,
        "branding": {k: v for k, v in (ctx.tenant.branding or {}).items()
                     if k in ("company_name", "primary_color", "footer", "hide_platform_name")},
        "period": {"start": start, "end": end},
        "generated_at": utcnow(),
        "metric_dictionary": METRIC_DICTIONARY,
        "technical": {
            "run_id": str(latest.id),
            "observed_at": latest.finished_at,
            "scorecard": latest.scorecard,
            "delivered_work": latest.stats.get("findings", {}),
            "diff": latest.stats.get("diff"),
        }
        if latest
        else None,
        "metrics": metrics,
        "connections": [public_connection(c) for c in connections],
        "visibility": [visibility_summary(db, ctx, b.id, start, end) for b in benchmarks],
        "annotations": [
            {"kind": a.kind, "occurred_at": a.occurred_at, "description": a.description, "evidence": a.evidence_url} for a in annotations
        ],
        "next_actions": [
            {
                "finding_id": str(f.id),
                "priority": f.priority,
                "title": f.title,
                "recommendation": f.recommendation,
                "confidence": f.confidence,
                "risk": f.fix_risk,
            }
            for f in findings
        ],
        "gaps": ["No connected external metrics in this period"] if not rows else [],
        "attribution": "Before/after movement is descriptive. Seasonality, campaigns, platform changes and coverage can explain movement.",
        "claims": "No guaranteed ranking, indexing, citation, traffic or revenue outcome.",
    }
    return jsonable_encoder(result)


def save_baseline(db, ctx, site_id, name, start, end):
    ctx.require("site.manage")
    row = BaselineSnapshot(
        tenant_id=ctx.tenant.id,
        site_id=site_id,
        name=name,
        period_start=start,
        period_end=end,
        payload=build_report(db, ctx, site_id, start, end),
        created_by=ctx.user.id,
    )
    db.add(row)
    db.flush()
    tenancy.log(db, ctx, "baseline.captured", "baseline", row.id)
    db.commit()
    return row


def compare_baseline(db, ctx, baseline_id, start, end):
    baseline = _scoped(db, ctx, BaselineSnapshot, baseline_id)
    current = build_report(db, ctx, baseline.site_id, start, end)
    before = baseline.payload
    comparisons = []
    for group in current["metrics"]:
        prior = next(
            (
                g
                for g in before["metrics"]
                if (g["connection_id"], g["filters"], g["dimension_keys"])
                == (group["connection_id"], group["filters"], group["dimension_keys"])
            ),
            None,
        )
        if not prior:
            continue
        for metric, value in group["totals"].items():
            old = prior["totals"].get(metric)
            if isinstance(value, (int, float)) and isinstance(old, (int, float)):
                comparisons.append(
                    {
                        "connection_id": group["connection_id"],
                        "metric": metric,
                        "before": old,
                        "after": value,
                        "absolute_change": value - old,
                        "relative_change": (value - old) / old if old else None,
                    }
                )
    return {
        "baseline_id": str(baseline.id),
        "baseline_period": before["period"],
        "current_period": current["period"],
        "same_window_length": (end - start).days == (baseline.period_end - baseline.period_start).days,
        "comparisons": comparisons,
        "annotations": current["annotations"],
        "attribution": current["attribution"],
    }


def report_csv(report):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["site", "period_start", "period_end", "connection", "metric", "value", "filters", "sources"])
    for group in report["metrics"]:
        for metric, value in group["totals"].items():
            sources = group["source"]
            if metric in ("ga4.keyEvents", "ga4.totalRevenue") and group.get("attribution_note"):
                sources = [*sources, group["attribution_note"]]
            row = [
                report["site"]["domain"],
                report["period"]["start"],
                report["period"]["end"],
                group["connection_id"],
                metric,
                json.dumps(value),
                json.dumps(group["filters"]),
                "; ".join(sources),
            ]
            writer.writerow(["'" + str(v) if str(v).startswith(("=", "+", "-", "@", "\t", "\r")) else v for v in row])
    for benchmark in report.get("visibility", []):
        for group in benchmark["groups"]:
            dimensions = {k: group[k] for k in ("platform", "method", "model_version", "country", "language", "region")}
            for brand, values in group["brands"].items():
                for metric in ("mention_rate", "citation_rate", "source_reference_rate", "mention_share", "citation_share"):
                    row = [
                        report["site"]["domain"],
                        report["period"]["start"],
                        report["period"]["end"],
                        benchmark["benchmark_id"],
                        "visibility." + metric,
                        values[metric],
                        json.dumps({**dimensions, "brand": brand, "denominator": values["denominator_successful_answers"]}),
                        "approved benchmark observations",
                    ]
                    writer.writerow(["'" + str(v) if str(v).startswith(("=", "+", "-", "@", "\t", "\r")) else v for v in row])
    return buf.getvalue()


def report_pdf(report):
    """Small paginated text report with no optional binary/PDF dependencies."""
    import textwrap

    lines = [
        report["brand"] + " | Search visibility report",
        report["site"]["domain"],
        f"Period: {report['period']['start']} to {report['period']['end']}",
        "",
        report["claims"],
        "",
        "MEASURED OUTCOMES",
    ]
    for group in report["metrics"]:
        lines += ["Connection: " + group["connection_id"], "Filters: " + json.dumps(group["filters"])]
        for metric, value in group["totals"].items():
            lines += [f"{metric}: {value}"]
        if group.get("attribution_note"):
            lines.append(group["attribution_note"])
    if not report["metrics"]:
        lines += ["External measurements unavailable for this period."]
    lines += ["", "TECHNICAL AUDIT"]
    technical = report.get("technical")
    if technical:
        th = technical["scorecard"].get("technical_health", {})
        lines += [
            f"Observed: {technical['observed_at']}",
            f"Technical health: {th.get('value')}%; {th.get('numerator')}/{th.get('denominator')} pages",
            th.get("limitations", ""),
        ]
    lines += ["", "ANSWER VISIBILITY"]
    for benchmark in report.get("visibility", []):
        for group in benchmark["groups"]:
            lines += [
                f"{group['platform']} / {group['method']} / {group['model_version']} / {group['country']}-{group['language']}",
                f"Successful answers: {group['successful']} of {group['observations']}; query coverage: {group['query_coverage']}",
            ]
            for brand, values in group["brands"].items():
                lines += [
                    f"{brand}: mention answers {values['mention_answers']}; citation answers {values['citation_answers']}; "
                    f"denominator {values['denominator_successful_answers']}"
                ]
            lines += benchmark["limitations"]
    lines += ["", "DATA FRESHNESS"]
    for conn in report.get("connections", []):
        lines += [f"{conn['provider']}: {conn['status']}; last successful sync {conn['last_success_at']}; stale={conn['stale']}"]
    for annotation in report.get("annotations", []):
        lines += [f"Context {annotation['occurred_at']}: {annotation['description']}"]
    lines += ["", "NEXT ACTIONS"]
    for action in report["next_actions"]:
        lines += [f"{action['priority']} | {action['title']}", action["recommendation"]]
    lines += [
        "",
        "METHODOLOGY",
        report["attribution"],
        "See JSON export for source dimensions, visibility denominators and full metric definitions.",
    ]
    wrapped = [part for line in lines for part in (textwrap.wrap(str(line), width=90, break_long_words=True) or [""])]
    pages = [wrapped[i : i + 48] for i in range(0, len(wrapped), 48)]
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    page_ids = []
    for number, page in enumerate(pages, 1):
        page_id = len(objects) + 1
        page_ids.append(page_id)
        stream = "BT /F1 10 Tf 50 790 Td 14 TL\n"
        for line in [*page, "", f"Page {number} of {len(pages)}"]:
            safe = line.encode("cp1252", errors="replace").decode("latin1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream += f"({safe}) Tj T*\n"
        stream += "ET"
        payload = stream.encode("latin1")
        objects += [
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
                f"/Contents {page_id + 1} 0 R >>"
            ).encode(),
            f"<< /Length {len(payload)} >>\nstream\n".encode() + payload + b"\nendstream",
        ]
    objects[1] = f"<< /Type /Pages /Count {len(page_ids)} /Kids [{' '.join(str(i) + ' 0 R' for i in page_ids)}] >>".encode()
    out, offsets = bytearray(b"%PDF-1.4\n"), [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{n:010d} 00000 n \n".encode() for n in offsets[1:])
    out += f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


def check_alerts(db, ctx, site_id, *, baseline_id=None, start=None, end=None, drop_threshold=0.3):
    ctx.require("site.manage")
    tenancy.get_site(db, ctx, site_id)
    if not 0.05 <= drop_threshold <= 1:
        raise AppError(422, "Drop threshold must be 0.05-1")
    candidates = []
    for c in db.scalars(select(Connection).where(Connection.site_id == site_id)):
        if c.expires_at and c.expires_at < utcnow() + timedelta(days=7) and not c.revoked_at:
            candidates.append(
                (
                    f"expiry:{c.id}:{c.expires_at.date()}",
                    "connection_expiry",
                    {"connection_id": str(c.id), "expires_at": c.expires_at.isoformat()},
                )
            )
        if c.status in {"failed", "permission_missing", "rate_limited"}:
            candidates.append(
                (
                    f"connection:{c.id}:{c.status}:{utcnow():%Y-%m-%d}",
                    "connection_failure",
                    {"connection_id": str(c.id), "status": c.status},
                )
            )
    latest = db.scalar(select(CrawlRun).where(CrawlRun.site_id == site_id).order_by(CrawlRun.created_at.desc()).limit(1))
    if latest and (latest.state in {"failed", "partial"} or latest.stats.get("findings", {}).get("regressed", 0)):
        candidates.append(
            (
                f"crawl:{latest.id}",
                "crawl_regression",
                {"run_id": str(latest.id), "state": latest.state, "stats": latest.stats.get("findings", {})},
            )
        )
    if baseline_id and start and end:
        baseline = _scoped(db, ctx, BaselineSnapshot, baseline_id)
        if baseline.site_id != site_id:
            raise AppError(404, "Baseline not found for site")
        comparison = compare_baseline(db, ctx, baseline_id, start, end)
        if comparison["same_window_length"]:
            for change in comparison["comparisons"]:
                if (
                    change["metric"] in {"gsc.clicks", "ga4.sessions"}
                    and change["relative_change"] is not None
                    and change["relative_change"] <= -drop_threshold
                ):
                    candidates.append((f"traffic:{baseline_id}:{end}:{change['connection_id']}:{change['metric']}", "traffic_drop", change))
    since = utcnow() - timedelta(days=2)
    for bench in db.scalars(select(Benchmark).where(Benchmark.site_id == site_id)):
        failed = db.scalar(select(func.count()).select_from(VisibilityObservation).where(
            VisibilityObservation.benchmark_id == bench.id, VisibilityObservation.state.in_(("failed", "blocked")),
            VisibilityObservation.imported_at >= since))
        if failed:
            candidates.append((f"collection:{bench.id}:{utcnow():%Y-%m-%d}", "collection_failure",
                               {"benchmark_id": str(bench.id), "failed_or_blocked_last_2_days": failed}))
    from .channels import dispatch

    for key, kind, detail in candidates:
        created = db.execute(
            insert(MeasurementAlert)
            .values(id=uuid.uuid4(), tenant_id=ctx.tenant.id, site_id=site_id, dedupe_key=key, kind=kind, severity="warning", detail=detail)
            .on_conflict_do_nothing(index_elements=["tenant_id", "dedupe_key"])
            .returning(MeasurementAlert.id)
        ).scalar()
        if created:
            event = {"collection_failure": "collection_failed", "connection_expiry": "connection_expiring",
                     "crawl_regression": "regression"}.get(kind, "measurement_alert")
            dispatch(db, ctx.tenant.id, event, f"{kind.replace('_', ' ')} on {site_id}", jsonable_encoder(detail), f"alert:{key}")
    db.commit()
    return list(db.scalars(select(MeasurementAlert).where(MeasurementAlert.site_id == site_id, MeasurementAlert.acknowledged_at.is_(None))))


def verify_webhook_signature(secret, body, timestamp, signature, now=None):
    try:
        stamp = int(timestamp)
    except (ValueError, TypeError):
        return False
    if abs((time.time() if now is None else now) - stamp) > 300 or len(body) > 1_000_000:
        return False
    expected = hmac.new(secret.encode(), str(stamp).encode() + b"." + body, "sha256").hexdigest()
    return hmac.compare_digest(expected, signature.removeprefix("sha256="))


def receive_webhook(db, ctx, connection_id, body, timestamp, signature):
    c = get_connection(db, ctx, connection_id, provider="webhook")
    require_connection(c, ["events.receive"])
    secret = connection_secrets(c).get("signing_secret", "")
    if not secret or not verify_webhook_signature(secret, body, timestamp, signature):
        raise AppError(401, "Invalid, expired or oversized webhook signature")
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise AppError(422, "Webhook body must be JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not isinstance(data.get("type"), str):
        raise AppError(422, "Webhook needs string id and type fields")
    if not 1 <= len(data["id"]) <= 200 or not 1 <= len(data["type"]) <= 100:
        raise AppError(422, "Webhook id/type too long")
    digest = hashlib.sha256(body).hexdigest()
    _idempotency_lock(db, ctx.tenant.id, f"webhook:{c.id}:{data['id']}")
    existing = db.scalar(select(WebhookReceipt).where(WebhookReceipt.connection_id == c.id, WebhookReceipt.external_id == data["id"]))
    if existing:
        if existing.body_hash != digest:
            raise AppError(409, "Webhook event id was replayed with different content")
        return existing, True
    receipt = WebhookReceipt(
        tenant_id=c.tenant_id, connection_id=c.id, external_id=data["id"], event_type=data["type"], body_hash=digest, payload=data
    )
    db.add(receipt)
    db.flush()
    tenancy.log(db, ctx, "webhook.received", "webhook", receipt.id, event_type=data["type"])
    db.commit()
    return receipt, False


def schedule_report(db, ctx, site_id, name, interval_days, window_days):
    ctx.require("site.manage")
    tenancy.get_site(db, ctx, site_id)
    if not 1 <= interval_days <= 90 or not 1 <= window_days <= 366:
        raise AppError(422, "Report cadence must be 1-90 days and window 1-366 days")
    schedule = ReportSchedule(
        tenant_id=ctx.tenant.id,
        site_id=site_id,
        name=name,
        interval_days=interval_days,
        window_days=window_days,
        next_run_at=utcnow(),
        created_by=ctx.user.id,
    )
    db.add(schedule)
    db.flush()
    from .jobs import enqueue

    enqueue(
        db,
        "report_generate",
        {"schedule_id": str(schedule.id), "site_id": str(site_id)},
        tenant_id=ctx.tenant.id,
        key=f"report:{schedule.id}:{schedule.next_run_at.isoformat()}",
    )
    tenancy.log(db, ctx, "report.scheduled", "report_schedule", schedule.id)
    db.commit()
    return schedule


def schedule_sync(db, ctx, c, interval_days, lookback_days):
    ctx.require("site.manage")
    if c.provider not in {"gsc", "ga4", "gbp", "bing"}:
        raise AppError(422, "Recurring metric sync supports GSC and GA4")
    if not 0 <= interval_days <= 90 or not 1 <= lookback_days <= 366:
        raise AppError(422, "Cadence must be 0-90 days (zero disables), lookback 1-366 days")
    version = secrets.token_hex(8)
    c.config = {
        **c.config,
        "sync_schedule": {"interval_days": interval_days, "lookback_days": lookback_days, "actor_id": str(ctx.user.id), "version": version},
    }
    if interval_days:
        from .jobs import enqueue

        enqueue(
            db,
            "integration_schedule",
            {"connection_id": str(c.id), "site_id": str(c.site_id), "version": version},
            tenant_id=ctx.tenant.id,
            key=f"integration-schedule:{c.id}:{version}",
        )
    tenancy.log(db, ctx, "connection.schedule_changed", "connection", c.id, interval_days=interval_days)
    db.commit()
    return c


def handle_integration_schedule(db, job, fetcher=None, stop=None):
    c = db.get(Connection, uuid.UUID(job.payload["connection_id"]))
    if not c or c.tenant_id != job.tenant_id or c.revoked_at:
        return "cancelled"
    schedule = c.config.get("sync_schedule", {})
    if not schedule.get("interval_days") or schedule.get("version") != job.payload.get("version"):
        return "cancelled"
    try:
        ctx = _job_context(db, c.tenant_id, uuid.UUID(schedule["actor_id"]))
        ctx.require("site.manage")
    except AppError:
        return "cancelled"
    end = utcnow().date() - timedelta(days=3 if c.provider == "gsc" else 1)
    req = {"start_date": (end - timedelta(days=schedule["lookback_days"] - 1)).isoformat(), "end_date": end.isoformat()}
    queue_sync(db, ctx, c, req, f"schedule:{schedule['version']}:{end}")
    from .jobs import enqueue

    nxt = utcnow() + timedelta(days=schedule["interval_days"])
    enqueue(
        db,
        "integration_schedule",
        dict(job.payload),
        tenant_id=c.tenant_id,
        key=f"integration-schedule:{c.id}:{schedule['version']}:{nxt:%Y-%m-%d}",
        run_after=nxt,
    )
    db.commit()
    return "succeeded"


def _job_context(db, tenant_id, user_id):
    user = db.get(User, user_id) if user_id else None
    if not user or user.disabled_at:
        raise AppError(403, "Requesting user no longer has access")
    return tenancy.context_for(db, user, tenant_id)


def handle_integration_sync(db, job, fetcher=None, stop=None):
    run = db.get(SyncRun, uuid.UUID(job.payload["sync_run_id"]))
    if not run or run.tenant_id != job.tenant_id:
        return "cancelled"
    try:
        ctx = _job_context(db, job.tenant_id, run.requested_by)
        ctx.require("site.manage")
        c = get_connection(db, ctx, run.connection_id)
        if tenancy.is_paused(db, ctx.tenant.id, c.site_id, "integration_sync"):
            run.state, run.error = "blocked", "Workspace or site is paused"
            db.commit()
            return "cancelled"
        return execute_sync(db, run, c)
    except AppError as exc:
        run.state, run.error, run.finished_at = "blocked", exc.message, utcnow()
        db.commit()
        return "cancelled"


def handle_report_generate(db, job, fetcher=None, stop=None):
    schedule = db.get(ReportSchedule, uuid.UUID(job.payload["schedule_id"]))
    if not schedule or schedule.tenant_id != job.tenant_id or not schedule.active:
        return "cancelled"
    try:
        ctx = _job_context(db, job.tenant_id, schedule.created_by)
        ctx.require("site.manage")
    except AppError:
        schedule.active = False
        db.commit()
        return "cancelled"
    end = utcnow().date() - timedelta(days=1)
    check_alerts(db, ctx, schedule.site_id)
    _idempotency_lock(db, job.tenant_id, f"report:{job.id}")
    if db.scalar(
        select(ReportArtifact.id)
        .where(ReportArtifact.tenant_id == job.tenant_id, ReportArtifact.payload["generation_job_id"].astext == str(job.id))
        .limit(1)
    ):
        db.commit()
        return "succeeded"
    report = build_report(db, ctx, schedule.site_id, end - timedelta(days=schedule.window_days - 1), end)
    report["generation_job_id"] = str(job.id)
    artifact = ReportArtifact(
        tenant_id=job.tenant_id, site_id=schedule.site_id, schedule_id=schedule.id, title=schedule.name, payload=report
    )
    db.add(artifact)
    db.flush()
    schedule.next_run_at = utcnow() + timedelta(days=schedule.interval_days)
    from .jobs import enqueue

    enqueue(
        db,
        "report_generate",
        {"schedule_id": str(schedule.id), "site_id": str(schedule.site_id)},
        tenant_id=job.tenant_id,
        key=f"report:{schedule.id}:{schedule.next_run_at.isoformat()}",
        run_after=schedule.next_run_at,
    )
    audit.record(
        db,
        job.tenant_id,
        "report.generated",
        actor_type="service",
        actor_id="reports",
        object_type="report",
        object_id=artifact.id,
        detail={"schedule_id": str(schedule.id)},
    )
    db.commit()
    return "succeeded"


def handle_measurement_maintenance(db, job, fetcher=None, stop=None):
    from .jobs import enqueue
    from .models import Tenant

    for tenant_id in db.scalars(select(Tenant.id)).all():
        bind_tenant(db, tenant_id)
        for obs in db.scalars(
            select(VisibilityObservation).where(VisibilityObservation.retained_until < utcnow(), VisibilityObservation.answer.is_not(None))
        ):
            obs.answer = None
            obs.context = {k: value for k, value in obs.context.items() if k != "search_queries"}
            extracted = json.loads(json.dumps(obs.extraction))
            for brand in extracted.get("brands", []):
                brand["mentions"] = []  # contexts contain answer excerpts and share the same retention deadline
            obs.extraction = extracted
        db.execute(delete(OAuthState).where(OAuthState.expires_at < utcnow() - timedelta(days=1)))
        db.commit()
    bind_tenant(db, None)
    nxt = utcnow() + timedelta(days=1)
    enqueue(db, "measurement_maintenance", {}, key=f"measurement-maintenance:{nxt:%Y-%m-%d}", run_after=nxt)
    db.commit()
    return "succeeded"


HANDLERS = {
    "integration_sync": handle_integration_sync,
    "report_generate": handle_report_generate,
    "measurement_maintenance": handle_measurement_maintenance,
    "integration_schedule": handle_integration_schedule,
}


def _answer_collection(db, job, fetcher=None, stop=None):
    from .answer_engines import handle_answer_collection

    return handle_answer_collection(db, job, fetcher, stop)


HANDLERS["answer_collection"] = _answer_collection
