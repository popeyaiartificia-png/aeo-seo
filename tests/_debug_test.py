from conftest import crawl_site
from sqlalchemy import select

from sve.models import Job


def test_dbg(db, make_user, fixture_web):
    _, tenant = make_user()
    site, run = crawl_site(db, tenant, "clean.test", fixture_web.fetcher())
    for j in db.scalars(select(Job)):
        print("JOB", j.kind, j.state, j.attempts, j.last_error)
        print(j.history)
