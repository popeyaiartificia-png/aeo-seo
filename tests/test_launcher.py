"""Persistent embedded PostgreSQL restarts must preserve data on Windows."""

import atexit

import psycopg
import pytest
from pgserver._commands import pg_ctl

from scripts.run_local import start_local_postgres


@pytest.mark.parametrize("unclean", [False, True], ids=["clean-restart", "wal-recovery"])
def test_launcher_postgres_preserves_data_across_restart(tmp_path, unclean):
    pgdata = tmp_path / "isolated-launcher" / "postgres"
    server = start_local_postgres(pgdata)
    try:
        assert server.log == pgdata.parent / "postgres.log"
        assert not server.log.is_relative_to(pgdata)
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            conn.execute("CREATE TABLE local_restart_evidence (id integer PRIMARY KEY, evidence text)")
            conn.execute("INSERT INTO local_restart_evidence VALUES (1, 'committed before restart')")
        if unclean:
            # Immediate shutdown skips a clean checkpoint and exercises actual WAL
            # recovery. The exact isolated PGDATA is the only process target.
            pg_ctl(["-w", "-m", "immediate", "stop"], pgdata=pgdata, user=server.system_user, timeout=20)
    finally:
        server.cleanup()
        atexit.unregister(server._cleanup)
    assert (pgdata / "PG_VERSION").is_file()
    assert not (pgdata / "postmaster.pid").exists()

    recovered = start_local_postgres(pgdata)
    try:
        with psycopg.connect(recovered.get_uri(), autocommit=True) as conn:
            assert conn.execute("SELECT evidence FROM local_restart_evidence WHERE id = 1").fetchone() == ("committed before restart",)
        assert recovered.log.is_file()
    finally:
        recovered.cleanup()
        atexit.unregister(recovered._cleanup)
    assert (pgdata / "PG_VERSION").is_file()
    assert not (pgdata / "postmaster.pid").exists()
