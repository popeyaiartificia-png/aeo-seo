"""Deterministic politeness and shared-database host admission; no production-load claim."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from sve import crawler, jobs, tenancy
from sve.auth import utcnow
from sve.models import CrawlRun, Job
from sve.net import Response
from sve.politeness import HostBusy, PoliteFetcher, canonical_host, host_allowed, host_lock, host_lock_key


class Clock:
    def __init__(self):
        self.value, self.waits = 0.0, []

    def __call__(self):
        return self.value

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.value += seconds


class StubFetcher:
    def __init__(self, clock, routes=None):
        self.clock, self.routes, self.requests = clock, routes or {}, []

    def get(self, url, **kwargs):
        self.requests.append((url, self.clock()))
        self.clock.value += 0.25
        return self.routes.get(url, Response(url=url, status=200, headers={"content-type": "text/html"}, body=b"ok"))


def test_host_key_is_stable_across_www_case_and_tenant_boundaries():
    assert canonical_host("WWW.Example.COM.") == "example.com"
    assert host_lock_key("example.com") == host_lock_key("www.example.com")
    assert host_lock_key("other.example") != host_lock_key("example.com")


def test_every_request_and_redirect_hop_obeys_delay_after_previous_completion():
    clock = Clock()
    source = StubFetcher(
        clock,
        {"https://example.com/robots.txt": Response(url="https://example.com/robots.txt", status=302, headers={"location": "/rules.txt"})},
    )
    polite = PoliteFetcher(source, allowed=lambda u: host_allowed(u, {"example.com"}), delay=2, sleep=clock.sleep, clock=clock)
    polite.follow("https://example.com/robots.txt")
    polite.set_delay(4)
    polite.get("https://example.com/sitemap.xml")
    polite.get("https://example.com/")
    polite.get("https://example.com/image.jpg")
    polite.get("https://example.com/script.js")
    polite.finish()
    assert [at for _, at in source.requests] == [0, 2.25, 6.5, 10.75, 15, 19.25]
    assert clock.waits == [2, 4, 4, 4, 4, 4]
    assert clock() == 23.5  # Last quiet period is held before the next crawl may acquire the host.


def test_off_host_initial_requests_and_redirects_never_touch_transport():
    clock = Clock()
    source = StubFetcher(
        clock,
        {
            "https://example.com/sitemap.xml": Response(
                url="https://example.com/sitemap.xml", status=302, headers={"location": "https://outside.example/map.xml"}
            )
        },
    )
    polite = PoliteFetcher(source, allowed=lambda u: host_allowed(u, {"example.com"}), delay=2, sleep=clock.sleep, clock=clock)
    assert polite.get("https://outside.example/robots.txt").blocked
    result = polite.follow("https://example.com/sitemap.xml")
    assert result.blocked and "authorized" in result.error
    assert [url for url, _ in source.requests] == ["https://example.com/sitemap.xml"]
    assert clock.waits == []


def test_retry_backoff_does_not_skip_remaining_politeness_interval():
    clock = Clock()
    source = StubFetcher(clock)
    count = [0]
    original = source.get

    def get(url, **kwargs):
        response = original(url, **kwargs)
        count[0] += 1
        response.status = 503 if count[0] < 3 else 200
        return response

    source.get = get
    polite = PoliteFetcher(source, allowed=lambda _: True, delay=5, sleep=clock.sleep, clock=clock)
    assert crawler.fetch_with_retry(polite, "https://example.com/", clock.sleep).status == 200
    assert [at for _, at in source.requests] == [0, 5.25, 10.5]
    assert clock.waits == [1, 4, 2, 3]


class ConnectionDouble:
    def __init__(self, *, acquire=True, acquire_error=False, unlock_error=False):
        self.acquire, self.acquire_error, self.unlock_error = acquire, acquire_error, unlock_error
        self.invalidated, self.closed, self.queries = False, False, []

    def execution_options(self, **kwargs):
        assert kwargs == {"isolation_level": "AUTOCOMMIT"}
        return self

    def scalar(self, statement, parameters):
        self.queries.append(str(statement))
        if "pg_try_advisory_lock" in str(statement):
            if self.acquire_error:
                raise OSError("Acquisition reply lost")
            return self.acquire
        if self.unlock_error:
            raise OSError("Unlock reply lost")
        return True

    def rollback(self):
        pass

    def invalidate(self):
        self.invalidated = True

    def close(self):
        self.closed = True


def test_normal_and_exceptional_body_exit_unlock_before_returning_connection_to_pool():
    for fail in (False, True):
        connection = ConnectionDouble()
        try:
            with host_lock("example.com", connection_factory=lambda connection=connection: connection):
                if fail:
                    raise ValueError("crawl body failed")
        except ValueError as error:
            assert str(error) == "crawl body failed"
        assert connection.closed and not connection.invalidated
        assert "pg_advisory_unlock" in connection.queries[-1]


@pytest.mark.parametrize("options", [{"acquire_error": True}, {"unlock_error": True}])
def test_uncertain_lock_state_discards_physical_connection_instead_of_pooling(options):
    connection = ConnectionDouble(**options)
    with pytest.raises((OSError, RuntimeError)):
        with host_lock("example.com", connection_factory=lambda: connection):
            pass
    assert connection.closed and connection.invalidated


def test_contention_is_nonblocking_and_closes_the_unused_connection():
    connection = ConnectionDouble(acquire=False)
    with pytest.raises(HostBusy) as error:
        with host_lock("example.com", connection_factory=lambda: connection):
            pytest.fail("Contending worker entered the crawl")
    assert error.value.retry_after == 15 and connection.closed and not connection.invalidated
    assert len(connection.queries) == 1


def test_db_same_host_is_serialized_and_exception_releases_advisory_lock(db):
    with host_lock("shared.test"):
        with pytest.raises(HostBusy):
            with host_lock("www.shared.test"):
                pytest.fail("Same-host crawl overlapped")
    with pytest.raises(ValueError):
        with host_lock("shared.test"):
            raise ValueError("failed crawl")
    with host_lock("shared.test"):
        pass


def test_db_different_hosts_can_hold_locks_concurrently(db):
    barrier = threading.Barrier(2)

    def hold(host):
        with host_lock(host):
            barrier.wait(timeout=10)
            return host

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert set(pool.map(hold, ["one.test", "two.test"])) == {"one.test", "two.test"}


def test_db_busy_host_requeues_without_attempt_or_network_and_runs_after_release(db, make_user, fixture_web):
    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://clean.test", authorized=True)
    run = tenancy.start_crawl(db, ctx, site)
    fetcher = fixture_web.fetcher()
    try:
        with host_lock("www.clean.test"):
            assert jobs.run_one("blocked-worker", fetcher=fetcher)
            assert not fixture_web.requests
            db.expire_all()
            job = db.scalar(select(Job).where(Job.payload["run_id"].astext == str(run.id)))
            assert job.state == "queued" and job.attempts == 0 and job.locked_by is None and job.locked_at is None
            assert job.run_after > utcnow() and job.history[-1]["event"] == "deferred_host_busy"
            assert db.get(CrawlRun, run.id).state == "queued"
        job.run_after = utcnow()
        db.commit()
        assert jobs.run_one("unblocked-worker", fetcher=fetcher)
        db.expire_all()
        assert db.get(Job, job.id).state == "succeeded" and db.get(Job, job.id).attempts == 1
    finally:
        fetcher.close()


def test_db_robots_sitemap_probe_page_and_assets_share_one_delay_with_fake_clock(db, make_user):
    from fixtures.sites import FixtureWeb, R, html

    clock = Clock()
    request_times = []

    class TimedWeb(FixtureWeb):
        def handler(self, request):
            request_times.append((request.headers["host"], request.url.path, clock()))
            return super().handler(request)

    web = TimedWeb(
        {
            "polite.test": {
                "/robots.txt": R(
                    body="User-agent: *\nAllow: /\nCrawl-delay: 3\nSitemap: https://outside.test/no.xml\nSitemap: https://polite.test/index.xml",
                    ctype="text/plain",
                ),
                "/index.xml": R(
                    body="<sitemapindex><sitemap><loc>https://polite.test/sitemap.xml</loc></sitemap><sitemap><loc>https://outside.test/map.xml</loc></sitemap></sitemapindex>",
                    ctype="application/xml",
                ),
                "/sitemap.xml": R(body="<urlset><url><loc>https://polite.test/hidden</loc></url></urlset>", ctype="application/xml"),
                "/": html("Home", '<h1>Home</h1><img src="/photo.jpg" alt="Photo">'),
                "/photo.jpg": R(body=b"image", ctype="image/jpeg"),
                "/hidden": html("Hidden", "<h1>Hidden</h1>"),
            }
        },
        http_redirect={"polite.test"},
    )
    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://polite.test/", authorized=True, profile={"audit_images": True})
    run = tenancy.start_crawl(db, ctx, site)
    run.config = {**run.config, "delay": 1}
    db.commit()
    fetcher = web.fetcher()
    try:
        assert crawler.crawl(db, run, site, fetcher, sleep=clock.sleep, clock=clock) == "completed"
    finally:
        fetcher.close()
    paths = [path for _, path, _ in request_times]
    assert paths[:5] == ["/robots.txt", "/index.xml", "/sitemap.xml", "/", "/llms.txt"]
    assert paths[5].startswith(f"/{crawler.NOT_FOUND_PROBE_PATH}")
    assert paths[6:] == ["/", "/photo.jpg", "/hidden"]
    assert [at for _, _, at in request_times] == list(range(0, 27, 3))
    assert clock() == 27 and [wait for wait in clock.waits if wait > 0] == [3] * 9
    assert run.stats["effective_delay_s"] == 3 and run.stats["image_assets_sampled"] == 1
    assert sum(item.get("state") == "blocked_policy" for item in run.sitemaps["sitemaps"]) == 2
