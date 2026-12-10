"""Measured local fixture workload, not a production capacity or SLO certification."""

from __future__ import annotations

import json
import math
import os
import platform
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import func, select

from sve import jobs, tenancy
from sve.auth import utcnow
from sve.db import SessionLocal, bind_tenant
from sve.models import CrawlRun, Finding, Job, Page


def _distribution(values):
    ordered = sorted(values)
    assert ordered

    def percentile(fraction):
        return round(ordered[max(0, math.ceil(len(ordered) * fraction) - 1)], 3)

    return {"samples": len(ordered), "min": round(ordered[0], 3), "p50": percentile(0.5),
            "p95": percentile(0.95), "max": round(ordered[-1], 3),
            "method": "nearest-rank percentile; no extrapolation"}


def _peak_overlap(intervals):
    events = sorted([(start, 1) for start, _ in intervals] + [(end, -1) for _, end in intervals])
    current = peak = 0
    for _, delta in events:
        current += delta
        peak = max(peak, current)
    return peak


def test_four_tenant_crawl_workload_and_dashboard_timings(db, make_user, fixture_web, client, login):
    from dataclasses import replace

    from fixtures.sites import FixtureWeb

    # Four tenants on four independent hosts can run in parallel. Same-host overlap
    # is explicitly prohibited and covered separately by test_politeness.py.
    hosts = [f"workload-{i}.test" for i in range(4)]
    distinct_sites = {}
    for host in hosts:
        routes = {}
        for path, response in fixture_web.sites["clean.test"].items():
            body = response.body.replace("clean.test", host) if isinstance(response.body, str) else response.body.replace(b"clean.test", host.encode())
            routes[path] = replace(response, body=body,
                                   headers={key: value.replace("clean.test", host) for key, value in response.headers.items()})
        distinct_sites[host] = routes
    workload_web = FixtureWeb(distinct_sites, http_redirect=set(hosts))
    tenants, run_ids = [], []
    for i in range(4):
        email = f"load-fixture-{i}@example.com"
        user, tenant = make_user(email, org=f"Synthetic workload tenant {i + 1}")
        tenant.plan = "pro"
        ctx = tenancy.context_for(db, user, tenant.id)
        site = tenancy.create_site(db, ctx, url=f"https://{hosts[i]}", name=f"Fixture website {i + 1}", authorized=True)
        site.verified_at = utcnow()
        db.commit()
        run = tenancy.start_crawl(db, ctx, site)
        tenants.append({"id": tenant.id, "site_id": site.id, "email": email})
        run_ids.append(run.id)
    barrier = threading.Barrier(4)

    def run_worker(index):
        fetcher = workload_web.fetcher()
        try:
            barrier.wait(timeout=30)
            started = time.perf_counter()
            worked = jobs.run_one(f"fixture-load-worker-{index}", fetcher=fetcher)
            return {"worked": worked, "seconds": time.perf_counter() - started}
        finally:
            fetcher.close()

    began = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as workers:
        futures = [workers.submit(run_worker, index) for index in range(4)]
        worker_results = [future.result(timeout=90) for future in futures]
    wall_seconds = time.perf_counter() - began
    assert all(r["worked"] for r in worker_results)
    observed, intervals, queue_lags, page_total, finding_total = [], [], [], 0, 0
    with SessionLocal() as reader:
        for tenant, run_id in zip(tenants, run_ids, strict=True):
            bind_tenant(reader, tenant["id"])
            run = reader.get(CrawlRun, run_id)
            assert run.state == "completed", (run.state, run.error)
            assert run.started_at is not None and run.finished_at is not None
            intervals.append((run.started_at, run.finished_at))
            page_count = reader.scalar(select(func.count()).select_from(Page).where(Page.run_id == run_id))
            finding_count = reader.scalar(select(func.count()).select_from(Finding).where(Finding.tenant_id == tenant["id"]))
            job = reader.scalar(select(Job).where(Job.kind == "crawl", Job.payload["run_id"].astext == str(run_id)))
            assert job.state == "succeeded" and job.attempts == 1
            assert page_count > 0
            lag_ms = max(0, (job.locked_at - job.created_at).total_seconds() * 1000)
            queue_lags.append(lag_ms)
            page_total += page_count
            finding_total += finding_count
            observed.append({"tenant": tenant["email"].split("@")[0], "pages": page_count, "findings": finding_count,
                "job_attempts": job.attempts, "state": run.state,
                "crawl_seconds": round((run.finished_at - run.started_at).total_seconds(), 3), "queue_lag_ms": round(lag_ms, 3)})
    peak = _peak_overlap(intervals)
    assert peak >= 2, "The four-worker fixture did not observe overlapping tenant crawl execution"

    timings = {"portfolio": [], "studio": [], "measurements": [], "delivery": []}
    response_errors = []
    for tenant in tenants:
        login(tenant["email"])
        paths = {"portfolio": f"/t/{tenant['id']}",
                 "studio": f"/t/{tenant['id']}/studio?site_id={tenant['site_id']}",
                 "measurements": f"/t/{tenant['id']}/measurements?site_id={tenant['site_id']}",
                 "delivery": f"/t/{tenant['id']}/workflows"}
        for name, path in paths.items():
            assert client.get(path).status_code == 200  # one unmeasured warm-up per tenant and page
            for _ in range(5):
                started = time.perf_counter()
                response = client.get(path)
                timings[name].append((time.perf_counter() - started) * 1000)
                if response.status_code != 200:
                    response_errors.append({"page": name, "status": response.status_code})
    assert response_errors == []
    all_timings = [value for row in timings.values() for value in row]
    report = {
        "observed_at": utcnow().isoformat(), "environment": {"os": platform.platform(), "python": platform.python_version(),
            "logical_cpus": os.cpu_count(), "database": "isolated migrated PostgreSQL; non-superuser role with RLS",
            "transport": "httpx.MockTransport crawl sources and FastAPI TestClient; no live websites"},
        "workload": {"tenants": 4, "hosts": 4, "workers": 4, "sites_per_tenant": 1, "fixture": "tests/fixtures/sites.py:clean_site (distinct host copies)",
            "configured_crawl_delay_seconds": 0, "page_records": page_total, "findings": finding_total,
            "dashboard_requests": len(all_timings), "dashboard_warmups": 16,
            "dashboard_pattern": "sequential after crawl completion; five samples per page per tenant"},
        "crawl": {"wall_seconds": round(wall_seconds, 3), "observed_peak_active_tenants": peak,
            "pages_per_second": round(page_total / wall_seconds, 3), "jobs_succeeded": 4, "jobs_failed": 0,
            "worker_duration_seconds": _distribution([r["seconds"] for r in worker_results]),
            "queue_lag_ms": _distribution(queue_lags), "tenants": observed},
        "dashboard_latency_ms": {"all": _distribution(all_timings), **{name: _distribution(v) for name, v in timings.items()}},
        "response_errors": response_errors,
        "model_budget": {"state": "not_exercised_in_this_workload", "reference":
            "tests/test_intelligence.py:test_model_reservation_fallback_usage_and_budget", "provider_calls": 0},
        "limitations": ["Small synthetic fixture, one local machine, warm application, no real network latency or provider quotas.",
            "Queue lag includes fixture enqueue time before all four workers start.",
            "Dashboard timings cover ASGI request/database/template work; they exclude browser paint and production network.",
            "These observations establish a reproducible local baseline, not a production SLO, sustained-load limit or autoscaling capacity."],
    }
    destination = Path(__file__).resolve().parents[1] / "output" / "performance.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
