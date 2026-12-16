"""Morning replan: runs index.html's apSync on the saved workspace and saves through the normal project merge."""
import copy
from datetime import UTC, date, datetime

import pytest

import replan_job
import server


def _demo_root():
    """The demo workspace, its plan last replanned long ago, with a tracked keyword that just dropped 6 places."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        b = replan_job._launch(pw)
        try:
            pg = b.new_page()
            pg.goto(replan_job.INDEX.as_uri())
            return pg.evaluate("""() => { ACT.loadDemo(); ap(); S.ap90.lastSync = '2000-01-01';
              const k = S.keywords[0]; k.hist = [...(k.hist || [k.pos]), k.pos + 6]; k.pos += 6;
              curProjectRec().state = S; return ROOT; }""")
        finally:
            b.close()


def _project(root, key):
    return next(p for a in root["agencies"] for p in a["projects"] if f"{a['id']}::{p['id']}" == key)


@pytest.fixture
def stored(tmp_path, monkeypatch):
    try:
        root = _demo_root()
    except Exception as e:  # no Chromium / Edge on this machine
        pytest.skip(f"no browser: {e}")
    monkeypatch.setattr(server, "STATE_FILE", tmp_path / "workspace_root.json")
    server._state_write(root, replan_job.SYSTEM)
    return root, f"{root['cur']['a']}::{root['cur']['p']}"


def test_replans_saves_and_runs_once_a_day(stored):
    root, key = stored
    done = {d["key"]: d for d in replan_job.replan(server.state_get, server._state_write)}
    assert done[key]["saved"] and done[key]["changes"] >= 1
    after = server.state_get()["root"]
    plan = _project(after, key)["state"]["ap90"]
    assert plan["lastSync"] == datetime.now(UTC).date().isoformat()
    assert plan["log"][0]["why"] == "Morning replan"
    assert after["cur"] == root["cur"]  # the job never changes which project the team last had open
    assert replan_job.replan(server.state_get, server._state_write) == []  # already replanned today


def test_never_overwrites_a_save_made_while_it_ran(stored):
    _, key = stored
    tab = copy.deepcopy(server.state_get()["root"])
    _project(tab, key)["state"]["ap90"]["perDay"] = 5  # someone changes the plan while the job is running

    def racing_write(posted, user):
        server._state_write({**tab, "changes": {"projects": [key], "meta": False}}, user)
        return server._state_write(posted, user)

    done = {d["key"]: d for d in replan_job.replan(server.state_get, racing_write)}
    assert done[key]["saved"] is False
    assert _project(server.state_get()["root"], key)["state"]["ap90"]["perDay"] == 5


def test_due_once_after_the_set_time():
    tz = replan_job.ZoneInfo(replan_job.TZ)
    h, m = map(int, replan_job.AT.split(":"))
    at = datetime(2026, 12, 17, h, m, tzinfo=tz)
    assert replan_job.due(at, None)
    assert not replan_job.due(at.replace(hour=h - 1), None)
    assert not replan_job.due(at, date(2026, 12, 17))
