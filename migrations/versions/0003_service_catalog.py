"""Service-catalog expansion: answer-engine schedules, alert channels, report share links, tenant branding."""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

RLS = ('ALTER TABLE "{t}" ENABLE ROW LEVEL SECURITY; ALTER TABLE "{t}" FORCE ROW LEVEL SECURITY;'
       'CREATE POLICY tenant_isolation ON "{t}" USING (tenant_id = sve_current_tenant()) WITH CHECK (tenant_id = sve_current_tenant());')


def upgrade():
    op.execute("ALTER TABLE visibility_benchmarks ADD COLUMN collection JSONB NOT NULL DEFAULT '{}'::jsonb")
    op.execute("ALTER TABLE tenants ADD COLUMN branding JSONB NOT NULL DEFAULT '{}'::jsonb")
    op.execute("""
CREATE TABLE notification_channels (
    id UUID NOT NULL, tenant_id UUID NOT NULL, kind VARCHAR(30) NOT NULL, name VARCHAR(200) NOT NULL,
    config JSONB NOT NULL, secret_enc TEXT, events JSONB NOT NULL, active BOOLEAN NOT NULL,
    last_delivery_at TIMESTAMP WITH TIME ZONE, last_error TEXT, created_by UUID,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL
)""")
    op.execute("CREATE INDEX ix_notification_channels_tenant_id ON notification_channels (tenant_id)")
    op.execute(RLS.format(t="notification_channels"))
    op.execute("""
CREATE TABLE report_shares (
    id UUID NOT NULL, tenant_id UUID NOT NULL, artifact_id UUID NOT NULL, token_hash VARCHAR(64) NOT NULL,
    password_hash TEXT, expires_at TIMESTAMP WITH TIME ZONE, revoked_at TIMESTAMP WITH TIME ZONE,
    views INTEGER NOT NULL, last_viewed_at TIMESTAMP WITH TIME ZONE, created_by UUID,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id), UNIQUE (tenant_id, token_hash),
    FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
    FOREIGN KEY(artifact_id) REFERENCES report_artifacts (id) ON DELETE CASCADE,
    FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL
)""")
    op.execute("CREATE INDEX ix_report_shares_tenant_id ON report_shares (tenant_id)")
    op.execute("CREATE INDEX ix_report_shares_artifact_id ON report_shares (artifact_id)")
    op.execute(RLS.format(t="report_shares"))


def downgrade():
    op.execute("DROP TABLE report_shares")
    op.execute("DROP TABLE notification_channels")
    op.execute("ALTER TABLE tenants DROP COLUMN branding")
    op.execute("ALTER TABLE visibility_benchmarks DROP COLUMN collection")
