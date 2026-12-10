"""Tenant audit trail (PLT-006, SEC-010) and platform security log.

audit_events is append-only (DB trigger) and hash-chained per tenant: each row hashes the previous row's
hash plus its own canonical content, so any edit or deletion is detectable with verify_chain().
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .logs import request_id
from .models import AuditEvent, SecurityEvent

GENESIS = "0" * 64


def _digest(ev: AuditEvent) -> str:
    payload = json.dumps({
        "tenant_id": str(ev.tenant_id), "seq": ev.seq, "actor_type": ev.actor_type, "actor_id": ev.actor_id,
        "action": ev.action, "object_type": ev.object_type, "object_id": ev.object_id, "detail": ev.detail,
        "ip": ev.ip, "created_at": ev.created_at.astimezone(UTC).isoformat(timespec="microseconds"),
    }, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256((ev.prev_hash + payload).encode()).hexdigest()


def record(db: Session, tenant_id, action: str, *, actor_type: str = "user", actor_id="", object_type: str = "",
           object_id="", detail: dict | None = None, ip: str = "") -> AuditEvent:
    tid = str(tenant_id)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"audit:{tid}"})
    last = db.execute(select(AuditEvent.seq, AuditEvent.hash).where(AuditEvent.tenant_id == tenant_id)
                      .order_by(AuditEvent.seq.desc()).limit(1)).first()
    ev = AuditEvent(tenant_id=tenant_id, seq=(last.seq + 1) if last else 1, actor_type=actor_type, actor_id=str(actor_id),
                    action=action, object_type=object_type, object_id=str(object_id or ""),
                    detail=json.loads(json.dumps(detail or {}, default=str)), ip=ip[:64], request_id=request_id.get()[:64],
                    created_at=datetime.now(UTC), prev_hash=last.hash if last else GENESIS)
    ev.hash = _digest(ev)
    db.add(ev)
    db.flush()
    return ev


def verify_chain(db: Session, tenant_id) -> dict:
    prev, n = GENESIS, 0
    stmt = select(AuditEvent).where(AuditEvent.tenant_id == tenant_id).order_by(AuditEvent.seq).execution_options(autoflush=False)
    for ev in db.scalars(stmt).yield_per(500):
        n += 1
        if ev.seq != n or ev.prev_hash != prev or _digest(ev) != ev.hash:
            return {"ok": False, "checked": n, "broken_at_seq": ev.seq}
        prev = ev.hash
    return {"ok": True, "checked": n}


def security_event(db: Session, action: str, *, email: str | None = None, user_id=None, ip: str = "", detail: dict | None = None) -> None:
    db.add(SecurityEvent(action=action, email=email, user_id=user_id, ip=ip[:64], detail=detail or {}))
