"""End-to-end: every 90-day-plan field reaches the backend (/api/state) and a fresh browser gets it back from there.
Runs the real server in-process on a temp state file with the database off, so no real workspace or Supabase row is touched.
Run: .venv/Scripts/python check_ap90_backend.py"""
import json, sys, tempfile, threading, time, pathlib
import uvicorn
from playwright.sync_api import sync_playwright
import server, sve_routes

tmp = pathlib.Path(tempfile.mkdtemp())
server.STATE_FILE, server.KEYS_FILE, sve_routes.STATE_FILE = tmp / "root.json", tmp / "keys.json", tmp / "sve.json"
server.db.enabled = lambda: False
server.env_keys = lambda: {}
server.APP_PASSWORD = "t"
PORT = 8799
threading.Thread(target=uvicorn.Server(uvicorn.Config(server.app, port=PORT, log_level="warning")).run, daemon=True).start()
time.sleep(2)
URL, AUTH = f"http://127.0.0.1:{PORT}/", {"username": "owner", "password": "t"}
UI = ["apMonth", "apMode", "apHide", "apLogOpen"]
errs, fails = [], []

def ok(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond: fails.append(what)

with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge", headless=True)
    # --- browser A: change every field through the real UI ---
    a = b.new_context(http_credentials=AUTH, viewport={"width": 1500, "height": 1300}).new_page()
    a.on("pageerror", lambda e: errs.append(str(e)))
    a.goto(URL); a.wait_for_timeout(3000)
    a.evaluate("()=>{ ACT.loadDemo(); S.view='plan90'; render(); save(); }"); a.wait_for_timeout(500)
    start = a.evaluate("()=>apDate(ap(),-5)")
    a.select_option("[data-ch=apPer]", "4")
    a.fill("[data-ch=apStart]", start); a.dispatch_event("[data-ch=apStart]", "change")
    a.click("[data-a=apSave]")
    a.click("[data-a=apSync]")
    a.click(".apx-main .ap-c.today")                                   # open today
    a.check("[data-ch=apTask] >> nth=0")                               # tick a task
    a.click("[data-a=apSend] >> nth=0")                                # one blog to the writer
    a.click(".ap-m [aria-label='Previous day']")                       # yesterday: a past day with pending tasks
    a.wait_for_timeout(200)
    if a.query_selector("[data-a=apMove]"): a.click("[data-a=apMove] >> nth=0")  # move a pending task
    a.click("[data-a=apClose][aria-label=Close]")
    a.uncheck("[data-ch=apF][data-x=task]")                            # filter
    a.click(".apx-main [data-a=apMon]:not([disabled]) >> nth=-1")      # next month
    a.click("[data-a=apMode][data-x=heat]")                            # heat map
    a.click("[data-a=apLogT]")                                         # history open
    a.wait_for_timeout(2500)                                           # persist.js pushes ~800 ms after save()
    local = a.evaluate(f"()=>({{ap90:curProjectRec().state.ap90, ui:Object.fromEntries({json.dumps(UI)}.map(k=>[k,S.ui[k]])), pid:ROOT.cur.p}})")
    ok(local["ap90"]["perDay"] == 4 and local["ap90"]["start"] == start, "settings saved locally (perDay 4, start)")
    ok(len(local["ap90"]["done"]) >= 1 and len(local["ap90"]["moved"]) >= 1, "task ticked and task moved")
    ok(any(bl.get("item") for d in local["ap90"]["days"].values() for bl in d["blogs"]), "blog sent to writer")
    # --- the server's copy ---
    root = json.loads(server.STATE_FILE.read_text(encoding="utf-8"))
    proj = next(pr for ag in root["agencies"] for pr in ag["projects"] if pr["id"] == local["pid"])
    srv = proj["state"]
    for k in sorted(set(local["ap90"]) | set(srv.get("ap90") or {})):
        if (srv.get("ap90") or {}).get(k) != local["ap90"].get(k): print("  differs:", k)
    ok(srv.get("ap90") == local["ap90"], "server ap90 == browser ap90 (every field: " + ", ".join(sorted(local["ap90"])) + ")")
    ok({k: srv["ui"].get(k) for k in UI} == local["ui"], f"server ui == browser ui {local['ui']}")
    # --- browser B: empty localStorage, must restore from the server ---
    c = b.new_context(http_credentials=AUTH, viewport={"width": 1500, "height": 1300}).new_page()
    c.on("pageerror", lambda e: errs.append(str(e)))
    c.goto(URL); c.wait_for_timeout(3500)
    got = c.evaluate(f"()=>{{ S.view='plan90'; render(); return {{ap90:S.ap90, ui:Object.fromEntries({json.dumps(UI)}.map(k=>[k,S.ui[k]])), heat:!!document.querySelector('.ap-c.hm'), month:document.querySelector('.apx-main h3')?.textContent}}; }}")
    for k in sorted(set(local["ap90"]) | set(got["ap90"] or {})):
        if (got["ap90"] or {}).get(k) != local["ap90"].get(k): print("  fresh differs:", k, json.dumps(got["ap90"].get(k), ensure_ascii=False)[:400], "| was:", json.dumps(local["ap90"].get(k), ensure_ascii=False)[:400])
    ok(got["ap90"] == local["ap90"], "fresh browser restored ap90 from the server")
    ok(got["ui"] == local["ui"] and got["heat"], f"fresh browser restored calendar view ({got['month']}, heat map)")
    b.close()
ok(not errs, "no page errors " + (str(errs[:3]) if errs else ""))
sys.exit(1 if fails else 0)
