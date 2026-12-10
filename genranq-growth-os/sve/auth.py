"""Authentication: scrypt passwords, opaque server-side sessions, TOTP MFA, throttling, password reset,
CSRF tokens (PLT-003, SEC-005). Everything here is stdlib except Fernet for TOTP secrets at rest."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import smtplib
import struct
import time
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from functools import lru_cache
from urllib.parse import quote

from cryptography.fernet import Fernet
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from .audit import security_event
from .config import get_settings
from .errors import AppError
from .models import AuthSession, PasswordReset, SecurityEvent, User

log = logging.getLogger(__name__)

_SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024, "dklen": 32}
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
THROTTLE_WINDOW = timedelta(minutes=15)
MAX_FAILS_PER_EMAIL, MAX_FAILS_PER_IP = 5, 20


def utcnow() -> datetime:
    return datetime.now(UTC)


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, dk = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             maxmem=_SCRYPT["maxmem"], dklen=len(base64.b64decode(dk)))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, base64.b64decode(dk))


@lru_cache
def _dummy_hash() -> str:  # equalises timing for unknown emails
    return hash_password(secrets.token_urlsafe(16))


def validate_credentials(email: str, password: str) -> str:
    email = email.strip().lower()
    if not _EMAIL.match(email) or len(email) > 320:
        raise AppError(422, "Enter a valid email address")
    if not 12 <= len(password) <= 256:
        raise AppError(422, "Password must be 12-256 characters")
    return email


def token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# ---------------------------------------------------------------- sessions


def create_session(db: Session, user: User, ip: str, ua: str, *, mfa_pending: bool = False) -> str:
    raw = secrets.token_urlsafe(32)
    db.add(AuthSession(user_id=user.id, token_hash=token_hash(raw), mfa_pending=mfa_pending, ip=ip[:64], user_agent=ua[:300],
                       expires_at=utcnow() + timedelta(hours=get_settings().session_ttl_hours)))
    return raw


def resolve_session(db: Session, raw: str | None, *, allow_mfa_pending: bool = False) -> tuple[AuthSession, User] | None:
    if not raw:
        return None
    s = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(raw)))
    now = utcnow()
    idle = timedelta(minutes=get_settings().session_idle_minutes)
    if s is None or s.revoked_at or s.expires_at <= now or s.last_seen_at < now - idle:
        return None
    if s.mfa_pending and not allow_mfa_pending:
        return None
    user = db.get(User, s.user_id)
    if user is None or user.disabled_at:
        return None
    if now - s.last_seen_at > timedelta(minutes=1):
        s.last_seen_at = now
        db.commit()
    return s, user


def revoke_session(db: Session, raw: str | None) -> None:
    if raw:
        db.execute(update(AuthSession).where(AuthSession.token_hash == token_hash(raw)).values(revoked_at=utcnow()))
        db.commit()


def _failures(db: Session, email: str | None, ip: str) -> tuple[int, int]:
    since = utcnow() - THROTTLE_WINDOW
    base = select(func.count()).select_from(SecurityEvent).where(
        SecurityEvent.action.in_(("login_failed", "mfa_failed")), SecurityEvent.created_at > since)
    by_email = db.scalar(base.where(SecurityEvent.email == email)) if email else 0
    return by_email, db.scalar(base.where(SecurityEvent.ip == ip))


def _throttle(db: Session, email: str | None, ip: str) -> None:
    by_email, by_ip = _failures(db, email, ip)
    if by_email >= MAX_FAILS_PER_EMAIL or by_ip >= MAX_FAILS_PER_IP:
        security_event(db, "login_throttled", email=email, ip=ip)
        db.commit()
        raise AppError(429, "Too many failed attempts. Try again in 15 minutes.")


def login(db: Session, email: str, password: str, ip: str, ua: str, *, totp: str | None = None) -> tuple[str, bool]:
    """Returns (session token, mfa_pending). With `totp` supplied (API clients) MFA completes in one step."""
    email = email.strip().lower()
    _throttle(db, email, ip)
    user = db.scalar(select(User).where(User.email == email))
    ok = verify_password(password, user.password_hash if user else _dummy_hash())
    if user is None or not ok or user.disabled_at:
        security_event(db, "login_failed", email=email, ip=ip)
        db.commit()
        raise AppError(401, "Invalid email or password")
    pending = user.totp_enabled
    if pending and totp is not None:
        if not _consume_totp(user, totp):
            security_event(db, "mfa_failed", email=email, user_id=user.id, ip=ip)
            db.commit()
            raise AppError(401, "Invalid authentication code")
        pending = False
    token = create_session(db, user, ip, ua, mfa_pending=pending)
    security_event(db, "login_mfa_pending" if pending else "login_succeeded", email=email, user_id=user.id, ip=ip)
    db.commit()
    return token, pending


def complete_mfa(db: Session, raw: str, code: str, ip: str, ua: str) -> str:
    res = resolve_session(db, raw, allow_mfa_pending=True)
    if res is None:
        raise AppError(401, "Session expired, sign in again")
    s, user = res
    _throttle(db, user.email, ip)
    if not _consume_totp(user, code):
        security_event(db, "mfa_failed", email=user.email, user_id=user.id, ip=ip)
        db.commit()
        raise AppError(401, "Invalid authentication code")
    s.revoked_at = utcnow()  # rotate the token once MFA succeeds
    token = create_session(db, user, ip, ua)
    security_event(db, "login_succeeded", email=user.email, user_id=user.id, ip=ip, detail={"mfa": True})
    db.commit()
    return token


# ---------------------------------------------------------------- TOTP (RFC 6238)


@lru_cache
def _fernet() -> Fernet:
    key = hashlib.sha256(b"sve-totp:" + get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def hotp(key: bytes, counter: int, digits: int = 6) -> str:
    mac = hmac.new(key, struct.pack(">Q", counter), "sha1").digest()
    o = mac[-1] & 0x0F
    return str((struct.unpack(">I", mac[o:o + 4])[0] & 0x7FFFFFFF) % 10**digits).zfill(digits)


def totp_match(secret_b32: str, code: str, after_step: int, now: float | None = None) -> int | None:
    """Return the matched 30s step (window +/-1), refusing steps already used (replay protection)."""
    key = base64.b32decode(secret_b32)
    step = int((time.time() if now is None else now) // 30)
    code = code.strip().replace(" ", "")
    for s in (step - 1, step, step + 1):
        if s > after_step and hmac.compare_digest(hotp(key, s), code):
            return s
    return None


def _consume_totp(user: User, code: str) -> bool:
    if not user.totp_secret_enc:
        return False
    step = totp_match(_fernet().decrypt(user.totp_secret_enc.encode()).decode(), code, user.totp_last_step)
    if step is None:
        return False
    user.totp_last_step = step
    return True


def start_totp(user: User) -> tuple[str, str]:
    if user.totp_enabled:
        raise AppError(409, "Disable the existing authenticator with a current code before enrolling another")
    secret = base64.b32encode(os.urandom(20)).decode()
    user.totp_secret_enc, user.totp_enabled = _fernet().encrypt(secret.encode()).decode(), False
    return secret, f"otpauth://totp/Artificia:{quote(user.email)}?secret={secret}&issuer=Artificia"


def confirm_totp(db: Session, user: User, code: str, ip: str) -> None:
    if not _consume_totp(user, code):
        raise AppError(400, "That code did not match. Check your device clock and try again.")
    user.totp_enabled = True
    security_event(db, "mfa_enabled", email=user.email, user_id=user.id, ip=ip)


def disable_totp(db: Session, user: User, code: str, ip: str) -> None:
    if not _consume_totp(user, code):
        raise AppError(400, "Invalid authentication code")
    user.totp_enabled, user.totp_secret_enc = False, None
    security_event(db, "mfa_disabled", email=user.email, user_id=user.id, ip=ip)


# ---------------------------------------------------------------- password reset


def send_email(to: str, subject: str, body: str) -> None:
    s = get_settings()
    if not s.smtp_host:
        if s.env == "prod":
            log.error("SMTP not configured; email to %s not sent", to)
        else:
            log.warning("DEV email (SMTP not configured) to=%s subject=%s\n%s", to, subject, body)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
    msg.set_content(body)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
        smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)


def request_reset(db: Session, email: str, ip: str) -> None:
    """Always behaves the same whether or not the account exists (no enumeration)."""
    email = email.strip().lower()
    since = utcnow() - timedelta(hours=1)
    recent = db.scalar(select(func.count()).select_from(SecurityEvent).where(
        SecurityEvent.action == "reset_requested", SecurityEvent.created_at > since,
        or_(SecurityEvent.email == email, SecurityEvent.ip == ip)))
    security_event(db, "reset_requested", email=email, ip=ip)
    user = db.scalar(select(User).where(User.email == email))
    if user and recent < 5:
        raw = secrets.token_urlsafe(32)
        db.add(PasswordReset(user_id=user.id, token_hash=token_hash(raw), expires_at=utcnow() + timedelta(minutes=30)))
        send_email(email, "Reset your Artificia password",
                   f"Use this link within 30 minutes to set a new password:\n{get_settings().base_url}/reset/{raw}\n\n"
                   "If you did not ask for this, ignore this email.")
    db.commit()


def reset_password(db: Session, raw: str, new_password: str, ip: str) -> None:
    pr = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == token_hash(raw)))
    if pr is None or pr.used_at or pr.expires_at <= utcnow():
        raise AppError(400, "This reset link is invalid or has expired")
    user = db.get(User, pr.user_id)
    validate_credentials(user.email, new_password)
    user.password_hash = hash_password(new_password)
    pr.used_at = utcnow()
    db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
    security_event(db, "password_reset", email=user.email, user_id=user.id, ip=ip)
    db.commit()


# ---------------------------------------------------------------- CSRF


def csrf_token(session_raw: str) -> str:
    return hmac.new(get_settings().secret_key.encode(), b"csrf:" + token_hash(session_raw).encode(), "sha256").hexdigest()


def csrf_ok(session_raw: str | None, submitted: str | None) -> bool:
    return bool(session_raw and submitted) and hmac.compare_digest(csrf_token(session_raw), submitted)
