"""Durable job queue on Postgres (FOR UPDATE SKIP LOCKED) plus the worker loop (OPS-003, EXE-010, EXE-012).

Jobs share the database with the data they produce, so "create run + enqueue its job" is one transaction.
Retries use exponential backoff; exhausted jobs move to dead_letter. Expired leases (crashed worker) are
re-queued and crawls resume from stored pages. Idempotency keys make duplicate enqueues no-ops.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import traceback
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .config import get_settings
from .db import SessionLocal, bind_tenant
from .logs import redact_text, request_id
from .models import Job

log = logging.getLogger(__name__)

_CLAIM = text("""
UPDATE jobs SET state = 'running', attempts = attempts + 1, locked_by = :worker, locked_at = now()
WHERE id = (SELECT id FROM jobs WHERE state = 'queued' AND run_after <= now()
            ORDER BY run_after, created_at FOR UPDATE SKIP LOCKED LIMIT 1)
RETURNING id""")
_RECLAIM = text("""
UPDATE jobs SET state = 'queued', locked_by = NULL,
       history = history || jsonb_build_array(jsonb_build_object('at', now(), 'event', 'lease_expired', 'worker', locked_by))
WHERE state = 'running' AND locked_at < now() - make_interval(secs => :lease)""")


class PermanentError(Exception):
    """Do not retry (e.g. referenced object no longer exists)."""


def _now() -> datetime:
    return datetime.now(UTC)


def enqueue(db: Session, kind: str, payload: dict, *, tenant_id=None, key: str | None = None,
            run_after: datetime | None = None, max_attempts: int = 3) -> uuid.UUID:
    payload = {**payload, "_request_id": request_id.get()}
    stmt = insert(Job).values(id=uuid.uuid4(), tenant_id=tenant_id, kind=kind, payload=payload, idempotency_key=key,
                              max_attempts=max_attempts, run_after=run_after or _now(), history=[])
    jid = db.scalar(stmt.on_conflict_do_nothing(index_elements=["idempotency_key"]).returning(Job.id))
    return jid or db.scalar(select(Job.id).where(Job.idempotency_key == key))


def heartbeat(job_id) -> None:
    from .operations_models import WorkerHeartbeat
    with SessionLocal() as db:
        db.execute(update(Job).where(Job.id == job_id).values(locked_at=_now()))
        worker = db.scalar(select(Job.locked_by).where(Job.id == job_id))
        if worker:
            db.merge(WorkerHeartbeat(worker_id=worker, seen_at=_now()))
        db.commit()


def _event(job: Job, event: str, **extra) -> None:
    job.history = [*job.history, {"at": _now().isoformat(), "event": event, "attempt": job.attempts, **extra}][-50:]


def _finish(db: Session, job: Job, state: str, error: str | None = None) -> None:
    job.state, job.finished_at, job.locked_by, job.last_error = state, _now(), None, error
    _event(job, state, **({"error": error[:500]} if error else {}))
    db.commit()


def _on_dead_letter(db: Session, job: Job, error: str) -> None:
    if job.kind == "crawl":
        from .models import CrawlRun

        run = db.get(CrawlRun, uuid.UUID(job.payload["run_id"]))
        if run and run.state in ("queued", "running"):
            run.state, run.finished_at, run.error = "failed", _now(), error[:2000]


# ---------------------------------------------------------------- handlers


def handle_crawl(db: Session, job: Job, fetcher=None, stop: threading.Event | None = None) -> str:
    from .models import CrawlRun, Site
    from .politeness import host_lock

    run = db.get(CrawlRun, uuid.UUID(job.payload["run_id"]))
    if run is None or str(run.tenant_id) != str(job.tenant_id):
        raise PermanentError("crawl run not found for this tenant")
    if run.state not in ("queued", "running"):
        return "succeeded"
    site = db.get(Site, run.site_id)
    with host_lock(site.domain):
        return _handle_crawl_locked(db, job, fetcher=fetcher, stop=stop)


def _handle_crawl_locked(db: Session, job: Job, fetcher=None, stop: threading.Event | None = None) -> str:
    from . import audit, crawler, findings, tenancy
    from .models import CrawlRun, Site
    from .net import Fetcher

    run = db.get(CrawlRun, uuid.UUID(job.payload["run_id"]))
    if run is None or str(run.tenant_id) != str(job.tenant_id):
        raise PermanentError("crawl run not found for this tenant")
    if run.state not in ("queued", "running"):
        return "succeeded"  # idempotent re-delivery
    site = db.get(Site, run.site_id)
    run.state, run.started_at = "running", run.started_at or _now()
    db.commit()
    s = get_settings()
    own = fetcher is None
    fetcher = fetcher or Fetcher(run.config.get("user_agent", s.user_agent), timeout=s.crawl_timeout_s, max_bytes=s.crawl_max_bytes)

    def should_stop() -> str | None:
        if stop is not None and stop.is_set():
            return "shutdown: worker stopping"
        p = tenancy.is_paused(db, run.tenant_id, site.id, "crawl")
        return f"paused ({p.scope}): {p.reason}" if p else None

    try:
        outcome = crawler.crawl(db, run, site, fetcher, heartbeat=lambda: heartbeat(job.id), should_stop=should_stop)
        summary = findings.finalize_run(db, run, site)
        run.state, run.finished_at = outcome, _now()
        audit.record(db, run.tenant_id, "crawl.finished", actor_type="service", actor_id="worker", object_type="crawl_run",
                     object_id=run.id, detail={"state": outcome, "findings": summary, "stopped_reason": run.stats.get("stopped_reason")})
        from .execution import notify_member
        from .models import Membership, Tenant, User
        recipients = db.scalars(select(Membership).where(Membership.tenant_id == run.tenant_id,
                                                         Membership.role.in_(("owner", "admin", "specialist")))).all()
        tenant = db.get(Tenant, run.tenant_id)
        for member in recipients:
            user = db.get(User, member.user_id)
            if user is not None and user.disabled_at is None:
                ctx = tenancy.Ctx(user, tenant, member.role)
                notify_member(db, ctx, user.id, "crawl_completed", f"Crawl {outcome}: {site.domain}",
                              {"run_id": str(run.id), "site_id": str(site.id), "state": outcome}, f"crawl:{run.id}:{outcome}")
        db.commit()
    finally:
        if own:
            fetcher.close()
    return "succeeded" if outcome == "completed" else "partial"


def handle_schedule_crawl(db: Session, job: Job, fetcher=None, stop=None) -> str:
    """Recurring audit: request a crawl, then schedule the next one (self-perpetuating, no cron needed)."""
    from . import tenancy
    from .errors import AppError
    from .models import Site, Tenant

    site = db.get(Site, uuid.UUID(job.payload["site_id"]))
    if site is None or not site.crawl_interval_days:
        return "cancelled"
    tenant = db.get(Tenant, site.tenant_id)
    try:
        tenancy.request_crawl(db, tenant, site, actor=None, trigger="scheduled")
    except AppError as e:  # paused, quota, already running: skip this cycle, keep the schedule
        db.rollback()
        log.info("scheduled crawl skipped", extra={"ctx": {"site_id": str(site.id), "reason": e.message}})
    nxt = _now() + timedelta(days=site.crawl_interval_days)
    enqueue(db, "schedule_crawl", {"site_id": str(site.id)}, tenant_id=site.tenant_id,
            key=f"schedule:{site.id}:{nxt:%Y-%m-%d}", run_after=nxt)
    db.commit()
    return "succeeded"


def handle_maintenance(db: Session, job: Job, fetcher=None, stop=None) -> str:
    """Retention: drop raw HTML past the retention window, expired sessions/resets, old security events."""
    from .models import AuthSession, Page, PasswordReset, SecurityEvent, Tenant

    s = get_settings()
    cutoff = _now() - timedelta(days=s.html_retention_days)
    purged = 0
    for tid in db.scalars(select(Tenant.id)).all():  # pages are RLS-protected: purge tenant by tenant
        bind_tenant(db, tid)
        purged += db.execute(update(Page).where(Page.fetched_at < cutoff, Page.html_gz.is_not(None)).values(html_gz=None)).rowcount
        db.commit()
    bind_tenant(db, None)
    db.execute(AuthSession.__table__.delete().where(AuthSession.expires_at < _now() - timedelta(days=7)))
    db.execute(PasswordReset.__table__.delete().where(PasswordReset.expires_at < _now() - timedelta(days=7)))
    db.execute(SecurityEvent.__table__.delete().where(SecurityEvent.created_at < _now() - timedelta(days=180)))
    nxt = _now() + timedelta(days=1)
    enqueue(db, "maintenance", {}, key=f"maintenance:{nxt:%Y-%m-%d}", run_after=nxt)
    db.commit()
    log.info("maintenance done", extra={"ctx": {"html_purged": purged}})
    return "succeeded"


HANDLERS = {"crawl": handle_crawl, "schedule_crawl": handle_schedule_crawl, "maintenance": handle_maintenance}


def register_workflows():
    # Import after the queue functions are defined to avoid circular service imports.
    from . import execution, integrations, intelligence
    HANDLERS.update(integrations.HANDLERS)
    HANDLERS["model_task"] = intelligence.handle_model_task
    from .cms_automation import handle_metadata_rule_batch

    HANDLERS["metadata_rule_batch"] = handle_metadata_rule_batch
    HANDLERS.update(execute_change=execution.handle_execute_change, deliver_outbox=execution.handle_deliver_outbox,
                    commercial_maintenance=execution.handle_commercial_maintenance)


# ---------------------------------------------------------------- execution


def claim(worker_id: str):
    with SessionLocal() as db:
        db.execute(_RECLAIM, {"lease": get_settings().job_lease_s})
        jid = db.scalar(_CLAIM, {"worker": worker_id})
        db.commit()
        return jid


def run_one(worker_id: str = "inline", *, fetcher=None, stop: threading.Event | None = None) -> bool:
    """Claim and run one due job. Returns False when the queue had nothing due."""
    from . import crawler, tenancy
    from .politeness import HostBusy
    register_workflows()

    jid = claim(worker_id)
    if jid is None:
        return False
    token = request_id.set(f"job:{jid}")
    try:
        with SessionLocal() as db:
            job = db.get(Job, jid)
            bind_tenant(db, job.tenant_id)
            if job.attempts > job.max_attempts:
                _on_dead_letter(db, job, "max attempts exceeded")
                _finish(db, job, "dead_letter", "max attempts exceeded (lease expiries)")
                return True
            if job.tenant_id and (p := tenancy.is_paused(db, job.tenant_id, job.payload.get("site_id"), job.kind)):
                job.state, job.attempts, job.locked_by = "queued", job.attempts - 1, None
                job.run_after = _now() + timedelta(minutes=5)
                _event(job, "deferred_paused", reason=p.reason)
                db.commit()
                return True
            handler = HANDLERS.get(job.kind)
            try:
                if handler is None:
                    raise PermanentError(f"no handler for job kind {job.kind!r}")
                _finish(db, job, handler(db, job, fetcher=fetcher, stop=stop))
            except HostBusy as e:
                db.rollback()
                job = db.get(Job, jid)
                job.state, job.attempts, job.locked_by, job.locked_at = "queued", max(0, job.attempts - 1), None, None
                job.run_after = _now() + timedelta(seconds=e.retry_after)
                _event(job, "deferred_host_busy", host=e.host, retry_after_seconds=e.retry_after)
                db.commit()
            except crawler.Interrupted as e:
                db.rollback()
                job = db.get(Job, jid)
                job.state, job.attempts, job.locked_by = "queued", job.attempts - 1, None
                _event(job, "interrupted", reason=str(e))
                db.commit()
            except Exception as e:
                db.rollback()
                err = redact_text(f"{type(e).__name__}: {e}")
                log.error("job failed", extra={"ctx": {"job_id": str(jid), "kind": job.kind, "error": err,
                                                       "trace": traceback.format_exc()[-2000:]}})
                bind_tenant(db, job.tenant_id)
                job = db.get(Job, jid)
                if isinstance(e, PermanentError) or job.attempts >= job.max_attempts:
                    _on_dead_letter(db, job, err)
                    _finish(db, job, "dead_letter", err)
                else:
                    job.state, job.locked_by, job.last_error = "queued", None, err
                    job.run_after = _now() + timedelta(seconds=30 * 2 ** job.attempts)
                    _event(job, "retry_scheduled", error=err[:500])
                    db.commit()
    finally:
        request_id.reset(token)
    return True


def work(stop: threading.Event, poll_s: float = 2.0) -> None:
    from .operations_models import WorkerHeartbeat
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    with SessionLocal() as db:
        enqueue(db, "maintenance", {}, key=f"maintenance:{_now():%Y-%m-%d}")
        enqueue(db, "measurement_maintenance", {}, key=f"measurement_maintenance:{_now():%Y-%m-%d}")
        enqueue(db, "commercial_maintenance", {}, key=f"commercial_maintenance:{_now():%Y-%m-%d}")
        db.commit()
    log.info("worker started", extra={"ctx": {"worker": worker_id}})
    while not stop.is_set():
        try:
            with SessionLocal() as db:
                db.merge(WorkerHeartbeat(worker_id=worker_id, seen_at=_now()))
                db.commit()
            busy = run_one(worker_id, stop=stop)
        except Exception:  # e.g. database briefly unavailable: back off, keep the worker alive
            log.exception("worker loop error")
            busy = False
        if not busy:
            stop.wait(poll_s)
    log.info("worker stopped", extra={"ctx": {"worker": worker_id}})
