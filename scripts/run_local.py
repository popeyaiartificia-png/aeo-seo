"""Run a persistent, loopback-only local app, worker and PostgreSQL. No external accounts required."""
from __future__ import annotations

import argparse
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

from pgserver import PostgresServer

ROOT = Path(__file__).resolve().parents[1]


class LocalPostgresServer(PostgresServer):
    def ensure_postgres_running(self):
        # WAL recovery fsyncs PGDATA. Windows cannot fsync a server log held open
        # there by pg_ctl, so keep the persistent log beside the data directory.
        self.log = self.pgdata.parent / "postgres.log"
        return super().ensure_postgres_running()


def start_local_postgres(pgdata):
    pgdata = Path(pgdata).resolve()
    pgdata.mkdir(parents=True, exist_ok=True)
    return LocalPostgresServer(pgdata, cleanup_mode="stop")


def local_environment(keys, uri, port):
    """Explicit overrides also win over .env in each child process."""
    env = {**os.environ, "SVE_ENV": "dev", "SVE_COOKIE_SECURE": "false", "SVE_SECRET_KEY": keys["session"],
           "SVE_CONNECTION_KEY": keys["connection"], "SVE_BASE_URL": f"http://localhost:{port}",
           "SVE_LEAD_HASH_KEY": keys["lead_hash"],
           "SVE_DATABASE_URL": f"postgresql+psycopg://sve_local:{keys['password']}@{uri.hostname}:{uri.port}/sve_local",
           "SVE_EMAIL_DELIVERY_ENABLED": "false", "SVE_SMTP_HOST": "", "SVE_SMTP_USER": "", "SVE_SMTP_PASSWORD": "",
           "SVE_BILLING_ENABLED": "false", "SVE_AI_GLOBAL_DAILY_BUDGET_CENTS": "0"}
    if (ROOT / "tmp/browsers").is_dir():
        env["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "tmp/browsers")
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose a local port between 1024 and 65535")
    import psycopg
    from cryptography.fernet import Fernet
    from psycopg import sql

    data = ROOT / ".local"
    data.mkdir(exist_ok=True)
    keys_path = data / "keys.json"
    if keys_path.exists():
        keys = json.loads(keys_path.read_text())
    else:
        keys = {"password": secrets.token_hex(24), "session": secrets.token_urlsafe(48),
                "connection": Fernet.generate_key().decode(), "lead_hash": secrets.token_hex(32)}
        with keys_path.open("x", encoding="utf-8") as f:
            json.dump(keys, f)
        if os.name != "nt":
            keys_path.chmod(0o600)
    if "lead_hash" not in keys:
        # Preserve hashes from a local instance created before dedicated key support.
        keys["lead_hash"] = keys["session"]
        keys_path.write_text(json.dumps(keys), encoding="utf-8")
    server = start_local_postgres(data / "postgres")
    children = []
    try:
        uri = urlsplit(server.get_uri())
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname='sve_local'").fetchone():
                conn.execute(sql.SQL("CREATE ROLE sve_local LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}")
                             .format(sql.Literal(keys["password"])))
            if not conn.execute("SELECT 1 FROM pg_database WHERE datname='sve_local'").fetchone():
                conn.execute("CREATE DATABASE sve_local OWNER sve_local")
        env = local_environment(keys, uri, args.port)
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)  # noqa: S603
        stop = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stop.set())
        children.append(subprocess.Popen([sys.executable, "-m", "sve.cli", "worker"], cwd=ROOT, env=env))  # noqa: S603
        children.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "sve.main:app", "--host", "127.0.0.1",  # noqa: S603
                                          "--port", str(args.port), "--no-access-log", "--no-proxy-headers"],
                                         cwd=ROOT, env=env))
        print(f"Local app: http://localhost:{args.port} — create your account through Sign up.", flush=True)
        print("Data is saved in .local/. Ctrl+C stops services. Email, billing and model spending are disabled.", flush=True)
        while not stop.wait(1):
            if any(p.poll() is not None for p in children):
                raise RuntimeError("A local service stopped; inspect its diagnostic output")
    finally:
        try:
            for child in children:
                if child.poll() is None:
                    child.terminate()
            for child in children:
                try:
                    child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)
        finally:
            server.cleanup()


if __name__ == "__main__":
    main()
