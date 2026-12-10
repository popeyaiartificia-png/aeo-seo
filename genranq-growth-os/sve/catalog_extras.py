"""Service-catalog completion: workspace API keys, authorized social timelines, browser push, user-owned file tools,
analytics connector health/backfill, opt-in public directory, billing administration (invoices, promotion codes,
refund requests), partner referrals and the public free-audit lead page.

Every write is permission-checked through `ctx.require`/owner checks and recorded in the tamper-evident audit log.
External writes (Stripe refunds) stay disabled unless billing is enabled *and* explicitly allowed by the operator.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import time
from dataclasses import replace
from datetime import date, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from defusedxml import ElementTree as SafeET
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import tenancy, web
from .auth import utcnow
from .config import get_settings
from .db import bind_tenant
from .deps import check_csrf, client_ip, get_db, web_ctx, web_user
from .errors import AppError
from .models import Membership, Site, Tenant, User
from .platform_models import ApiKey, PushSubscription, RefundRequest, SocialFeed

router = APIRouter(include_in_schema=False)


def _audit(db, ctx, action, obj_type, obj_id, **detail):
    tenancy.log(db, ctx, action, obj_type, obj_id, **detail)


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _owner_or_admin(ctx):
    ctx.require("members.manage")


# ================================================================ API keys

API_KEY_RE = re.compile(r"sve_([0-9a-f]{32})_([A-Za-z0-9_-]{32,64})")


def create_api_key(db, ctx, name: str, scope: str, days: int | None) -> dict:
    """Workspace-scoped key. The raw value is returned once; only its hash is stored."""
    _owner_or_admin(ctx)
    name = (name or "").strip()
    if not 2 <= len(name) <= 100:
        raise AppError(422, "Give the key a name of 2-100 characters")
    if scope not in ("read", "write"):
        raise AppError(422, "Scope must be read or write")
    if days is not None and not 1 <= days <= 365:
        raise AppError(422, "Expiry must be 1-365 days (or blank for no expiry)")
    active = db.scalar(select(func.count()).select_from(ApiKey).where(ApiKey.tenant_id == ctx.tenant.id, ApiKey.revoked_at.is_(None)))
    if active >= 20:
        raise AppError(409, "A workspace can hold at most 20 active API keys; revoke one first")
    secret = secrets.token_urlsafe(32)
    raw = f"sve_{ctx.tenant.id.hex}_{secret}"
    key = ApiKey(
        tenant_id=ctx.tenant.id,
        name=name,
        prefix=secret[:8],
        token_hash=_sha(raw),
        scope=scope,
        created_by=ctx.user.id,
        expires_at=utcnow() + timedelta(days=days) if days else None,
    )
    db.add(key)
    db.flush()
    _audit(db, ctx, "api_key.created", "api_key", key.id, scope=scope, name=name)
    db.commit()
    return {"message": "Copy this key now. It will not be shown again.", "key": raw, **public_api_key(key)}


def public_api_key(k: ApiKey) -> dict:
    return {
        "id": str(k.id),
        "name": k.name,
        "starts_with": f"sve_…{k.prefix}",
        "scope": k.scope,
        "created": k.created_at,
        "last_used": k.last_used_at,
        "expires": k.expires_at,
        "state": "revoked" if k.revoked_at else ("expired" if k.expires_at and k.expires_at <= utcnow() else "active"),
    }


def list_api_keys(db, ctx) -> list[dict]:
    _owner_or_admin(ctx)
    return [
        public_api_key(k) for k in db.scalars(select(ApiKey).where(ApiKey.tenant_id == ctx.tenant.id).order_by(ApiKey.created_at.desc()))
    ]


def revoke_api_key(db, ctx, key_id) -> dict:
    _owner_or_admin(ctx)
    key = db.scalar(select(ApiKey).where(ApiKey.tenant_id == ctx.tenant.id, ApiKey.id == UUID(str(key_id))))
    if key is None:
        raise AppError(404, "API key not found")
    if not key.revoked_at:
        key.revoked_at = utcnow()
        _audit(db, ctx, "api_key.revoked", "api_key", key.id)
        db.commit()
    return public_api_key(key)


def resolve_api_key(db, raw: str) -> tuple[ApiKey, User] | None:
    """Returns (key, acting user) for an active key whose creator is still an active member, else None."""
    m = API_KEY_RE.fullmatch(raw or "")
    if not m:
        return None
    tid = UUID(m.group(1))
    tenant = db.get(Tenant, tid)
    if tenant is None or tenant.status != "active":
        return None
    bind_tenant(db, tid)
    key = db.scalar(select(ApiKey).where(ApiKey.tenant_id == tid, ApiKey.token_hash == _sha(raw)))
    if key is None or key.revoked_at or (key.expires_at and key.expires_at <= utcnow()) or key.created_by is None:
        return None
    user = db.get(User, key.created_by)
    member = db.scalar(select(Membership).where(Membership.tenant_id == tid, Membership.user_id == key.created_by))
    if user is None or user.disabled_at or member is None:
        return None
    if not key.last_used_at or utcnow() - key.last_used_at > timedelta(minutes=5):
        key.last_used_at = utcnow()
        db.commit()
        bind_tenant(db, tid)
    return key, user


def scoped_ctx(ctx, key: ApiKey):
    """A read key acts as a viewer whatever its creator's role; a write key never exceeds the creator's current role."""
    return replace(ctx, role="viewer") if key.scope == "read" else ctx


# ================================================================ authorized social timelines

FEED_MAX_ITEMS = 50
_TAGS = re.compile(r"<[^>]+>")


def _clean(text: str, limit: int) -> str:
    return re.sub(r"\s+", " ", unescape(_TAGS.sub(" ", text or ""))).strip()[:limit]


def _https_public(url: str) -> str:
    from .parse import normalize_url

    u = normalize_url((url or "").strip())
    if not u or not u.startswith("https://") or not tenancy._public_host(urlsplit(u).hostname or ""):
        raise AppError(422, "Use a public https:// feed URL")
    return u


def parse_feed(body: bytes, content_type: str = "") -> list[dict]:
    """RSS 2.0, Atom or JSON Feed -> normalised items. XML is parsed with defusedxml (no entities, no DTD fetches)."""
    items = []
    text = body.lstrip()
    if "json" in content_type or text[:1] == b"{":
        data = json.loads(body)
        for it in (data.get("items") or [])[:FEED_MAX_ITEMS]:
            items.append(
                {
                    "id": str(it.get("id") or it.get("url") or ""),
                    "title": _clean(it.get("title") or "", 200),
                    "url": it.get("url") or "",
                    "published": it.get("date_published") or "",
                    "text": _clean(it.get("content_text") or it.get("content_html") or it.get("summary") or "", 600),
                    "image": it.get("image") or it.get("banner_image") or "",
                }
            )
        return [i for i in items if i["id"]]
    root = SafeET.fromstring(body)
    strip = lambda t: t.split("}", 1)[-1]  # noqa: E731
    entries = [e for e in root.iter() if strip(e.tag) in ("item", "entry")][:FEED_MAX_ITEMS]
    for e in entries:
        f = {}
        image = ""
        for child in e:
            tag = strip(child.tag)
            if tag == "link":
                f.setdefault("link", child.get("href") or (child.text or "").strip())
            elif tag in ("content", "thumbnail") and child.get("url"):
                image = image or child.get("url")
            elif tag == "enclosure" and (child.get("type") or "").startswith("image/"):
                image = image or child.get("url", "")
            elif tag not in f:
                f[tag] = "".join(child.itertext())
        items.append(
            {
                "id": (f.get("guid") or f.get("id") or f.get("link") or "").strip()[:500],
                "title": _clean(f.get("title", ""), 200),
                "url": f.get("link", ""),
                "published": (f.get("pubDate") or f.get("published") or f.get("updated") or "").strip()[:40],
                "text": _clean(f.get("description") or f.get("summary") or f.get("content") or "", 600),
                "image": image,
            }
        )
    return [i for i in items if i["id"]]


def _feed(db, ctx, feed_id) -> SocialFeed:
    feed = db.scalar(select(SocialFeed).where(SocialFeed.tenant_id == ctx.tenant.id, SocialFeed.id == UUID(str(feed_id))))
    if feed is None or feed.revoked_at:
        raise AppError(404, "Feed not found")
    return feed


def create_feed(db, ctx, site, name: str, url: str, statement: str, confirmed: bool) -> SocialFeed:
    ctx.require("site.manage")
    if not confirmed or len((statement or "").strip()) < 10:
        raise AppError(422, "Confirm you own or are licensed to display this account, and describe the authorization")
    feed = SocialFeed(
        tenant_id=ctx.tenant.id,
        site_id=site.id,
        name=(name or "Social timeline").strip()[:120],
        source_url=_https_public(url),
        consent={"statement": statement.strip()[:500], "confirmed_by": str(ctx.user.id), "at": utcnow().isoformat()},
        filters={"include": [], "exclude": [], "media": "show", "limit": 12},
        created_by=ctx.user.id,
    )
    db.add(feed)
    db.flush()
    _audit(db, ctx, "social_feed.created", "social_feed", feed.id, url=feed.source_url)
    db.commit()
    return feed


def refresh_feed(db, ctx, feed: SocialFeed, fetcher) -> SocialFeed:
    ctx.require("site.manage")
    res = fetcher.get(feed.source_url, max_bytes=2_000_000)
    feed.fetched_at = utcnow()
    if res.blocked or res.error or (res.status or 0) >= 400:
        feed.last_error = res.error or f"Feed returned HTTP {res.status}"
    else:
        try:
            feed.items = parse_feed(res.body, res.headers.get("content-type", ""))
            feed.last_error = None
        except (ValueError, SafeET.ParseError, KeyError, TypeError) as e:
            feed.last_error = f"Not a readable RSS, Atom or JSON feed ({type(e).__name__})"
    _audit(db, ctx, "social_feed.refreshed", "social_feed", feed.id, items=len(feed.items), error=feed.last_error)
    db.commit()
    return feed


def configure_feed(db, ctx, feed: SocialFeed, *, include: str, exclude: str, media: str, limit: int, approve: list[str]) -> SocialFeed:
    ctx.require("site.manage")
    if media not in ("show", "hide"):
        raise AppError(422, "Media display must be show or hide")
    words = lambda s: [w.strip().lower() for w in (s or "").split(",") if w.strip()][:20]  # noqa: E731
    feed.filters = {"include": words(include), "exclude": words(exclude), "media": media, "limit": max(1, min(int(limit or 12), 30))}
    known = {i["id"] for i in feed.items}
    feed.approved = [a for a in approve if a in known][:FEED_MAX_ITEMS]
    _audit(db, ctx, "social_feed.configured", "social_feed", feed.id, approved=len(feed.approved), filters=feed.filters)
    db.commit()
    return feed


def visible_items(feed: SocialFeed) -> list[dict]:
    """Only reviewer-approved items, from the cached copy, after include/exclude filters. Never fetches live."""
    f = feed.filters or {}
    by_id = {i["id"]: i for i in feed.items}
    out = []
    for item_id in feed.approved:
        it = by_id.get(item_id)
        if not it:
            continue
        hay = f"{it['title']} {it['text']}".lower()
        if f.get("include") and not any(w in hay for w in f["include"]):
            continue
        if any(w in hay for w in f.get("exclude", [])):
            continue
        out.append({**it, "image": it["image"] if f.get("media", "show") == "show" else ""})
    return out[: f.get("limit", 12)]


def embed_link(db, ctx, feed: SocialFeed) -> str:
    ctx.require("site.manage")
    token = secrets.token_urlsafe(24)
    feed.embed_token_hash = _sha(token)
    _audit(db, ctx, "social_feed.embed_issued", "social_feed", feed.id)
    db.commit()
    return f"{get_settings().base_url.rstrip('/')}/embed/feed/{ctx.tenant.id}/{feed.id}/{token}"


@router.get("/embed/feed/{tenant_id}/{feed_id}/{token}")
def embed_feed(request: Request, tenant_id: UUID, feed_id: UUID, token: str, db: Session = Depends(get_db)):
    tenant = db.get(Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise AppError(404, "Timeline not found")
    bind_tenant(db, tenant_id)
    feed = db.scalar(select(SocialFeed).where(SocialFeed.tenant_id == tenant_id, SocialFeed.id == feed_id))
    if feed is None or feed.revoked_at or not feed.embed_token_hash or not secrets.compare_digest(feed.embed_token_hash, _sha(token)):
        raise AppError(404, "Timeline not found")
    site = db.get(Site, feed.site_id) if feed.site_id else None
    ancestors = "'self'" + (f" https://{site.domain} https://www.{site.domain}" if site else "")
    resp = web.render(request, "embed_feed.html", feed=feed, items=visible_items(feed), tenant=tenant)
    resp.headers["X-SVE-Frame-Ancestors"] = ancestors
    resp.headers["Cache-Control"] = "public, max-age=300"
    return resp


# ================================================================ browser push (RFC 8030 / 8291 / 8292)

PUSH_HOSTS = (
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    ".notify.windows.com",
    ".push.apple.com",
    "push.services.mozilla.com",
)


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _vapid_key():
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    pem = get_settings().vapid_private_key.strip()
    if not pem:
        return None
    if "BEGIN" not in pem:
        pem = base64.b64decode(pem).decode()
    return load_pem_private_key(pem.encode(), None)


def vapid_public_key() -> str | None:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    key = _vapid_key()
    return _b64u(key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)) if key else None


def _push_host_ok(endpoint: str) -> bool:
    p = urlsplit(endpoint)
    host = (p.hostname or "").lower()
    return p.scheme == "https" and any(host == h.lstrip(".") or (h.startswith(".") and host.endswith(h)) for h in PUSH_HOSTS)


def save_push_subscription(db, ctx, data: dict, user_agent: str) -> PushSubscription:
    endpoint = str(data.get("endpoint") or "")
    keys = data.get("keys") or {}
    if not _push_host_ok(endpoint) or len(endpoint) > 1000:
        raise AppError(422, "Unsupported push service")
    try:
        if len(_unb64u(keys.get("p256dh", ""))) != 65 or len(_unb64u(keys.get("auth", ""))) != 16:
            raise ValueError
    except (ValueError, TypeError) as e:
        raise AppError(422, "Invalid push subscription keys") from e
    h = _sha(endpoint)
    sub = db.scalar(select(PushSubscription).where(PushSubscription.tenant_id == ctx.tenant.id, PushSubscription.endpoint_hash == h))
    if sub is None:
        sub = PushSubscription(
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            endpoint=endpoint,
            endpoint_hash=h,
            p256dh=keys["p256dh"],
            auth=keys["auth"],
            user_agent=user_agent[:300],
            receipts=[],
        )
        db.add(sub)
    sub.user_id, sub.revoked_at, sub.p256dh, sub.auth = ctx.user.id, None, keys["p256dh"], keys["auth"]
    db.flush()
    _audit(db, ctx, "push.subscribed", "push_subscription", sub.id)
    db.commit()
    return sub


def encrypt_push(payload: bytes, p256dh: str, auth_secret: str, *, salt: bytes | None = None, server_key=None) -> bytes:
    """RFC 8291 aes128gcm content coding (single record)."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    ua_pub_bytes, auth = _unb64u(p256dh), _unb64u(auth_secret)
    ua_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub_bytes)
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    as_pub = server_key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    shared = server_key.exchange(ec.ECDH(), ua_pub)
    hk = lambda length, salt_, info, ikm: HKDF(hashes.SHA256(), length, salt_, info).derive(ikm)  # noqa: E731
    ikm = hk(32, auth, b"WebPush: info\x00" + ua_pub_bytes + as_pub, shared)
    salt = salt or os.urandom(16)
    cek = hk(16, salt, b"Content-Encoding: aes128gcm\x00", ikm)
    nonce = hk(12, salt, b"Content-Encoding: nonce\x00", ikm)
    if len(payload) > 3800:
        raise AppError(422, "Push payload too large")
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + (4096).to_bytes(4, "big") + bytes([len(as_pub)]) + as_pub + body


def vapid_header(endpoint: str) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    key = _vapid_key()
    if key is None:
        raise AppError(409, "Browser push is not configured (set SVE_VAPID_PRIVATE_KEY)")
    p = urlsplit(endpoint)
    head = _b64u(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    claims = _b64u(
        json.dumps({"aud": f"{p.scheme}://{p.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": get_settings().vapid_subject}).encode()
    )
    r, s = decode_dss_signature(key.sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={head}.{claims}.{_b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={vapid_public_key()}"


def push_to_tenant(db, tenant_id, title: str, body: str, event: str, *, user_id=None, http=None) -> list[dict]:
    """Send to every active subscription of the tenant (or one user). Records a receipt per delivery attempt."""
    from .integrations import AdapterHTTP

    if _vapid_key() is None:
        return []
    q = select(PushSubscription).where(PushSubscription.tenant_id == tenant_id, PushSubscription.revoked_at.is_(None))
    if user_id:
        q = q.where(PushSubscription.user_id == user_id)
    results = []
    owned = http is None
    http = http or AdapterHTTP()
    try:
        for sub in db.scalars(q).all():
            payload = json.dumps({"title": title[:120], "body": body[:300], "event": event}).encode()
            receipt = {"event": event, "at": utcnow().isoformat()}
            try:
                r = http.request(
                    "POST",
                    sub.endpoint,
                    content=encrypt_push(payload, sub.p256dh, sub.auth),
                    headers={
                        "Authorization": vapid_header(sub.endpoint),
                        "Content-Encoding": "aes128gcm",
                        "TTL": "86400",
                        "Urgency": "normal",
                        "Content-Type": "application/octet-stream",
                    },
                )
                receipt["status"] = r.status_code
                receipt["state"] = (
                    "accepted" if r.status_code in (200, 201, 202) else ("expired" if r.status_code in (404, 410) else "failed")
                )
                if receipt["state"] == "expired":
                    sub.revoked_at = utcnow()
            except Exception as e:  # provider/network failure is recorded, never raised into the alert path
                receipt.update(state="failed", error=type(e).__name__)
            sub.receipts = ([receipt] + list(sub.receipts or []))[:20]
            results.append({"subscription": str(sub.id), **receipt})
        db.commit()
    finally:
        if owned:
            http.close()
    return results


@router.get("/sw.js")
def service_worker():
    js = """self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',()=>{});
self.addEventListener('push',e=>{let d={};try{d=e.data.json()}catch(_){d={title:'Artificia',body:e.data?e.data.text():''}}
 e.waitUntil(self.registration.showNotification(d.title||'Artificia',{body:d.body||'',icon:'/static/icon-192.png',tag:d.event||'artificia'}));});
self.addEventListener('notificationclick',e=>{e.notification.close();e.waitUntil(clients.openWindow('/'));});
"""
    return Response(js, media_type="text/javascript", headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})


@router.get("/manifest.webmanifest")
def manifest():
    return JSONResponse(
        {
            "name": "Artificia Search Visibility",
            "short_name": "Artificia",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "background_color": "#F6F1E7",
            "theme_color": "#13293D",
            "lang": "en",
            "dir": "auto",
            "icons": [
                {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
            ],
        },
        media_type="application/manifest+json",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get("/t/{tenant_id}/devices")
def devices_page(request: Request, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    subs = db.scalars(
        select(PushSubscription)
        .where(PushSubscription.tenant_id == ctx.tenant.id, PushSubscription.user_id == ctx.user.id)
        .order_by(PushSubscription.created_at.desc())
    ).all()
    resp = web.render(request, "devices.html", subs=subs, vapid=vapid_public_key())
    resp.headers["X-SVE-Allow-Script"] = "1"  # this page alone may load /static/push.js (same-origin, no inline)
    return resp


@router.post("/t/{tenant_id}/push/subscribe")
async def push_subscribe(request: Request, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    check_csrf(request, request.headers.get("x-csrf-token"))
    try:
        data = json.loads((await request.body())[:5000])
    except json.JSONDecodeError as e:
        raise AppError(422, "Invalid subscription") from e
    sub = save_push_subscription(db, ctx, data, request.headers.get("user-agent", ""))
    return JSONResponse({"id": str(sub.id), "state": "subscribed"})


@router.post("/t/{tenant_id}/push/{sub_id}/revoke")
async def push_revoke(request: Request, sub_id: UUID, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    form = await request.form()
    check_csrf(request, form.get("csrf"))
    sub = db.scalar(
        select(PushSubscription).where(
            PushSubscription.tenant_id == ctx.tenant.id, PushSubscription.id == sub_id, PushSubscription.user_id == ctx.user.id
        )
    )
    if sub is None:
        raise AppError(404, "Device not found")
    sub.revoked_at = utcnow()
    _audit(db, ctx, "push.revoked", "push_subscription", sub.id)
    db.commit()
    return web.redirect(f"/t/{ctx.tenant.id}/devices")


@router.post("/t/{tenant_id}/push/test")
async def push_test(request: Request, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    form = await request.form()
    check_csrf(request, form.get("csrf"))
    push_to_tenant(db, ctx.tenant.id, "Test notification", "Browser alerts from Artificia are working.", "push.test", user_id=ctx.user.id)
    return web.redirect(f"/t/{ctx.tenant.id}/devices")


# ================================================================ user-owned file tools

IMAGE_FORMATS = {"webp": "image/webp", "jpeg": "image/jpeg", "png": "image/png"}


def _data_uri(data: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def optimize_image(data: bytes, fmt: str, max_width: int, quality: int) -> dict:
    """Re-encode and resize an image the user uploaded. EXIF/GPS metadata is dropped."""
    try:
        from PIL import Image, ImageOps
    except ImportError as e:  # pragma: no cover - Pillow ships with the reports extra
        raise AppError(409, "Image tools need Pillow (install the reports extra)") from e
    if fmt not in IMAGE_FORMATS:
        raise AppError(422, "Choose webp, jpeg or png")
    Image.MAX_IMAGE_PIXELS = 40_000_000
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as e:
        raise AppError(422, "That file is not a readable image") from e
    original = (img.width, img.height, (img.format or "").lower())
    img = ImageOps.exif_transpose(img)
    if max_width and img.width > max_width:
        img = img.resize((max_width, round(img.height * max_width / img.width)), Image.LANCZOS)
    if fmt == "jpeg" and img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    out = io.BytesIO()
    img.save(out, format=fmt.upper(), quality=max(30, min(quality, 95)), optimize=True, **({"method": 6} if fmt == "webp" else {}))
    result = out.getvalue()
    return {
        "summary": {
            "original_kb": round(len(data) / 1024, 1),
            "optimized_kb": round(len(result) / 1024, 1),
            "saved_percent": round(100 * (1 - len(result) / len(data)), 1) if data else 0,
        },
        "original": f"{original[0]}×{original[1]} {original[2]}",
        "output": f"{img.width}×{img.height} {fmt}",
        "download": _data_uri(result, IMAGE_FORMATS[fmt]),
        "download_name": f"optimized.{fmt}",
        "note": "Location and camera metadata were removed. Check the result before replacing the original.",
    }


def convert_table(data: bytes, direction: str) -> dict:
    text = data.decode("utf-8-sig", errors="strict")
    if direction == "csv_to_json":
        rows = list(csv.DictReader(io.StringIO(text)))[:20000]
        out = json.dumps(rows, ensure_ascii=False, indent=2)
        return {
            "summary": {"rows": len(rows)},
            "preview": rows[:20],
            "download": _data_uri(out.encode(), "application/json"),
            "download_name": "converted.json",
        }
    if direction == "json_to_csv":
        rows = json.loads(text)
        if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
            raise AppError(422, "JSON must be a list of objects")
        cols = list(dict.fromkeys(k for r in rows for k in r))
        buf = io.StringIO()
        w = csv.DictWriter(buf, cols, extrasaction="ignore")
        w.writeheader()
        for r in rows[:20000]:
            w.writerow({k: v if isinstance(v, str | int | float) or v is None else json.dumps(v) for k, v in r.items()})
        return {
            "summary": {"rows": len(rows), "columns": len(cols)},
            "preview": rows[:20],
            "download": _data_uri(buf.getvalue().encode(), "text/csv"),
            "download_name": "converted.csv",
        }
    raise AppError(422, "Unknown conversion")


def tesseract_path() -> str | None:
    executable = get_settings().tesseract_path or shutil.which("tesseract")
    if executable:
        return executable
    if os.name == "nt" and (program_files := os.environ.get("ProgramFiles")):
        default = Path(program_files) / "Tesseract-OCR" / "tesseract.exe"
        if default.is_file():
            return str(default)
    return None


def ocr_image(data: bytes, language: str = "eng") -> dict:
    """Runs a local Tesseract binary on the uploaded image. Nothing is sent to a third party."""
    exe = tesseract_path()
    if not exe:
        raise AppError(409, "OCR is awaiting setup: install Tesseract OCR on the server or set SVE_TESSERACT_PATH")
    if not re.fullmatch(r"[a-z]{3}(\+[a-z]{3})*", language or ""):
        raise AppError(422, "Language must be a Tesseract code such as eng or eng+fra")
    try:
        done = subprocess.run([exe, "stdin", "stdout", "-l", language], input=data, capture_output=True, timeout=60, check=False)  # noqa: S603 - fixed local binary, argv list, no shell
    except (OSError, subprocess.TimeoutExpired) as e:
        raise AppError(502, f"OCR did not complete ({type(e).__name__})") from e
    if done.returncode != 0:
        raise AppError(422, "OCR could not read this file: " + done.stderr.decode(errors="replace")[:200])
    text = done.stdout.decode("utf-8", errors="replace").strip()
    return {"summary": {"characters": len(text), "words": len(text.split())}, "text": text or "(no text found)"}


# ================================================================ analytics connector health and backfill


def connector_health(db, ctx, site, days: int = 90) -> dict:
    from .integrations_models import Connection, MetricPoint, SyncRun

    since = utcnow().date() - timedelta(days=days)
    out = []
    for c in db.scalars(select(Connection).where(Connection.site_id == site.id, Connection.tenant_id == ctx.tenant.id)):
        last = db.scalar(select(SyncRun).where(SyncRun.connection_id == c.id).order_by(SyncRun.created_at.desc()).limit(1))
        have = {
            d
            for d in db.scalars(
                select(func.date(MetricPoint.day)).where(MetricPoint.connection_id == c.id, MetricPoint.day >= since).distinct()
            )
        }
        expected_end = utcnow().date() - timedelta(days=3)  # Search Console / GA4 finalisation lag
        gaps, start = [], None
        d = since
        while d <= expected_end:
            if d not in have and start is None:
                start = d
            if d in have and start is not None:
                gaps.append((start, d - timedelta(days=1)))
                start = None
            d += timedelta(days=1)
        if start is not None:
            gaps.append((start, expected_end))
        metric = c.provider in {"gsc", "ga4", "gbp", "bing"}
        out.append(
            {
                "connection": c.name,
                "provider": c.provider,
                "id": str(c.id),
                "state": "disconnected" if c.revoked_at else ("error" if c.last_error else "healthy"),
                "last_sync": last.created_at if last else None,
                "last_sync_state": last.state if last else "never",
                "last_error": c.last_error,
                "days_with_data": len(have) if metric else None,
                "missing_periods": [f"{a:%d %b} – {b:%d %b %Y}" for a, b in gaps] if metric else [],
                "attribution": (c.config or {}).get("attribution") if c.provider == "ga4" else None,
                "_gaps": gaps if metric and not c.revoked_at else [],
            }
        )
    return {"connections": out}


def backfill(db, ctx, site, days: int = 90) -> dict:
    """Queue one sync per missing period (max 6 per run). Idempotent per (connection, window)."""
    from .integrations import get_connection, queue_sync

    health = connector_health(db, ctx, site, days)
    queued = []
    for row in health["connections"]:
        c = get_connection(db, ctx, UUID(row["id"]), site_id=site.id)
        for a, b in row["_gaps"][:6]:
            run = queue_sync(db, ctx, c, {"start_date": a.isoformat(), "end_date": b.isoformat()}, f"backfill:{a}:{b}")
            queued.append({"connection": c.name, "window": f"{a} → {b}", "sync_run": str(run.id), "state": run.state})
    return {
        "message": f"Queued {len(queued)} backfill sync(s). Results appear once the worker finishes."
        if queued
        else "No missing periods found for metric connections.",
        "queued": queued,
    }


def ga4_attribution(db, ctx, site, connection_id, http=None) -> dict:
    """Reads the property's reporting attribution model and lookback windows (Admin API) and stores them with the
    connection so reports state which attribution definition key events and revenue were measured under."""
    from .integrations import GOOGLE_SCOPES, AdapterHTTP, connection_secrets, get_connection, refresh_google, require_connection

    ctx.require("site.manage")
    c = get_connection(db, ctx, UUID(str(connection_id)), site_id=site.id)
    if c.provider != "ga4":
        raise AppError(422, "Choose a GA4 connection")
    if c.revoked_at or c.status == "disconnected":
        raise AppError(409, "Reconnect GA4 before reading attribution settings")
    owned = http is None
    http = http or AdapterHTTP()
    try:
        refresh_google(db, c, http)
        require_connection(c, [GOOGLE_SCOPES["ga4"]])
        token = connection_secrets(c).get("access_token")
        if not token:
            raise AppError(409, "Authorize the GA4 connection first")
        r = http.request(
            "GET",
            f"https://analyticsadmin.googleapis.com/v1alpha/properties/{c.config['property_id']}/attributionSettings",
            headers={"Authorization": f"Bearer {token}"},
            retry=True,
        )
        if r.status_code >= 400:
            raise AppError(502, f"Google returned HTTP {r.status_code} for attribution settings")
        s = r.json()
    finally:
        if owned:
            http.close()
    attribution = {
        "reporting_model": s.get("reportingAttributionModel"),
        "acquisition_lookback": s.get("acquisitionConversionEventLookbackWindow"),
        "other_lookback": s.get("otherConversionEventLookbackWindow"),
        "read_at": utcnow().isoformat(),
    }
    c.config = {**(c.config or {}), "attribution": attribution}
    _audit(db, ctx, "connection.attribution_read", "connection", c.id, **attribution)
    db.commit()
    return {
        "message": "Attribution settings saved. Outcome reports include them with key events and revenue from this connection.",
        "attribution": attribution,
    }


# ================================================================ opt-in public directory and marketing pages

SLUG_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{1,48}[a-z0-9])")


def save_directory(db, ctx, *, listed: bool, slug: str, headline: str, services: str, regions: str, website: str, contact: str) -> dict:
    _owner_or_admin(ctx)
    if not listed:
        ctx.tenant.directory = {}
        _audit(db, ctx, "directory.unlisted", "tenant", ctx.tenant.id)
        db.commit()
        return {"message": "Your workspace is not listed in the public directory."}
    slug = (slug or "").strip().lower()
    if not SLUG_RE.fullmatch(slug):
        raise AppError(422, "Slug: 3-50 lowercase letters, digits or hyphens")
    clash = db.scalar(select(Tenant.id).where(Tenant.directory["slug"].astext == slug, Tenant.id != ctx.tenant.id))
    if clash:
        raise AppError(409, "That directory address is taken")
    split = lambda s: [x.strip() for x in (s or "").split(",") if x.strip()][:12]  # noqa: E731
    profile = {
        "listed": True,
        "slug": slug,
        "name": ctx.tenant.name,
        "headline": (headline or "").strip()[:160],
        "services": split(services),
        "regions": split(regions),
        "website": _https_public(website) if website else "",
        "contact": _https_public(contact) if contact else "",
        "consented_by": str(ctx.user.id),
        "updated": utcnow().isoformat(),
    }
    ctx.tenant.directory = profile
    _audit(db, ctx, "directory.listed", "tenant", ctx.tenant.id, slug=slug)
    db.commit()
    return {
        "message": "Listed. Your public profile is live.",
        "profile_url": f"{get_settings().base_url.rstrip('/')}/directory/{slug}",
        "profile": {k: v for k, v in profile.items() if k != "consented_by"},
    }


@router.get("/directory")
def directory(request: Request, q: str = "", region: str = "", db: Session = Depends(get_db)):
    rows = [t.directory for t in db.scalars(select(Tenant).where(Tenant.status == "active", Tenant.directory["listed"].astext == "true"))]
    needle, reg = q.strip().lower()[:80], region.strip().lower()[:60]
    hits = [
        d
        for d in rows
        if (not needle or needle in json.dumps([d.get("name"), d.get("headline"), d.get("services")]).lower())
        and (not reg or any(reg in r.lower() for r in d.get("regions", [])))
    ]
    regions = sorted({r for d in rows for r in d.get("regions", [])})
    return web.render(
        request,
        "directory.html",
        profiles=sorted(hits, key=lambda d: d.get("name", "").lower()),
        q=q,
        region=region,
        regions=regions,
        profile=None,
    )


@router.get("/directory/{slug}")
def directory_profile(request: Request, slug: str, db: Session = Depends(get_db)):
    t = db.scalar(select(Tenant).where(Tenant.status == "active", Tenant.directory["slug"].astext == slug.lower()[:50]))
    if t is None or not (t.directory or {}).get("listed"):
        raise AppError(404, "This profile is not listed")
    return web.render(request, "directory.html", profile=t.directory, profiles=None, q="", region="", regions=[])


@router.get("/pricing")
def pricing(request: Request):
    return web.render(request, "pricing.html", plans=tenancy.PLANS)


# ================================================================ billing administration and partner referrals


def invoices(db, ctx, http=None) -> dict:
    from .execution import _billing_config
    from .execution_models import Subscription
    from .integrations import AdapterHTTP

    ctx.require("members.manage")
    enabled, key, _, _ = _billing_config()
    sub = db.get(Subscription, ctx.tenant.id)
    entitlement = {
        "plan": ctx.tenant.plan,
        "subscription_status": sub.status if sub else "none",
        "period_end": sub.current_period_end if sub else None,
        "cancel_at_period_end": bool(sub and sub.cancel_at_period_end),
    }
    if not enabled or not key or not sub or not sub.provider_customer_id:
        return {
            "message": "Billing is not connected for this workspace, so there are no provider invoices to show.",
            "entitlement": entitlement,
            "invoices": [],
        }
    owned = http is None
    http = http or AdapterHTTP()
    try:
        r = http.request(
            "GET", "https://api.stripe.com/v1/invoices", auth=(key, ""), params={"customer": sub.provider_customer_id, "limit": 24}
        )
    finally:
        if owned:
            http.close()
    if r.status_code >= 400:
        raise AppError(502, f"Billing provider returned HTTP {r.status_code}")
    rows = [
        {
            "invoice": i.get("number") or i.get("id"),
            "id": i.get("id"),
            "status": i.get("status"),
            "total": f"{(i.get('total') or 0) / 100:.2f} {(i.get('currency') or '').upper()}",
            "discount": ", ".join(
                d.get("coupon", {}).get("name") or d.get("coupon", {}).get("id", "")
                for d in (i.get("discounts") or [])
                if isinstance(d, dict)
            )
            or "—",
            "date": date.fromtimestamp(i["created"]).isoformat() if i.get("created") else None,
            "pdf": i.get("invoice_pdf"),
        }
        for i in r.json().get("data", [])
    ]
    return {"entitlement": entitlement, "invoices": rows}


def request_refund(db, ctx, invoice_id: str, amount: str, reason: str) -> RefundRequest:
    from .execution import _owner

    _owner(ctx)
    try:
        cents = round(float(amount) * 100)
    except ValueError as e:
        raise AppError(422, "Amount must be a number") from e
    if not re.fullmatch(r"(in_|INV-)?[A-Za-z0-9_-]{3,100}", invoice_id or "") or not 1 <= cents <= 10_000_000:
        raise AppError(422, "Enter the invoice id and an amount between 0.01 and 100000")
    if len((reason or "").strip()) < 10:
        raise AppError(422, "Explain the reason (at least 10 characters)")
    row = RefundRequest(
        tenant_id=ctx.tenant.id,
        invoice_id=invoice_id,
        amount_cents=cents,
        reason=reason.strip()[:1000],
        requested_by=ctx.user.id,
        detail={},
    )
    db.add(row)
    db.flush()
    _audit(db, ctx, "billing.refund_requested", "refund_request", row.id, invoice=invoice_id, amount_cents=cents)
    db.commit()
    return row


def decide_refund(db, ctx, refund_id, decision: str, http=None) -> RefundRequest:
    """Platform superadmins decide. Submission to Stripe happens only when billing *and* refunds are explicitly enabled."""
    from .execution import _billing_config
    from .integrations import AdapterHTTP

    if not ctx.user.is_superadmin:
        raise AppError(403, "Only platform billing staff can decide refunds")
    row = db.scalar(select(RefundRequest).where(RefundRequest.tenant_id == ctx.tenant.id, RefundRequest.id == UUID(str(refund_id))))
    if row is None or row.state != "requested":
        raise AppError(409, "Refund is not awaiting a decision")
    if row.requested_by == ctx.user.id:
        raise AppError(409, "The requester cannot decide their own refund")
    row.decided_by = ctx.user.id
    if decision == "reject":
        row.state = "rejected"
    elif decision == "approve":
        enabled, key, _, _ = _billing_config()
        if enabled and key and get_settings().billing_refunds_enabled:
            owned = http is None
            http = http or AdapterHTTP()
            try:
                r = http.request(
                    "POST",
                    "https://api.stripe.com/v1/refunds",
                    auth=(key, ""),
                    data={"invoice": row.invoice_id, "amount": str(row.amount_cents), "metadata[refund_request]": str(row.id)},
                    headers={"Idempotency-Key": f"refund:{row.id}"},
                )
            finally:
                if owned:
                    http.close()
            if r.status_code >= 400:
                raise AppError(502, f"Billing provider returned HTTP {r.status_code}; the refund was not submitted")
            row.state, row.detail = "submitted", {"provider_refund": r.json().get("id")}
        else:
            row.state, row.detail = "approved", {"note": "Approved; provider submission is disabled in this environment"}
    else:
        raise AppError(422, "Decision must be approve or reject")
    _audit(db, ctx, f"billing.refund_{row.state}", "refund_request", row.id)
    db.commit()
    return row


def list_refunds(db, ctx) -> list[dict]:
    ctx.require("members.manage")
    return [
        {
            "id": str(r.id),
            "invoice": r.invoice_id,
            "amount": f"{r.amount_cents / 100:.2f} {r.currency.upper()}",
            "state": r.state,
            "reason": r.reason,
            "requested": r.created_at,
            **r.detail,
        }
        for r in db.scalars(select(RefundRequest).where(RefundRequest.tenant_id == ctx.tenant.id).order_by(RefundRequest.created_at.desc()))
    ]


PARTNER_RE = re.compile(r"[A-Z0-9][A-Z0-9-]{2,38}")


def set_partner_code(db, ctx, code: str) -> dict:
    from .execution import _owner

    _owner(ctx)
    code = (code or "").strip().upper()
    if not PARTNER_RE.fullmatch(code):
        raise AppError(422, "Partner code: 3-39 letters, digits or hyphens")
    if db.scalar(select(Tenant.id).where(Tenant.partner_code == code, Tenant.id != ctx.tenant.id)):
        raise AppError(409, "That partner code is taken")
    ctx.tenant.partner_code = code
    _audit(db, ctx, "partner.code_set", "tenant", ctx.tenant.id, code=code)
    db.commit()
    return partner_report(db, ctx)


def partner_report(db, ctx) -> dict:
    """Referred workspaces are reported in aggregate only (count by plan and month) - no customer names or contacts."""
    ctx.require("members.manage")
    code = ctx.tenant.partner_code
    if not code:
        return {"message": "Choose a partner code to start referring workspaces.", "referrals": []}
    month = func.to_char(Tenant.created_at, "YYYY-MM").label("month")
    rows = db.execute(
        select(month, Tenant.plan, func.count()).where(Tenant.referred_by == code).group_by(month, Tenant.plan).order_by(month)
    ).all()
    return {
        "partner_link": f"{get_settings().base_url.rstrip('/')}/signup?ref={code}",
        "code": code,
        "summary": {"referred_workspaces": sum(r[2] for r in rows), "paid_workspaces": sum(r[2] for r in rows if r[1] != "free")},
        "referrals": [{"month": m, "plan": p, "workspaces": n} for m, p, n in rows],
        "note": "Commission terms are agreed separately; this report counts attributed signups only.",
    }


def attribute_referral(db, tenant: Tenant, code: str | None) -> None:
    code = (code or "").strip().upper()
    if code and PARTNER_RE.fullmatch(code) and db.scalar(select(Tenant.id).where(Tenant.partner_code == code, Tenant.id != tenant.id)):
        tenant.referred_by = code


# ================================================================ public free-audit lead page


@router.get("/free-audit/{tenant_id}")
def free_audit_form(request: Request, tenant_id: UUID, db: Session = Depends(get_db)):
    from .execution_models import LeadPolicy

    tenant = db.get(Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise AppError(404, "Not found")
    bind_tenant(db, tenant_id)
    policy = db.get(LeadPolicy, tenant_id)
    enabled = bool(policy and policy.capture_enabled and policy.privacy_notice_url
                   and "free_audit_page" in (policy.permitted_sources or []))
    return web._pre_csrf_page(
        request, "free_audit.html", tenant=tenant, enabled=enabled, notice_version=(policy.privacy_notice_url if policy else ""), sent=False
    )


@router.post("/free-audit/{tenant_id}")
async def free_audit_submit(request: Request, tenant_id: UUID, db: Session = Depends(get_db)):
    from .execution import capture_lead
    from .execution_models import LeadPolicy

    form = await request.form()
    if not form.get("form_csrf") or form.get("form_csrf") != request.cookies.get(web.PRE_CSRF):
        raise AppError(403, "Form expired; reload and try again")
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise AppError(404, "Not found")
    bind_tenant(db, tenant_id)
    policy = db.get(LeadPolicy, tenant_id)
    data = {k: str(form.get(k, "")).strip()[:500] for k in ("name", "email", "company", "website", "goal")}
    if data["website"] and "://" not in data["website"]:
        data["website"] = "https://" + data["website"]  # visitors type "example.com"
    data.update(
        source="free_audit_page",
        consent=form.get("consent") == "yes",
        notice_version=policy.privacy_notice_url if policy else "",
        source_url=f"{get_settings().base_url.rstrip('/')}/free-audit/{tenant_id}",
    )
    try:
        capture_lead(db, tenant_id, data, ip=client_ip(request), honeypot=str(form.get("company_url", "")))
    except AppError as e:
        return web._pre_csrf_page(
            request,
            "free_audit.html",
            e.status,
            tenant=tenant,
            enabled=True,
            notice_version=data["notice_version"],
            sent=False,
            error=e.message,
            values=data,
        )
    return web._pre_csrf_page(request, "free_audit.html", tenant=tenant, enabled=True, notice_version=data["notice_version"], sent=True)


# ================================================================ locale preference


@router.post("/account/locale")
async def set_locale(request: Request, user: User = Depends(web_user), db: Session = Depends(get_db)):
    from .i18n import LOCALES

    form = await request.form()
    check_csrf(request, form.get("csrf"))
    loc = str(form.get("locale", "en"))
    if loc not in LOCALES:
        raise AppError(422, "Unsupported language")
    db.get(User, user.id).locale = loc
    db.commit()
    resp = web.redirect(web.safe_next(str(form.get("next", "/account"))))
    resp.set_cookie("sve_lang", loc, max_age=365 * 86400, httponly=True, secure=get_settings().cookie_secure, samesite="lax")
    return resp


@router.get("/lang")
def set_language_cookie(request: Request, locale: str = "en", next: str = "/"):  # noqa: A002 - query name shown to users
    from .i18n import LOCALES

    resp = web.redirect(web.safe_next(next))
    if locale in LOCALES:
        resp.set_cookie("sve_lang", locale, max_age=365 * 86400, httponly=True, secure=get_settings().cookie_secure, samesite="lax")
    return resp
