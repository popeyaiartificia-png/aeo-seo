"""Bounded ASGI request admission for one application process.

This is not a distributed quota or authentication system. Limits use only the ASGI
peer address; untrusted forwarded headers and tenant IDs never create new budgets.
Deployments must configure trusted proxy handling and enforce shared limits/connection
caps at their edge when multiple workers or replicas accept traffic.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import math
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import parse_qs

from starlette.types import ASGIApp, Receive, Scope, Send

DEFAULT_BUCKET_LIMITS = {"login": 10, "public": 30, "report": 20, "model": 10, "webhook": 120}
_WRITES = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass
class _Window:
    expires_at: float
    requests: int = 0
    buckets: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Admission:
    allowed: bool
    retry_after: int = 0
    bucket: str = ""


class IPWindowLimiter:
    """Thread-safe fixed windows, constant state per IP, and a hard bound on IP count.

    Active clients are never evicted to make room: an attacker cannot reset a depleted
    budget by filling the cache with different addresses. New addresses wait until an
    existing window expires. Rejected sensitive requests still consume the global budget.
    """

    def __init__(self, *, global_limit=600, bucket_limits=None, window_seconds=60, max_clients=4096, clock=time.monotonic):
        self.bucket_limits = {**DEFAULT_BUCKET_LIMITS, **(bucket_limits or {})}
        if set(self.bucket_limits) != set(DEFAULT_BUCKET_LIMITS):
            raise ValueError("Unknown request bucket")
        for value in (global_limit, max_clients, *self.bucket_limits.values()):
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError("Request limits and client capacity must be positive integers")
        if not isinstance(window_seconds, (int, float)) or not math.isfinite(window_seconds) or window_seconds <= 0:
            raise ValueError("Request window must be positive and finite")
        self.global_limit, self.window_seconds, self.max_clients = global_limit, window_seconds, max_clients
        self.clock: Callable[[], float] = clock
        self._clients: OrderedDict[str, _Window] = OrderedDict()
        self._lock = threading.Lock()

    def admit(self, peer: str, buckets=()) -> Admission:
        if set(buckets) - self.bucket_limits.keys():
            raise ValueError("Unknown request bucket")
        with self._lock:
            now = self.clock()
            while self._clients and next(iter(self._clients.values())).expires_at <= now:
                self._clients.popitem(last=False)
            window = self._clients.get(peer)
            if window is None:
                if len(self._clients) >= self.max_clients:
                    retry = max(1, math.ceil(next(iter(self._clients.values())).expires_at - now))
                    return Admission(False, retry, "capacity")
                window = _Window(now + self.window_seconds)
                self._clients[peer] = window
            retry = max(1, math.ceil(window.expires_at - now))
            if window.requests >= self.global_limit:
                return Admission(False, retry, "global")
            window.requests += 1
            blocked = next((b for b in buckets if window.buckets.get(b, 0) >= self.bucket_limits[b]), None)
            if blocked:
                return Admission(False, retry, blocked)
            for bucket in set(buckets):
                window.buckets[bucket] = window.buckets.get(bucket, 0) + 1
            return Admission(True)


def peer_address(scope: Scope) -> str:
    """Do not inspect X-Forwarded-For, X-Real-IP, Forwarded, credentials, or tenant paths."""
    client = scope.get("client")
    if not client or not isinstance(client[0], str):
        return "unknown"
    host = client[0]
    try:
        address = ipaddress.ip_address(host)
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        return str(address)
    except ValueError:
        # TestClient and Unix-domain transports can supply non-IP local peers.
        return "local:" + host[:64]


def route_buckets(scope: Scope) -> tuple[str, ...]:
    """Classify expensive surfaces without treating an untrusted URL as authorization."""
    path, method = scope.get("path", ""), scope.get("method", "GET").upper()
    path = path.rstrip("/") or "/"
    buckets = []
    if path in {"/login", "/mfa", "/signup", "/reset"} or path.startswith(("/reset/", "/account/mfa/", "/api/v1/auth/", "/oauth/")):
        buckets.append("login")
    if path.startswith("/api/v1/public/") or (path.startswith("/tools/") and method in _WRITES):
        buckets.append("public")
    if path.endswith("/webhook"):
        buckets.append("webhook")
    if method in _WRITES and ("/models/" in path or path.endswith("/studio/action")):
        # The studio has one named-form dispatcher. All writes use the model budget
        # rather than trusting a body parameter before authentication or body validation.
        buckets.append("model")
    segments = path.split("/")
    report = any(s in {"report", "reports", "report-schedules", "export", "export.json", "findings.csv"} for s in segments)
    if path.endswith(("/measurements", "/workflows")):
        raw = scope.get("query_string", b"")
        if len(raw) > 8192:
            report = True
        else:
            try:
                query = parse_qs(raw.decode("ascii", errors="replace"), max_num_fields=100)
                report = report or "reports" in query.get("area", []) or bool(query.get("report_id"))
            except ValueError:
                report = True
    if report:
        buckets.append("report")
    return tuple(buckets)


class RequestGuardMiddleware:
    """Reject oversized/rate-limited requests before dispatching to route parsers.

    Body bytes are counted before extending a single bounded bytearray. No unbounded
    list of chunks is retained. The replay body is at most max_body_bytes; the ASGI
    server/edge remains responsible for transport/header/connection limits. A total
    body-read deadline also bounds slow or endless empty-chunk requests.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_body_bytes=1_048_576,
        window_seconds=60,
        global_limit=600,
        bucket_limits=None,
        max_clients=4096,
        body_timeout_seconds=30,
        clock=time.monotonic,
    ):
        if not isinstance(max_body_bytes, int) or isinstance(max_body_bytes, bool) or max_body_bytes < 1:
            raise ValueError("Body limit must be a positive integer")
        if not isinstance(body_timeout_seconds, (int, float)) or not math.isfinite(body_timeout_seconds) or body_timeout_seconds <= 0:
            raise ValueError("Body deadline must be positive and finite")
        self.app, self.max_body_bytes, self.body_timeout_seconds = app, max_body_bytes, body_timeout_seconds
        self.limiter = IPWindowLimiter(
            global_limit=global_limit, bucket_limits=bucket_limits, window_seconds=window_seconds, max_clients=max_clients, clock=clock
        )

    async def _reject(self, scope: Scope, send: Send, status: int, message: str, retry_after: int = 0):
        api = scope.get("path", "").startswith("/api/")
        body = json.dumps({"detail": message}).encode() if api else (message + "\n").encode()
        headers = [
            (b"content-type", b"application/json" if api else b"text/plain; charset=utf-8"),
            (b"content-length", str(len(body)).encode()),
            (b"cache-control", b"no-store"),
            (b"x-content-type-options", b"nosniff"),
        ]
        if retry_after:
            headers.append((b"retry-after", str(retry_after).encode()))
        if scope.get("http_version", "1.1").startswith("1."):
            # Rejected requests can still have unread bytes; do not reuse that HTTP/1 connection.
            headers.append((b"connection", b"close"))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": b"" if scope.get("method") == "HEAD" else body})

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        admission = self.limiter.admit(peer_address(scope), route_buckets(scope))
        if not admission.allowed:
            await self._reject(scope, send, 429, "Too many requests. Try again later.", admission.retry_after)
            return
        lengths = [value for key, value in scope.get("headers", []) if key.lower() == b"content-length"]
        transfers = [value for key, value in scope.get("headers", []) if key.lower() == b"transfer-encoding"]
        if len(lengths) > 1 or (lengths and transfers):
            await self._reject(scope, send, 400, "Ambiguous request body length.")
            return
        declared = None
        if lengths:
            value = lengths[0].strip(b" \t")
            if len(value) > 20 or not re.fullmatch(rb"[0-9]+", value):
                await self._reject(scope, send, 400, "Invalid Content-Length.")
                return
            declared = int(value)
            if declared > self.max_body_bytes:
                await self._reject(scope, send, 413, "Request body is too large.")
                return
        body = bytearray()
        try:
            async with asyncio.timeout(self.body_timeout_seconds):
                messages = 0
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    if message["type"] != "http.request":
                        await self._reject(scope, send, 400, "Invalid request body stream.")
                        return
                    chunk = message.get("body", b"")
                    if len(body) + len(chunk) > self.max_body_bytes:
                        await self._reject(scope, send, 413, "Request body is too large.")
                        return
                    if declared is not None and len(body) + len(chunk) > declared:
                        await self._reject(scope, send, 400, "Content-Length does not match request body.")
                        return
                    body.extend(chunk)
                    if not message.get("more_body", False):
                        break
                    messages += 1
                    if messages % 32 == 0:
                        await asyncio.sleep(0)  # Ensure the deadline runs even if a transport emits empty messages immediately.
        except TimeoutError:
            await self._reject(scope, send, 408, "Request body timed out.")
            return
        if declared is not None and len(body) != declared:
            await self._reject(scope, send, 400, "Content-Length does not match request body.")
            return
        payload = bytes(body)
        del body
        replayed = False

        async def bounded_receive():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": payload, "more_body": False}
            return await receive()

        await self.app(scope, bounded_receive, send)
