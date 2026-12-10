"""Cross-worker host admission and per-request crawl spacing.

The PostgreSQL session lock uses a dedicated connection because crawl transactions
commit after every page. A session lock must never return to the pool still held.
This coordinates workers sharing the same database, not unrelated deployments.
"""

from __future__ import annotations

import hashlib
import math
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

from sqlalchemy import text

from .db import get_engine
from .net import Fetcher, Response


class HostBusy(Exception):
    def __init__(self, host, retry_after=15):
        self.host, self.retry_after = host, retry_after
        super().__init__(f"Another crawl holds the host budget for {host}")


def canonical_host(host):
    """The crawler's permitted apex/www pair shares one budget across tenant boundaries."""
    return host.rstrip(".").lower().removeprefix("www.").encode("idna").decode("ascii")


def host_lock_key(host):
    digest = hashlib.sha256(("sve:crawl-host:" + canonical_host(host)).encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


@contextmanager
def host_lock(host, *, connection_factory=None, retry_after=15):
    """Try once; contention is a queue deferral, never a sleeping worker or failed attempt."""
    host = canonical_host(host)
    key = host_lock_key(host)
    connection = (connection_factory or get_engine().connect)()
    acquired, safe_to_pool, body_failed = False, False, False
    try:
        connection = connection.execution_options(isolation_level="AUTOCOMMIT")
        acquired = bool(connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": key}))
        if not acquired:
            safe_to_pool = True
            raise HostBusy(host, retry_after)
        yield
    except BaseException:
        body_failed = True
        raise
    finally:
        release_error = None
        if acquired:
            try:
                # Reset SQLAlchemy's transaction marker before the independent unlock.
                connection.rollback()
                if not connection.scalar(text("SELECT pg_advisory_unlock(:key)"), {"key": key}):
                    raise RuntimeError("Crawl host lock was unexpectedly absent")
                safe_to_pool = True
            except BaseException as exc:
                release_error = exc
        try:
            if not safe_to_pool:
                # Acquisition/unlock may have reached PostgreSQL even if its reply was lost.
                # Discard the physical connection instead of leaking a session lock into the pool.
                connection.invalidate()
        finally:
            connection.close()
        if release_error is not None and not body_failed:
            raise RuntimeError("Crawl host lock could not be released cleanly; connection discarded") from release_error


class PoliteFetcher:
    """Wrap every GET and redirect hop, including robots, sitemaps and render/image assets."""

    def __init__(self, fetcher, *, allowed, delay=0, sleep=time.sleep, clock=time.monotonic, heartbeat=lambda: None):
        self.fetcher, self.allowed, self.sleep, self.clock, self.heartbeat = fetcher, allowed, sleep, clock, heartbeat
        self.last_completed = None
        self.set_delay(delay)

    def __getattr__(self, name):
        return getattr(self.fetcher, name)

    def set_delay(self, delay):
        delay = float(delay)
        if not math.isfinite(delay) or delay < 0:
            raise ValueError("Crawl delay must be finite and nonnegative")
        self.delay = delay

    def wait(self):
        if self.last_completed is not None:
            remaining = self.delay - (self.clock() - self.last_completed)
            if remaining > 0:
                self.heartbeat()
                self.sleep(remaining)

    def get(self, url, **kwargs):
        if not self.allowed(url):
            return Response(url=url, blocked=True, error="URL is outside the authorized crawl host/path policy")
        self.heartbeat()
        self.wait()
        try:
            return self.fetcher.get(url, **kwargs)
        finally:
            self.last_completed = self.clock()

    def follow(self, url, *, max_hops=5, max_bytes=None):
        # Calling the shared follow implementation with this wrapper mediates every hop.
        return Fetcher.follow(self, url, max_hops=max_hops, max_bytes=max_bytes)

    def finish(self):
        # Keep the host lease through the last quiet period so the next tenant's
        # robots request cannot immediately follow this crawl's final fetch.
        self.wait()


def host_allowed(url, hosts):
    try:
        return urlsplit(url).hostname in hosts
    except ValueError:
        return False
