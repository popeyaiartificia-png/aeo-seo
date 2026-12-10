"""Run: .venv\\Scripts\\python -m pytest test_accounts.py -q   (no email is sent)"""
import json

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

    # a client save changes only their project, even if they send changes to another one
    root["savedAt"] = 2
    root["agencies"][0]["projects"][0]["state"] = {"x": 10}
    root["agencies"][0]["projects"].append({"id": "p2", "state": {"x": "hacked"}})
    assert c.post("/api/state", auth=ana, json=root).status_code == 200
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
