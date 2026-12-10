"""Exercise a real PostgreSQL archive restore into a separate, disposable database."""
import os
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import pytest


def test_backup_restore_preserves_evidence_and_rls(db, make_user, tmp_path):
    import conftest
    import psycopg
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from sve import audit, tenancy
    from sve.db import bind_tenant

    if conftest._server is None:
        pytest.skip("Restore drill needs the disposable embedded PostgreSQL administrator")
    from pgserver._commands import POSTGRES_BIN_PATH

    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    tenancy.create_site(db, ctx, url="https://restore.example", authorized=True)
    expected = audit.verify_chain(db, tenant.id)
    db.commit()
    u = urlsplit(conftest._server.get_uri())
    env = {**os.environ, "PGHOST": u.hostname, "PGPORT": str(u.port), "PGUSER": u.username,
           "PGDATABASE": "sve_test", "PGPASSWORD": u.password or ""}
    suffix = ".exe" if os.name == "nt" else ""
    archive = tmp_path / "recovery.dump"
    subprocess.run([str(Path(POSTGRES_BIN_PATH) / f"pg_dump{suffix}"), "--format=custom", "--file", str(archive)],
                   env=env, check=True, capture_output=True, timeout=60)
    restore_name = "sve_restore_" + uuid.uuid4().hex[:12]
    with psycopg.connect(conftest._server.get_uri(), autocommit=True) as admin:
        from psycopg import sql
        admin.execute(sql.SQL("CREATE DATABASE {} OWNER sve").format(sql.Identifier(restore_name)))
        try:
            subprocess.run([str(Path(POSTGRES_BIN_PATH) / f"pg_restore{suffix}"), "--exit-on-error",
                            "--dbname", restore_name, str(archive)], env=env, check=True, capture_output=True, timeout=60)
            engine = create_engine(f"postgresql+psycopg://sve:sve@{u.hostname}:{u.port}/{restore_name}")
            try:
                with Session(engine) as restored:
                    assert restored.scalar(text("SELECT count(*) FROM sites")) == 0
                    bind_tenant(restored, tenant.id)
                    assert restored.scalar(text("SELECT domain FROM sites")) == "restore.example"
                    assert audit.verify_chain(restored, tenant.id) == expected
            finally:
                engine.dispose()
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(restore_name)))
