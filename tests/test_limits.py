"""Exercise the raw ASGI boundary, including cases HTTP clients normalize away."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from sve.limits import DEFAULT_BUCKET_LIMITS, IPWindowLimiter, RequestGuardMiddleware, peer_address, route_buckets


def scope(path="/api/v1/example", *, headers=(), client="203.0.113.1", query=b"", method="POST"):
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "https",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query,
        "headers": list(headers),
        "client": (client, 1234),
        "server": ("test", 443),
    }


class EchoApp:
    def __init__(self):
        self.calls, self.bodies = 0, []

    async def __call__(self, scope, receive, send):
        self.calls += 1
        message = await receive()
        self.bodies.append(message.get("body", b""))
        assert not message.get("more_body", False)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": message.get("body", b"")})


def request(guard, request_scope=None, chunks=(b"",), *, messages=None, forbid_receive=False):
    sent, reads = [], []
    pending = (
        messages
        if messages is not None
        else [{"type": "http.request", "body": part, "more_body": i < len(chunks) - 1} for i, part in enumerate(chunks)]
    )

    async def receive():
        assert not forbid_receive, "Rejected request body must not be read"
        reads.append(1)
        return pending[len(reads) - 1] if len(reads) <= len(pending) else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    asyncio.run(guard(request_scope or scope(), receive, send))
    return sent, len(reads)


def status(messages):
    return messages[0]["status"]


@pytest.mark.parametrize("headers", [[], [(b"transfer-encoding", b"chunked")]])
def test_no_length_and_chunked_body_are_bounded_before_application(headers):
    app = EchoApp()
    guard = RequestGuardMiddleware(app, max_body_bytes=8)
    messages, reads = request(guard, scope(headers=headers), chunks=(b"abc", b"def", b"ghi", b"must-not-read"))
    assert status(messages) == 413 and app.calls == 0 and reads == 3
    assert json.loads(messages[-1]["body"])["detail"] == "Request body is too large."


def test_declared_oversize_is_rejected_without_reading_body():
    app = EchoApp()
    messages, reads = request(RequestGuardMiddleware(app), scope(headers=[(b"content-length", b"1048577")]), forbid_receive=True)
    assert status(messages) == 413 and reads == 0 and app.calls == 0


@pytest.mark.parametrize("values", [[b"-1"], [b"+12"], [b"1.0"], [b"abc"], [b""], [b"1,1"], [b"1\r\n2"], [b"1", b"1"], [b"9" * 100]])
def test_invalid_or_duplicate_content_length_is_rejected(values):
    app = EchoApp()
    messages, reads = request(RequestGuardMiddleware(app), scope(headers=[(b"Content-Length", v) for v in values]), forbid_receive=True)
    assert status(messages) == 400 and app.calls == 0 and reads == 0


def test_ambiguous_transfer_encoding_and_length_is_rejected_without_reading():
    messages, reads = request(
        RequestGuardMiddleware(EchoApp()),
        scope(headers=[(b"content-length", b"1"), (b"transfer-encoding", b"chunked")]),
        forbid_receive=True,
    )
    assert status(messages) == 400 and reads == 0


@pytest.mark.parametrize("declared,chunks,expected_status", [(2, (b"ab", b"c"), 400), (8, (b"ab",), 400), (1, (b"x" * 9,), 413)])
def test_declared_length_cannot_bypass_actual_byte_count(declared, chunks, expected_status):
    app = EchoApp()
    messages, _ = request(
        RequestGuardMiddleware(app, max_body_bytes=8), scope(headers=[(b"content-length", str(declared).encode())]), chunks
    )
    assert status(messages) == expected_status and app.calls == 0


def test_exact_limit_is_replayed_once_in_a_bounded_body():
    app = EchoApp()
    data = b"x" * 1_048_576
    messages, reads = request(RequestGuardMiddleware(app), scope(headers=[(b"content-length", b"1048576")]), (data[:500000], data[500000:]))
    assert status(messages) == 200 and reads == 2 and app.bodies == [data]


def test_ui_errors_are_plain_and_unread_http1_body_closes_connection():
    messages, _ = request(RequestGuardMiddleware(EchoApp()), scope("/login", headers=[(b"content-length", b"-1")]), forbid_receive=True)
    headers = dict(messages[0]["headers"])
    assert status(messages) == 400 and headers[b"content-type"] == b"text/plain; charset=utf-8"
    assert headers[b"connection"] == b"close" and b"Content-Length" in messages[-1]["body"]


def test_disconnect_does_not_dispatch_an_incomplete_body():
    app = EchoApp()
    messages, reads = request(
        RequestGuardMiddleware(app), messages=[{"type": "http.request", "body": b"partial", "more_body": True}, {"type": "http.disconnect"}]
    )
    assert not messages and reads == 2 and app.calls == 0


def test_entire_body_deadline_bounds_empty_chunk_streams():
    app, sent = EchoApp(), []
    guard = RequestGuardMiddleware(app, body_timeout_seconds=0.01)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": True}

    async def send(message):
        sent.append(message)

    asyncio.run(guard(scope(), receive, send))
    assert status(sent) == 408 and app.calls == 0


def test_global_limit_counts_all_routes_and_cannot_be_changed_by_tenant_or_forwarded_headers():
    app = EchoApp()
    guard = RequestGuardMiddleware(app, global_limit=2)
    assert status(request(guard, scope("/api/v1/t/tenant-one/sites"))[0]) == 200
    assert status(request(guard, scope("/api/v1/t/tenant-two/sites", headers=[(b"x-forwarded-for", b"198.51.100.1")]))[0]) == 200
    messages, reads = request(guard, scope("/api/v1/t/tenant-three/sites", headers=[(b"x-real-ip", b"198.51.100.2")]), forbid_receive=True)
    assert status(messages) == 429 and reads == 0 and dict(messages[0]["headers"])[b"retry-after"] == b"60"
    assert status(request(guard, scope(client="203.0.113.2"))[0]) == 200
    assert app.calls == 3


@pytest.mark.parametrize(
    "path,method,query,buckets",
    [
        ("/login", "POST", b"", ("login",)),
        ("/api/v1/auth/token", "POST", b"", ("login",)),
        ("/reset/some-token", "POST", b"", ("login",)),
        ("/api/v1/public/leads/arbitrary-tenant", "POST", b"", ("public",)),
        ("/api/v1/billing/stripe/webhook", "POST", b"", ("webhook",)),
        ("/api/v1/t/arbitrary/connections/id/webhook", "POST", b"", ("webhook",)),
        ("/api/v1/t/arbitrary/models/run", "POST", b"", ("model",)),
        ("/t/arbitrary/studio/action", "POST", b"", ("model",)),
        ("/api/v1/t/arbitrary/sites/id/reports", "GET", b"", ("report",)),
        ("/t/arbitrary/measurements", "GET", b"area=reports", ("report",)),
        ("/t/arbitrary/workflows", "GET", b"report_id=abc", ("report",)),
        ("/api/v1/t/arbitrary/models/policies", "GET", b"", ()),
    ],
)
def test_sensitive_route_buckets(path, method, query, buckets):
    assert route_buckets(scope(path, method=method, query=query)) == buckets


def test_sensitive_buckets_are_independent_but_do_not_bypass_global_limit():
    limiter = IPWindowLimiter(global_limit=4, bucket_limits={name: 1 for name in DEFAULT_BUCKET_LIMITS})
    assert limiter.admit("ip", ("login",)).allowed
    assert limiter.admit("ip", ("login",)).bucket == "login"
    assert limiter.admit("ip", ("report",)).allowed
    assert limiter.admit("ip", ("model",)).allowed
    assert limiter.admit("ip", ("webhook",)).bucket == "global"


def test_rate_window_expires_and_retry_after_decreases():
    clock = [100.0]
    limiter = IPWindowLimiter(global_limit=1, clock=lambda: clock[0])
    assert limiter.admit("ip").allowed
    clock[0] = 130.2
    assert limiter.admit("ip").retry_after == 30
    clock[0] = 160
    assert limiter.admit("ip").allowed


def test_bounded_client_cache_rejects_new_ips_without_evicting_active_limits():
    clock = [0.0]
    limiter = IPWindowLimiter(global_limit=1, max_clients=2, clock=lambda: clock[0])
    assert limiter.admit("first").allowed and limiter.admit("second").allowed
    assert limiter.admit("third").bucket == "capacity"
    assert limiter.admit("first").bucket == "global" and len(limiter._clients) == 2
    clock[0] = 60
    assert limiter.admit("third").allowed and len(limiter._clients) == 1


def test_shared_limiter_is_thread_safe_for_multiple_event_loops():
    limiter = IPWindowLimiter(global_limit=20, clock=lambda: 0)
    with ThreadPoolExecutor(max_workers=16) as executor:
        results = list(executor.map(lambda _: limiter.admit("same-peer").allowed, range(200)))
    assert sum(results) == 20


def test_ipv6_spelling_and_ipv4_mapped_peer_do_not_create_multiple_budgets():
    assert peer_address(scope(client="2001:0db8:0:0:0:0:0:1")) == peer_address(scope(client="2001:db8::1"))
    assert peer_address(scope(client="::ffff:203.0.113.1")) == peer_address(scope(client="203.0.113.1"))


def test_non_http_scopes_pass_through():
    seen = []

    async def app(current, receive, send):
        seen.append(current["type"])

    request(RequestGuardMiddleware(app), {"type": "lifespan"}, forbid_receive=True)
    assert seen == ["lifespan"]


def test_real_fastapi_form_and_json_parsers_work_through_guard_and_http_middleware():
    from fastapi import FastAPI, Form, Request
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.add_middleware(RequestGuardMiddleware, max_body_bytes=64)

    @app.middleware("http")
    async def response_header(request: Request, call_next):
        response = await call_next(request)
        response.headers["x-tested"] = "yes"
        return response

    @app.post("/api/v1/data")
    async def data(body: dict):
        return body

    @app.post("/form")
    async def form(value: str = Form()):
        return {"value": value}

    with TestClient(app) as client:
        response = client.post("/api/v1/data", json={"safe": "value"})
        assert response.status_code == 200 and response.json() == {"safe": "value"} and response.headers["x-tested"] == "yes"
        response = client.post("/form", data={"value": "hello & world"})
        assert response.status_code == 200 and response.json() == {"value": "hello & world"}
        assert client.post("/api/v1/data", content=b"x" * 65).status_code == 413
        assert client.post("/form", content=b"x" * 65).headers["content-type"].startswith("text/plain")
