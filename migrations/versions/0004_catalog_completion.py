"""Catalog completion: workspace API keys, authorized social feeds, browser push, refund requests, directory/partner/locale."""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

RLS = ('ALTER TABLE "{t}" ENABLE ROW LEVEL SECURITY; ALTER TABLE "{t}" FORCE ROW LEVEL SECURITY;'
       'CREATE POLICY tenant_isolation ON "{t}" USING (tenant_id = sve_current_tenant()) WITH CHECK (tenant_id = sve_current_tenant());')
TS = "TIMESTAMP WITH TIME ZONE"
TABLES = {
    "api_keys": f"""
    id UUID NOT NULL PRIMARY KEY, tenant_id UUID NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL, prefix VARCHAR(16) NOT NULL, token_hash VARCHAR(64) NOT NULL UNIQUE, scope VARCHAR(10) NOT NULL,
    created_by UUID REFERENCES users (id) ON DELETE SET NULL, created_at {TS} DEFAULT now() NOT NULL,
    last_used_at {TS}, expires_at {TS}, revoked_at {TS}""",
    "social_feeds": f"""
    id UUID NOT NULL PRIMARY KEY, tenant_id UUID NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    site_id UUID REFERENCES sites (id) ON DELETE CASCADE, name VARCHAR(120) NOT NULL, source_url TEXT NOT NULL,
    consent JSONB NOT NULL, filters JSONB NOT NULL, items JSONB NOT NULL, approved JSONB NOT NULL,
    embed_token_hash VARCHAR(64), fetched_at {TS}, last_error TEXT, created_by UUID REFERENCES users (id) ON DELETE SET NULL,
    created_at {TS} DEFAULT now() NOT NULL, revoked_at {TS}""",
    "push_subscriptions": f"""
    id UUID NOT NULL PRIMARY KEY, tenant_id UUID NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE, endpoint TEXT NOT NULL, endpoint_hash VARCHAR(64) NOT NULL,
    p256dh VARCHAR(200) NOT NULL, auth VARCHAR(64) NOT NULL, user_agent VARCHAR(300) NOT NULL, receipts JSONB NOT NULL,
    created_at {TS} DEFAULT now() NOT NULL, revoked_at {TS}, UNIQUE (tenant_id, endpoint_hash)""",
    "refund_requests": f"""
    id UUID NOT NULL PRIMARY KEY, tenant_id UUID NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    invoice_id VARCHAR(200) NOT NULL, amount_cents INTEGER NOT NULL, currency VARCHAR(3) NOT NULL, reason TEXT NOT NULL,
    state VARCHAR(20) NOT NULL, requested_by UUID REFERENCES users (id) ON DELETE SET NULL,
    decided_by UUID REFERENCES users (id) ON DELETE SET NULL, detail JSONB NOT NULL, created_at {TS} DEFAULT now() NOT NULL""",
}


def upgrade():
    op.execute("ALTER TABLE tenants ADD COLUMN directory JSONB NOT NULL DEFAULT '{}'::jsonb")
    op.execute("ALTER TABLE tenants ADD COLUMN partner_code VARCHAR(40) UNIQUE")
    op.execute("ALTER TABLE tenants ADD COLUMN referred_by VARCHAR(40)")
    op.execute("CREATE INDEX ix_tenants_referred_by ON tenants (referred_by)")
    op.execute("ALTER TABLE users ADD COLUMN locale VARCHAR(10) NOT NULL DEFAULT 'en'")
    for name, columns in TABLES.items():
        op.execute(f"CREATE TABLE {name} ({columns})")
        op.execute(f"CREATE INDEX ix_{name}_tenant_id ON {name} (tenant_id)")
        op.execute(RLS.format(t=name))
    op.execute("CREATE INDEX ix_push_subscriptions_user_id ON push_subscriptions (user_id)")


def downgrade():
    for name in reversed(TABLES):
        op.execute(f"DROP TABLE {name}")
    op.execute("ALTER TABLE users DROP COLUMN locale")
    op.execute("DROP INDEX ix_tenants_referred_by")
    for col in ("referred_by", "partner_code", "directory"):
        op.execute(f"ALTER TABLE tenants DROP COLUMN {col}")
