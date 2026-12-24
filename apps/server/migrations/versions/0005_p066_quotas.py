import sqlalchemy as sa
from alembic import op

revision = "0005_p066_quotas"
down_revision = "0004_p04_genie"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quota_windows",
        sa.Column("bucket", sa.String(), nullable=False),
        sa.Column("window_start", sa.BigInteger(), nullable=False),
        sa.Column("requests", sa.BigInteger(), nullable=False),
        sa.Column("tokens", sa.BigInteger(), nullable=False),
        sa.Column("cost_nanos", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("bucket", "window_start", name="pk_quota_windows"),
        sa.CheckConstraint(
            "requests >= 0 AND tokens >= 0 AND cost_nanos >= 0",
            name=op.f("ck_quota_windows_nonnegative"),
        ),
        schema="twiggy",
    )
    op.create_index(
        "ix_quota_windows_window_start", "quota_windows", ["window_start"], schema="twiggy"
    )
    op.create_table(
        "provider_leases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_provider_leases"),
        schema="twiggy",
    )
    op.create_index(
        "ix_provider_leases_expires_at", "provider_leases", ["expires_at"], schema="twiggy"
    )


def downgrade() -> None:
    op.drop_table("provider_leases", schema="twiggy")
    op.drop_table("quota_windows", schema="twiggy")
