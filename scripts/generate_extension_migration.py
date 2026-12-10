"""Development helper. Generate a frozen SQL migration from extension metadata once."""
import sys
from pathlib import Path

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from sve.models import Base

ORIGINAL = {"tenants", "users", "memberships", "sessions", "password_resets", "security_events", "jobs",
            "pause_switches", "sites", "crawl_runs", "pages", "findings", "audit_events"}
target = Path("migrations/versions/0002_platform_workflows.py")
if target.exists() and "--replace-draft" not in sys.argv:
    raise SystemExit("Migration already exists; write a new migration for further changes")
tables = [t for t in Base.metadata.sorted_tables if t.name not in ORIGINAL]
dialect = postgresql.dialect()
statements = []
for t in tables:
    statements.append(str(CreateTable(t).compile(dialect=dialect)))
    statements.extend(str(CreateIndex(i).compile(dialect=dialect)) for i in sorted(t.indexes, key=lambda i: i.name))
    if "tenant_id" in t.c:
        statements.append(f'ALTER TABLE "{t.name}" ENABLE ROW LEVEL SECURITY; ALTER TABLE "{t.name}" FORCE ROW LEVEL SECURITY;'
                          f'CREATE POLICY tenant_isolation ON "{t.name}" USING (tenant_id = sve_current_tenant()) '
                          'WITH CHECK (tenant_id = sve_current_tenant());')
body = '\n'.join(f'    op.execute({sql!r})' for sql in statements)
drops = '\n'.join(f'    op.drop_table({t.name!r})' for t in reversed(tables))
target.write_text('"""Scoped intelligence, provider, execution and operations workflows."""\nfrom alembic import op\n\n'
                  'revision = "0002"\ndown_revision = "0001"\nbranch_labels = None\ndepends_on = None\n\n'
                  f'def upgrade():\n{body}\n\n\ndef downgrade():\n{drops}\n', encoding='utf-8')
print(f"Generated {target} with {len(tables)} tables")
