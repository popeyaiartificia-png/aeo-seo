"""Structured JSON logging with a correlation id that follows a request or job (OPS-001)."""

import json
import logging
import re
import threading
from contextvars import ContextVar
from urllib.parse import unquote, urlsplit, urlunsplit

request_id: ContextVar[str] = ContextVar("request_id", default="")
_SECRET_KEYS = ("password", "passwd", "token", "secret", "authorization", "cookie", "credential", "verifier", "api_key", "private_key")
_SECRET_EXACT = {"key", "code", "state", "csrf", "xsrf", "session", "sessionid", "signature", "assertion", "samlresponse"}
_SAFE_STATES = {
    "queued",
    "running",
    "succeeded",
    "completed",
    "partial",
    "failed",
    "cancelled",
    "blocked",
    "paused",
    "active",
    "inactive",
    "pending",
    "connected",
    "disconnected",
    "expired",
    "permission_missing",
    "rate_limited",
    "draft",
    "approved",
    "rejected",
    "open",
    "closed",
    "retry",
    "dead_letter",
    "needs_human",
    "sent",
    "disabled",
    "enabled",
    "verified",
    "unverified",
}
REDACTED = "[redacted]"
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s<>\"']+", re.I)
_RELATIVE_QUERY = re.compile(r"(?<!\w)(/[^\s<>\"'?]*)\?[^\s<>\"']+")
_AUTH_SCHEME = re.compile(r"\b(Bearer|Basic)\s+[^\s,;\"'<>]+", re.I)
_PATH_SECRET = re.compile(r"(/(?:reset|reset-password|password-reset|verify-email|magic-link|invite|invitation)/)[^/?#\s]+", re.I)
# Covers JSON, Python dict repr, URL-style assignments and command/env-style key=value diagnostics.
# Quoted values are matched as a unit so passwords containing spaces/escaped quotes cannot leak a suffix.
_ASSIGNMENT = re.compile(
    r"(?=(?P<prefix>(?<![\w.-])(?P<quote>[\"']?)(?P<key>[\w.%\[\]-]+)(?P=quote)\s*[:=]\s*)"
    r"(?P<value>\[redacted\]|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|[^\s,;\}\]\)]+))",
    re.I,
)
_COOKIE_HEADER = re.compile(r"\b(?:set-cookie|cookie)\s*:\s*(?![\"'])[^\r\n]+", re.I)
_PEM = re.compile(r"-----BEGIN (?:[A-Z ]*PRIVATE KEY|OPENSSH PRIVATE KEY)-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S)
_http_lock = threading.Lock()
_http = {"requests": 0, "errors": 0, "duration_ms_total": 0.0, "duration_ms_max": 0.0}


def observe_http(status: int, duration_ms: float):
    with _http_lock:
        _http["requests"] += 1
        _http["errors"] += int(status >= 500)
        _http["duration_ms_total"] += duration_ms
        _http["duration_ms_max"] = max(_http["duration_ms_max"], duration_ms)


def http_snapshot():
    with _http_lock:
        result = dict(_http)
    result["average_ms"] = round(result["duration_ms_total"] / max(1, result["requests"]), 2)
    result["scope"] = "Current web process since startup; aggregate structured logs for a multi-process deployment"
    return result


def _key_name(key):
    key = str(key)
    for _ in range(2):
        key = unquote(key)
    key = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key).lower().replace("-", "_")
    return key.strip("[]")


def sensitive_key(key, value=None):
    """Keep workflow state/status diagnostics; hide OAuth state and credential-bearing keys."""
    normalized = _key_name(key)
    if normalized == "state" and isinstance(value, str) and value.casefold() in _SAFE_STATES:
        return False
    if normalized == "code" and isinstance(value, (int, float)) and not isinstance(value, bool) and 100 <= value <= 599:
        return False
    return normalized in _SECRET_EXACT or normalized.endswith("_enc") or any(part in normalized for part in _SECRET_KEYS)


def _safe_url(match):
    raw = match.group(0)
    try:
        parsed = urlsplit(raw)
        # Preserve the remote host and route, never userinfo, query values or fragments.
        host = parsed.netloc.rsplit("@", 1)[-1]
        if "@" in parsed.netloc:
            host = REDACTED + "@" + host
        path = _PATH_SECRET.sub(lambda m: m[1] + REDACTED, parsed.path)
        return urlunsplit((parsed.scheme, host, path, REDACTED if parsed.query else "", REDACTED if parsed.fragment else ""))
    except ValueError:
        return "[redacted-url]"


def _value_end(text, start, default_end):
    if text[start] in {"'", '"'}:
        if default_end > start + 1 and text[default_end - 1] == text[start]:
            return default_end
        newline = text.find("\n", start)
        return newline if newline != -1 else len(text)
    if text[start] not in "{[(":
        return default_end
    nesting, quote, escaped = [], None, False
    pairs = {"}": "{", "]": "[", ")": "("}
    for i in range(start, len(text)):
        char = text[i]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
        elif char in {"'", '"'}:
            quote = char
        elif char in "{[(":
            nesting.append(char)
        elif char in pairs:
            if not nesting or nesting.pop() != pairs[char]:
                return len(text)
            if not nesting:
                return i + 1
    return len(text)


def _redact_assignments(text):
    spans = []
    for match in _ASSIGNMENT.finditer(text):
        raw = match["value"]
        plain = raw[1:-1] if raw[:1] in {"'", '"'} and raw[-1:] == raw[:1] else raw
        value = int(plain) if raw.isdigit() and len(raw) <= 3 else plain
        if sensitive_key(match["key"], value):
            start, end = match.span("value")
            spans.append((start, _value_end(text, start, end)))
    # Overlapping lookaheads find credentials even after labels such as "error: token=...".
    # Merge containing spans so a credential container is replaced as a whole.
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    for start, end in reversed(merged):
        text = text[:start] + REDACTED + text[end:]
    return text


def redact_text(value):
    """Redact free-form log/exception text without needing the live secret values."""
    text = str(value)
    if len(text) > 64000:
        text = text[:64000] + " [truncated]"
    text = _PEM.sub(REDACTED, text)
    text = _URL.sub(_safe_url, text)
    text = _RELATIVE_QUERY.sub(lambda m: m[1] + "?" + REDACTED, text)
    text = _PATH_SECRET.sub(lambda m: m[1] + REDACTED, text)
    text = _AUTH_SCHEME.sub(lambda m: m[1] + " " + REDACTED, text)
    text = _COOKIE_HEADER.sub("Cookie: " + REDACTED, text)
    return _redact_assignments(text)


def redact(value):
    """Recursively scrub credential fields and secrets embedded in strings, without mutating input."""
    if isinstance(value, dict):
        return {str(k): REDACTED if sensitive_key(k, v) else redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, bytes):
        return redact_text(value.decode("utf-8", errors="replace"))
    if isinstance(value, BaseException):
        return {"type": type(value).__name__, "message": redact_text(value)}
    if value is not None and not isinstance(value, (bool, int, float)):
        return redact_text(value)
    return value


class SensitiveLogFilter(logging.Filter):
    """Sanitize before any handler emits, including existing Uvicorn access handlers."""

    def filter(self, record):
        try:
            record.msg = redact_text(record.getMessage())
        except (TypeError, ValueError):
            record.msg = "Log message formatting failed; sensitive arguments omitted"
        record.args = ()
        if hasattr(record, "ctx"):
            record.ctx = redact(record.ctx)
        if record.exc_info:
            record.exc_text = redact_text(logging.Formatter().formatException(record.exc_info))
        elif record.exc_text:
            record.exc_text = redact_text(record.exc_text)
        if record.stack_info:
            record.stack_info = redact_text(record.stack_info)
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact_text(record.getMessage()),
            "request_id": redact_text(request_id.get()),
        }
        out.update(redact(getattr(record, "ctx", {})))
        if record.exc_info:
            out["exc"] = redact_text(self.formatException(record.exc_info))
            out["exception_type"] = record.exc_info[0].__name__
        elif record.exc_text:
            out["exc"] = redact_text(record.exc_text)
        if record.stack_info:
            out["stack"] = redact_text(record.stack_info)
        return json.dumps(out, default=str)


def configure(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(SensitiveLogFilter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # Uvicorn can keep non-propagating handlers installed by its own logging config.
    # Its access formatter inspects the original URL-bearing args; use our safe formatter instead.
    for name in ("httpx", "httpcore", "uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, SensitiveLogFilter) for f in logger.filters):
            logger.addFilter(SensitiveLogFilter())
        for existing in logger.handlers:
            existing.addFilter(SensitiveLogFilter())
            if name == "uvicorn.access":
                existing.setFormatter(JsonFormatter())
