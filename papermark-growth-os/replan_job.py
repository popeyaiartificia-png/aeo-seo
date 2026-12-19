"""Morning replan of every 90-Day Plan, so plans move even on days nobody opens the app.

The replan rules live in index.html (apSync). This runs that same code in headless Chromium against the saved workspace,
rather than keeping a second copy of the rules in Python, and saves through server._state_write like any browser tab:
a project someone saved while the job ran is left alone (their browser replans it on its own when they open the plan).
Run once by hand:  python replan_job.py
"""
from __future__ import annotations

import logging
import os
import pathlib
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

log = logging.getLogger("papermark.replan")
INDEX = pathlib.Path(__file__).with_name("index.html")
AT = os.environ.get("PAPERMARK_REPLAN_AT", "07:00")  # local time in PAPERMARK_TZ
TZ = os.environ.get("PAPERMARK_TZ", "Asia/Kolkata")
SYSTEM = {"email": "scheduler", "name": "Morning replan", "role": "owner", "projects": []}

# every project with a 90-day plan that hasn't replanned today (apToday: the same day the browser's daily check uses)
_JS = """root => {
  ROOT = root; S = null; const done = [];
  for (const a of ROOT.agencies || []) for (const p of a.projects || []) {
    const A = p.state && p.state.ap90;
    if (!A || p.state.placeholder || A.lastSync === apToday()) continue;
    openProject(a.id, p.id);
    const changes = apSync('Morning replan');
    curProjectRec().state = S;
    done.push({key: a.id + '::' + p.id, project: p.name, changes});
  }
  return {root: ROOT, done};
}"""


def _launch(pw):
    try:
        return pw.chromium.launch(headless=True)
    except Exception:  # Windows dev machines without `playwright install chromium`: the installed Edge
        return pw.chromium.launch(headless=True, channel="msedge")


def replan(state_get, state_write) -> list[dict]:
    """Replan every due project once. Returns [{key, project, changes, saved}]."""
    root = state_get().get("root")
    if not root:
        return []
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = _launch(pw)
        try:
            page = browser.new_page()
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())  # nothing leaves the server
            page.goto(INDEX.as_uri(), wait_until="load")
            out = page.evaluate(_JS, root)
        finally:
            browser.close()
    done = out["done"]
    if not done:
        return []
    posted = {**out["root"], "cur": root.get("cur"), "changes": {"projects": [d["key"] for d in done], "meta": False}}
    conflicts = set(state_write(posted, SYSTEM)["conflicts"])
    for d in done:
        d["saved"] = d["key"] not in conflicts
    return done


def due(now: datetime, last) -> bool:
    hh, mm = map(int, AT.split(":"))
    return now.date() != last and (now.hour, now.minute) >= (hh, mm)


def start(state_get, state_write) -> None:
    """Called by server.py. Checks every minute; a server started after AT catches up at once. PAPERMARK_SCHEDULER=0 disables."""
    if os.environ.get("PAPERMARK_SCHEDULER", os.environ.get("GENRANQ_SCHEDULER", "1")) == "0":
        return
    if os.environ.get("PAPERMARK_REPLAN", "1") == "0":  # Chromium needs >512 MB; the browser's daily check replans instead
        return

    def loop():
        last = None
        while True:
            now = datetime.now(ZoneInfo(TZ))
            if due(now, last):
                last = now.date()
                try:
                    log.info("morning replan: %s", replan(state_get, state_write))
                except Exception:  # Chromium missing or a broken project: the browser's own daily check still runs
                    log.exception("morning replan failed")
            time.sleep(60)

    threading.Thread(target=loop, daemon=True, name="papermark-replan").start()


if __name__ == "__main__":
    import server

    print(replan(server.state_get, server._state_write))
