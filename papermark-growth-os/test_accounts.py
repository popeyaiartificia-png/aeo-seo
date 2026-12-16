"""Run: .venv\\Scripts\\python -m pytest test_accounts.py -q   (no email is sent)"""
import json

import httpx
from fastapi.testclient import TestClient

import accounts
import server

ROOT = {"savedAt": 1, "cur": {"a": "ag1", "p": "p1"}, "agencies": [
    {"id": "ag1", "name": "Agency", "projects": [{"id": "p1", "name": "Client A", "state": {"x": 1}}, {"id": "p2", "name": "Client B", "state": {"x": 2}}]}]}


def test_accounts(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(accounts, "_cache", {"at": 0.0, "doc": None})
    monkeypatch.setattr(server, "STATE_FILE", tmp_path / "root.json")
    monkeypatch.setattr(server, "APP_PASSWORD", "break-glass")
    monkeypatch.setattr(server, "env_keys", lambda: {})
    monkeypatch.setattr(server, "system_resolver", lambda h, p: ["93.184.216.34"])  # WP_URL must resolve to a public IP
    (tmp_path / "root.json").write_text(json.dumps(ROOT))
    c = TestClient(server.app)
    owner = ("anyone", "break-glass")

    assert c.get("/api/state").status_code == 401
    assert c.get("/api/me", auth=owner).json()["role"] == "owner"

    # owner invites a client for p1 only; no SMTP -> link comes back
    r = c.post("/api/users", auth=owner, json={"email": "Ana@Client.com", "name": "Ana", "role": "client", "projects": ["ag1::p1"]})
    assert r.status_code == 200 and r.json()["emailed"] is False
    link = r.json()["invite_url"].split("testserver")[1]
    assert c.post("/api/users", auth=owner, json={"email": "x@y.com", "role": "client"}).status_code == 422

    # invite page is public; short/mismatched password refused; token is single-use
    assert c.get(link).status_code == 200
    assert "must match" in c.post(link, data={"password": "short", "password2": "short"}).text
    assert c.post(link, data={"password": "correct horse 1", "password2": "correct horse 1"}).status_code == 200
    assert c.get(link).status_code == 404
    assert "scrypt$" in (tmp_path / "users.json").read_text() and "correct horse" not in (tmp_path / "users.json").read_text()

    ana = ("ana@client.com", "correct horse 1")
    assert c.get("/api/state", auth=("ana@client.com", "wrong password")).status_code == 401
    root = c.get("/api/state", auth=ana).json()["root"]
    assert [p["id"] for a in root["agencies"] for p in a["projects"]] == ["p1"]
    assert c.get("/api/keys/status", auth=ana).status_code == 403
    assert c.get("/api/users", auth=ana).status_code == 403

    # client portal → Connections: own project only, project-level keys only, never the agency's keys
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    mine, theirs = {"X-Company": "ag1", "X-Project": "p1"}, {"X-Company": "ag1", "X-Project": "p2"}
    c.post("/api/keys", auth=owner, headers=mine, json={"level": "company", "keys": {"SEMRUSH_KEY": "agency-secret"}})
    assert c.post("/api/keys", auth=ana, headers=theirs, json={"level": "project", "keys": {"SEMRUSH_KEY": "x"}}).status_code == 403
    assert c.post("/api/keys", auth=ana, headers=mine, json={"level": "company", "keys": {"AHREFS_KEY": "client-key"}}).status_code == 200
    st = c.get("/api/keys/status", auth=ana, headers=mine).json()
    assert st["company"] == {} and st["server"] == [] and st["project"] == {"AHREFS_KEY": "…-key"}  # saved on p1, not the agency
    assert "AHREFS_KEY" not in c.get("/api/keys/status", auth=owner, headers=mine).json()["company"]
    assert c.get("/api/google/connect?company=ag1&project=p2", auth=ana, follow_redirects=False).status_code == 403
    assert c.get("/api/google/connect?company=ag1&project=p1", auth=ana, follow_redirects=False).status_code in (302, 307)
    assert c.get("/api/blogs", auth=ana, headers=mine).status_code != 403
    assert c.post("/api/blogs", auth=ana, headers=mine, json={"name": "x"}).status_code == 403  # read only
    assert c.get("/api/positions", auth=ana, headers=mine).status_code == 403  # every other API stays closed

    # key tests use only the client's own project keys, and the agency's WordPress login can't be sent to a new address
    sent = []
    monkeypatch.setattr(server.httpx, "get", lambda url, **kw: sent.append((url, kw.get("auth"))) or httpx.Response(
        200, json={"name": "wp"}, request=httpx.Request("GET", url)))
    c.post("/api/keys", auth=owner, headers=mine, json={"level": "project", "keys": {
        "WP_URL": "https://client.example", "WP_USER": "agency-admin", "WP_APP_PASSWORD": "agency-wp-secret"}})
    assert c.post("/api/keys", auth=ana, headers=mine, json={"level": "project", "keys": {"WP_URL": "https://evil.example"}}).status_code == 422
    assert c.post("/api/keys", auth=ana, headers=mine, json={"level": "project", "keys": {"LLM_DAILY_TOKENS": "0"}}).status_code == 403
    assert c.post("/api/keys/test", auth=ana, headers=mine, json={"provider": "semrush"}).json()["ok"] is False  # agency's company key unused
    assert c.post("/api/keys/test", auth=ana, headers=mine, json={"provider": "openai"}).json()["ok"] is False
    assert sent == []
    assert c.post("/api/keys/test", auth=ana, headers=mine, json={"provider": "wordpress"}).json()["ok"]
    assert sent[-1][0].startswith("https://client.example/")
    assert c.post("/api/keys", auth=ana, headers=mine, json={"level": "project", "keys": {
        "WP_URL": "https://new.example", "WP_USER": "ana", "WP_APP_PASSWORD": "ana-secret"}}).status_code == 200
    c.post("/api/keys/test", auth=ana, headers=mine, json={"provider": "wordpress"})
    assert sent[-1] == ("https://new.example/wp-json/wp/v2/users/me", ("ana", "ana-secret"))

    # a client save changes only their project, even if they send changes to another one
    root["savedAt"] = 9_999_999_999_999  # ignored: the server sets savedAt, so a client can't lock the agency out of saving
    root["agencies"][0]["projects"][0]["state"] = {"x": 10}
    root["agencies"][0]["projects"].append({"id": "p2", "state": {"x": "hacked"}})
    assert c.post("/api/state", auth=ana, json=root).json()["conflicts"] == []
    full = c.get("/api/state", auth=owner).json()["root"]
    assert [p["state"]["x"] for p in full["agencies"][0]["projects"]] == [10, 2]

    # team member: sees everything, can't manage users; removing a user locks them out
    link = c.post("/api/users", auth=owner, json={"email": "tom@agency.com", "role": "team"}).json()["invite_url"].split("testserver")[1]
    c.post(link, data={"password": "team password", "password2": "team password"})
    tom = ("tom@agency.com", "team password")
    assert len(c.get("/api/state", auth=tom).json()["root"]["agencies"][0]["projects"]) == 2
    assert c.post("/api/users", auth=tom, json={"email": "e@x.com"}).status_code == 403
    assert c.delete("/api/users/ana@client.com", auth=owner).status_code == 200
    assert c.get("/api/state", auth=ana).status_code == 401
