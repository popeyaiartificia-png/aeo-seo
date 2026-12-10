"""Log output is a separate security boundary from HTTP responses and encrypted storage."""

import io
import json
import logging
import sys

import pytest

from sve import logs


@pytest.mark.parametrize(
    "source,secrets",
    [
        ("GET https://app.example/oauth/google/callback?code=oauth-code&state=oauth-state HTTP/1.1 302", ["oauth-code", "oauth-state"]),
        (
            "GET /oauth/google/callback?%63ode=encoded-code&next=https%3A%2F%2Fexample.com%3Ftoken%3Dnested HTTP/1.1 200",
            ["encoded-code", "nested"],
        ),
        ("GET https://provider.example/report?key=api-value&safe=one#access_token=fragment-token 403", ["api-value", "fragment-token"]),
        ("connect postgresql+psycopg://db-user:db-password@db.example:5432/sve failed", ["db-user", "db-password"]),
        ("Authorization: Bearer bearer-value", ["bearer-value"]),
        ("Authorization: Basic dXNlcjpwYXNzd29yZA==", ["dXNlcjpwYXNzd29yZA=="]),
        ("X-Goog-Api-Key: google-api-value", ["google-api-value"]),
        (
            '{"client_secret": "spaced secret value", "refresh_token": "refresh-value", "status": 403}',
            ["spaced secret value", "refresh-value"],
        ),
        ("{'credentials_enc': 'ciphertext', 'password': 'escaped\\' password tail', 'state': 'queued'}", ["ciphertext", "password tail"]),
        (
            "password=unquoted-secret access_token=another-secret code=oauth-code state=oauth-state",
            ["unquoted-secret", "another-secret", "oauth-code", "oauth-state"],
        ),
        ("Cookie: sve_session=first-cookie; other=second-cookie\nstatus=401", ["first-cookie", "second-cookie"]),
        ("POST /reset/reset-token-value 403", ["reset-token-value"]),
        ("https://app.example/reset/reset-token-value?state=another-value", ["reset-token-value", "another-value"]),
        # Build an invalid PEM marker for redaction testing; no source-file private key is present.
        ("-----BEGIN " + "PRIVATE KEY-----\nprivate material\n-----END PRIVATE KEY-----", ["private material"]),
    ],
)
def test_free_form_secret_redaction(source, secrets):
    result = logs.redact_text(source)
    assert "[redacted" in result
    for secret in secrets:
        assert secret not in result


def test_redaction_preserves_useful_status_and_does_not_modify_nested_input():
    payload = {
        "state": "queued",
        "code": 403,
        "status_code": 401,
        "method": "POST",
        "type": "ProviderFailure",
        "data": [{"accessToken": "nested-token", "X-API-KEY": "nested-key", "detail": "Bearer nested-bearer"}],
        "tuple": ("password=tuple-password",),
        "url": "https://app.example/callback?code=callback-code",
        "error": ValueError("refresh_token=exception-value"),
    }
    result = logs.redact(payload)
    assert result["state"] == "queued" and result["code"] == 403 and result["status_code"] == 401
    assert result["method"] == "POST" and result["type"] == "ProviderFailure"
    assert result["error"]["type"] == "ValueError"
    assert "nested-token" not in json.dumps(result) and "callback-code" not in json.dumps(result)
    assert payload["data"][0]["accessToken"] == "nested-token"
    assert logs.redact({"state": "oauth-state", "code": "oauth-code"}) == {"state": "[redacted]", "code": "[redacted]"}
    assert logs.redact({"code": "123456"}) == {"code": "[redacted]"}
    assert "123456" not in logs.redact_text("Error: code=123456")
    assert "nested-secret" not in logs.redact_text("Error: credentials={'account': {'value': 'nested-secret'}} status=403")
    safe = logs.redact_text("Error: password=hidden https://app.example/reset/another-secret?key=url-secret")
    assert logs.redact_text(safe) == safe


def test_incomplete_or_truncated_secret_values_are_not_partially_logged():
    assert "secret-part" not in logs.redact_text('password="' + "secret-part " * 7000)
    assert "private-material" not in logs.redact_text("-----BEGIN " + "PRIVATE KEY-----\nprivate-material")


def test_json_formatter_redacts_messages_exceptions_context_and_stack():
    try:
        raise ValueError("provider https://u:p@api.example/path?key=exception-key rejected Bearer exception-bearer")
    except ValueError:
        record = logging.LogRecord(
            "sve.test", logging.ERROR, __file__, 1, "request failed: token=%s status=403", ("message-token",), sys.exc_info()
        )
    record.ctx = {"nested": {"secret": "context-secret"}, "url": "https://api.example/?code=context-code", "state": "failed"}
    record.stack_info = "password=stack-password"
    result = json.loads(logs.JsonFormatter().format(record))
    serialized = json.dumps(result)
    for secret in ("exception-key", "exception-bearer", "message-token", "context-secret", "context-code", "stack-password", "u:p@"):
        assert secret not in serialized
    assert result["exception_type"] == "ValueError" and "ValueError" in result["exc"]
    assert "status=403" in result["msg"] and result["state"] == "failed"


def test_filter_protects_plain_handlers_and_exception_cache():
    output = io.StringIO()
    logger = logging.Logger("test-boundary")
    handler = logging.StreamHandler(output)
    handler.addFilter(logs.SensitiveLogFilter())
    logger.addHandler(handler)
    try:
        raise RuntimeError("password=plain-exception-password")
    except RuntimeError:
        logger.exception("GET /callback?state=plain-state&code=plain-code status=500")
    text = output.getvalue()
    assert "RuntimeError" in text and "status=500" in text
    assert "plain-state" not in text and "plain-code" not in text and "plain-exception-password" not in text


def test_configure_sanitizes_existing_uvicorn_access_handler_and_httpx(monkeypatch):
    root = logging.getLogger()
    names = ("httpx", "httpcore", "uvicorn", "uvicorn.error", "uvicorn.access")
    saved = {
        name: (
            list(logging.getLogger(name).handlers),
            list(logging.getLogger(name).filters),
            logging.getLogger(name).level,
            logging.getLogger(name).propagate,
        )
        for name in names
    }
    root_handlers, root_level = list(root.handlers), root.level
    output = io.StringIO()
    access = logging.getLogger("uvicorn.access")
    existing = logging.StreamHandler(output)
    access.handlers, access.propagate = [existing], False
    monkeypatch.setattr(sys, "stderr", output)
    try:
        logs.configure()
        access.info(
            '%s - "%s %s HTTP/%s" %d', "127.0.0.1", "GET", "/oauth/google/callback?code=uvicorn-code&state=uvicorn-state", "1.1", 302
        )
        logging.getLogger("httpx").info('HTTP Request: GET %s "HTTP/1.1 200 OK"', "https://provider.example/?key=httpx-key")
        lines = [json.loads(line) for line in output.getvalue().splitlines()]
        assert len(lines) == 2 and "302" in lines[0]["msg"] and "200 OK" in lines[1]["msg"]
        assert all(secret not in output.getvalue() for secret in ("uvicorn-code", "uvicorn-state", "httpx-key"))
    finally:
        root.handlers, root.level = root_handlers, root_level
        for name, (handlers, filters, level, propagate) in saved.items():
            logger = logging.getLogger(name)
            logger.handlers, logger.filters, logger.level, logger.propagate = handlers, filters, level, propagate
