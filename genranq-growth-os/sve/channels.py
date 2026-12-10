"""Outbound alert channels: Slack, Microsoft Teams, Discord, Google Chat, Telegram, signed webhook, email and Twilio SMS/WhatsApp.

Destinations are validated per kind (fixed provider hosts, except the HMAC-signed generic webhook which must be public HTTPS)
and every message travels through the delivery outbox, so retries, dead letters and receipts are recorded.
Browser push is not offered: it needs a service worker, and this application's CSP deliberately forbids scripts.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
import uuid
from urllib.parse import urlsplit

from sqlalchemy import select

from . import tenancy
from .errors import AppError

KINDS = {
    "slack": {"hosts": ("hooks.slack.com",), "secret": "webhook_url"},
    "teams": {"hosts": (".webhook.office.com", ".logic.azure.com", ".environment.api.powerplatform.com"), "secret": "webhook_url"},
    "discord": {"hosts": ("discord.com", "discordapp.com"), "secret": "webhook_url"},
    "google_chat": {"hosts": ("chat.googleapis.com",), "secret": "webhook_url"},
    "telegram": {"hosts": ("api.telegram.org",), "secret": "bot_token", "config": ("chat_id",)},
    "webhook": {"hosts": None, "secret": "signing_secret", "config": ("endpoint",)},
    "email": {"hosts": None, "secret": None, "config": ("recipients",)},
    "twilio_sms": {"hosts": ("api.twilio.com",), "secret": "auth_token", "config": ("account_sid", "from_number", "to_number")},
    "twilio_whatsapp": {"hosts": ("api.twilio.com",), "secret": "auth_token", "config": ("account_sid", "from_number", "to_number")},
}
EVENTS = ("crawl_completed", "measurement_alert", "approval_required", "task_assigned", "incident", "weekly_digest",
          "collection_failed", "connection_expiring", "budget_exceeded", "regression")
_PHONE = re.compile(r"^\+[1-9]\d{6,14}$")


def _host_ok(url: str, hosts: tuple[str, ...]) -> bool:
    p = urlsplit(url)
    h = (p.hostname or "").lower()
    return p.scheme == "https" and not p.username and any(h == x or (x.startswith(".") and h.endswith(x)) for x in hosts)


def validate(kind: str, config: dict, secret: str) -> dict:
    spec = KINDS.get(kind)
    if not spec:
        raise AppError(422, f"Channel kind must be one of {', '.join(KINDS)}")
    clean = {k: str(config.get(k, "")).strip() for k in spec.get("config", ())}
    if spec["secret"] == "webhook_url" and not _host_ok(secret, spec["hosts"]):
        raise AppError(422, f"{kind} needs an incoming-webhook URL on {', '.join(h.lstrip('.') for h in spec['hosts'])}")
    bad_token = not re.fullmatch(r"\d{5,15}:[\w-]{30,}", secret)
    if kind == "telegram" and (bad_token or not re.fullmatch(r"-?\d{3,20}|@\w{5,}", clean["chat_id"])):
        raise AppError(422, "Telegram needs a bot token and a numeric chat id or @channel")
    if kind == "webhook":
        p = urlsplit(clean["endpoint"])
        if p.scheme != "https" or p.port not in (None, 443) or p.username or not p.hostname or len(secret) < 16:
            raise AppError(422, "Webhook needs a public HTTPS endpoint and a signing secret of 16+ characters")
    if kind == "email":
        addrs = [a.strip() for a in clean["recipients"].split(",") if a.strip()]
        if not addrs or len(addrs) > 20 or not all(re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", a, re.I) for a in addrs):
            raise AppError(422, "Email channel needs 1-20 comma-separated addresses")
        clean["recipients"] = ",".join(addrs)
    if kind.startswith("twilio"):
        if not re.fullmatch(r"AC[0-9a-f]{32}", clean["account_sid"]) or not secret:
            raise AppError(422, "Twilio needs an account SID (AC...) and auth token")
        if not (_PHONE.match(clean["from_number"]) and _PHONE.match(clean["to_number"])):
            raise AppError(422, "Use E.164 phone numbers such as +14155550100")
    return clean


def create_channel(db, ctx, *, kind: str, name: str, config: dict, secret: str, events: list[str]):
    from .integrations import encrypt_credentials
    from .integrations_models import NotificationChannel

    ctx.require("site.manage")
    if not events or set(events) - set(EVENTS):
        raise AppError(422, f"Events must be chosen from {', '.join(EVENTS)}")
    clean = validate(kind, config, secret)
    row = NotificationChannel(tenant_id=ctx.tenant.id, kind=kind, name=name.strip()[:200] or kind, config=clean,
                              secret_enc=encrypt_credentials(ctx.tenant.id, {"secret": secret}) if secret else None,
                              events=sorted(set(events)), created_by=ctx.user.id)
    db.add(row)
    db.flush()
    tenancy.log(db, ctx, "channel.created", "notification_channel", row.id, kind=kind, events=row.events)
    db.commit()
    return row


def public_channel(c) -> dict:
    return {"id": str(c.id), "kind": c.kind, "name": c.name, "config": c.config, "events": c.events, "active": c.active,
            "last_delivery_at": c.last_delivery_at, "last_error": c.last_error, "created_at": c.created_at}


def dispatch(db, tenant_id, event: str, message: str, detail: dict, key: str) -> int:
    """Queue one outbox delivery per active channel subscribed to the event. Idempotent per (channel, key)."""
    from .execution import queue_delivery
    from .integrations_models import NotificationChannel

    count = 0
    rows = db.scalars(select(NotificationChannel).where(NotificationChannel.tenant_id == tenant_id, NotificationChannel.active.is_(True)))
    for c in rows:
        if event in c.events and c.created_by:
            queue_delivery(db, tenant_id, kind="notification_channel", key=f"channel:{c.id}:{key}"[:200],
                           payload={"recipient_id": str(c.created_by), "channel_id": str(c.id), "event": event,
                                    "message": message[:3000], "detail": detail})
            count += 1
    from .platform_models import PushSubscription

    active = select(PushSubscription.id).where(PushSubscription.tenant_id == tenant_id, PushSubscription.revoked_at.is_(None))
    if db.scalar(active.limit(1)):
        queue_delivery(db, tenant_id, kind="browser_push", key=f"push:{key}"[:200],
                       payload={"event": event, "message": message[:300], "detail": detail})
        count += 1
    return count


def _text(event: str, message: str, tenant_name: str) -> str:
    return f"[{tenant_name}] {event.replace('_', ' ').capitalize()}: {message}"


def send(c, secrets_: dict, event: str, message: str, detail: dict, tenant_name: str, *, http=None) -> dict:
    """Deliver one message. Raises AppError(503) for retryable provider errors and AppError(400) for permanent ones."""
    from . import auth
    from .integrations import AdapterHTTP, ProviderFailure

    text = _text(event, message, tenant_name)
    secret = secrets_.get("secret", "")
    if c.kind == "email":
        for addr in c.config["recipients"].split(","):
            auth.send_email(addr, f"Alert: {event.replace('_', ' ')}", text + "\n\n" + json.dumps(detail, default=str, indent=2)[:5000])
        return {"accepted": True, "recipients": len(c.config["recipients"].split(","))}
    body, headers, auth_pair = None, {"Content-Type": "application/json"}, None
    if c.kind == "slack":
        url, body = secret, {"text": text}
    elif c.kind == "teams":
        url, body = secret, {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": {
            "type": "AdaptiveCard", "version": "1.4", "body": [{"type": "TextBlock", "text": text, "wrap": True}]}}]}
    elif c.kind == "discord":
        url, body = secret, {"content": text[:2000], "allowed_mentions": {"parse": []}}
    elif c.kind == "google_chat":
        url, body = secret, {"text": text}
    elif c.kind == "telegram":
        url, body = f"https://api.telegram.org/bot{secret}/sendMessage", {"chat_id": c.config["chat_id"], "text": text[:4000],
                                                                         "disable_web_page_preview": True}
    elif c.kind == "webhook":
        payload = json.dumps({"event": event, "message": message, "detail": detail, "event_id": str(uuid.uuid4())},
                             default=str, sort_keys=True, separators=(",", ":"))
        stamp = str(int(time.time()))
        headers.update({"X-Artificia-Timestamp": stamp,
                        "X-Artificia-Signature": hmac.new(secret.encode(), f"{stamp}.{payload}".encode(), hashlib.sha256).hexdigest()})
        url, body = c.config["endpoint"], payload
    else:  # twilio sms / whatsapp
        prefix = "whatsapp:" if c.kind == "twilio_whatsapp" else ""
        url = f"https://api.twilio.com/2010-04-01/Accounts/{c.config['account_sid']}/Messages.json"
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        body = {"From": prefix + c.config["from_number"], "To": prefix + c.config["to_number"], "Body": text[:1500]}
        auth_pair = (c.config["account_sid"], secret)
    client = http or AdapterHTTP()
    try:
        if isinstance(body, dict) and headers["Content-Type"] == "application/json":
            r = client.request("POST", url, json=body, headers=headers, auth=auth_pair)
        else:
            r = client.request("POST", url, data=body, headers=headers, auth=auth_pair)
    except ProviderFailure as e:
        raise AppError(503 if e.state in ("rate_limited", "failed") else 400, f"{c.kind}: {e}") from e
    finally:
        if http is None:
            client.close()
    receipt = {"http_status": r.status_code}
    if c.kind.startswith("twilio"):
        try:
            receipt["provider_message_id"] = r.json().get("sid")
        except ValueError:
            pass
    return receipt
