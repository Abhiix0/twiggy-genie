"""Add checkout confirmations and order persistence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_p02_orders"
down_revision = "0002_p01_commerce"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("uq_carts_id_user_id", "carts", ["id", "user_id"], schema="twiggy")
    op.create_table(
        "checkout_confirmations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("cart_version", sa.BigInteger(), nullable=False),
        sa.Column("profile_version", sa.BigInteger(), nullable=False),
        sa.Column("constraint_revision", sa.BigInteger(), nullable=False),
        sa.Column("quote", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("quote_hash", sa.String(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "budget_override_approved",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("high_value_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "jsonb_typeof(quote) = 'object'", name=op.f("ck_checkout_confirmations_quote")
        ),
        sa.CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$' AND quote_hash ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_checkout_confirmations_hashes"),
        ),
        sa.CheckConstraint(
            "NOT budget_override_approved OR approved_at IS NOT NULL",
            name=op.f("ck_checkout_confirmations_budget"),
        ),
        sa.CheckConstraint(
            "approved_at IS NULL OR (approved_at >= issued_at AND approved_at < expires_at)",
            name=op.f("ck_checkout_confirmations_approval_time"),
        ),
        sa.CheckConstraint(
            "cart_version >= 1 AND profile_version >= 1 AND constraint_revision >= 0",
            name=op.f("ck_checkout_confirmations_versions"),
        ),
        sa.CheckConstraint(
            "consumed_at IS NULL OR (approved_at IS NOT NULL AND invalidated_at IS NULL "
            "AND consumed_at >= coalesce(high_value_approved_at, approved_at) "
            "AND consumed_at < expires_at)",
            name=op.f("ck_checkout_confirmations_consumption"),
        ),
        sa.CheckConstraint("expires_at > issued_at", name=op.f("ck_checkout_confirmations_expiry")),
        sa.CheckConstraint(
            "high_value_approved_at IS NULL OR (approved_at IS NOT NULL "
            "AND high_value_approved_at >= approved_at AND high_value_approved_at < expires_at)",
            name=op.f("ck_checkout_confirmations_high_value_time"),
        ),
        sa.CheckConstraint(
            "invalidated_at IS NULL OR invalidated_at >= issued_at",
            name=op.f("ck_checkout_confirmations_invalidation"),
        ),
        sa.ForeignKeyConstraint(
            ["cart_id", "user_id"],
            ["twiggy.carts.id", "twiggy.carts.user_id"],
            name=op.f("fk_checkout_confirmations_cart_id_carts"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checkout_confirmations")),
        sa.UniqueConstraint("id", "user_id", name="uq_checkout_confirmations_id_user_id"),
        sa.UniqueConstraint("token_hash", name=op.f("uq_checkout_confirmations_token_hash")),
        schema="twiggy",
    )
    op.create_index(
        "ix_checkout_confirmations_cart",
        "checkout_confirmations",
        ["cart_id"],
        unique=False,
        schema="twiggy",
    )
    op.create_index(
        "ix_checkout_confirmations_expiry",
        "checkout_confirmations",
        ["expires_at"],
        unique=False,
        schema="twiggy",
    )
    op.create_index(
        "uq_checkout_confirmations_open_cart",
        "checkout_confirmations",
        ["cart_id"],
        unique=True,
        schema="twiggy",
        postgresql_where=sa.text("invalidated_at IS NULL AND consumed_at IS NULL"),
    )
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("confirmation_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=False),
        sa.Column("restaurant_name", sa.Text(), nullable=False),
        sa.Column("delivery_address", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("eta_minutes", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("speed_factor", sa.Integer(), nullable=False),
        sa.Column("placed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("preparing_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dispatch_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "jsonb_typeof(delivery_address) = 'object'", name=op.f("ck_orders_address")
        ),
        sa.CheckConstraint(
            "status IN ('PLACED', 'ACCEPTED', 'PREPARING', "
            "'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')",
            name=op.f("ck_orders_status"),
        ),
        sa.CheckConstraint(
            "placed_at < accepted_due_at AND accepted_due_at < preparing_due_at "
            "AND preparing_due_at < dispatch_due_at AND dispatch_due_at <= delivered_due_at",
            name=op.f("ck_orders_schedule"),
        ),
        sa.CheckConstraint("speed_factor BETWEEN 1 AND 3600", name=op.f("ck_orders_speed")),
        sa.CheckConstraint("total_paise > 0 AND eta_minutes > 0", name=op.f("ck_orders_total_eta")),
        sa.ForeignKeyConstraint(
            ["confirmation_id", "user_id"],
            ["twiggy.checkout_confirmations.id", "twiggy.checkout_confirmations.user_id"],
            name=op.f("fk_orders_confirmation_id_checkout_confirmations"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint("confirmation_id", name=op.f("uq_orders_confirmation_id")),
        schema="twiggy",
    )
    op.create_index(
        "ix_orders_owner_history",
        "orders",
        ["user_id", "placed_at", "id"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "order_events",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('PLACED', 'ACCEPTED', 'PREPARING', "
            "'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')",
            name=op.f("ck_order_events_status"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id"], ["twiggy.orders.id"], name=op.f("fk_order_events_order_id_orders")
        ),
        sa.PrimaryKeyConstraint("order_id", "status", name=op.f("pk_order_events")),
        schema="twiggy",
    )
    op.create_table(
        "order_items",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_paise", sa.BigInteger(), nullable=False),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("veg_type", sa.String(), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.CheckConstraint(
            "NOT jain_friendly OR veg_type = 'veg'", name=op.f("ck_order_items_jain_veg")
        ),
        sa.CheckConstraint(
            "array_position(allergens, NULL) IS NULL AND allergens <@ "
            "ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[] "
            "AND cardinality(allergens) <= 7",
            name=op.f("ck_order_items_allergens"),
        ),
        sa.CheckConstraint(
            "veg_type IN ('veg', 'egg', 'nonveg')", name=op.f("ck_order_items_veg_type")
        ),
        sa.CheckConstraint("prep_minutes BETWEEN 1 AND 1440", name=op.f("ck_order_items_prep")),
        sa.CheckConstraint("quantity BETWEEN 1 AND 50", name=op.f("ck_order_items_quantity")),
        sa.CheckConstraint("unit_price_paise > 0", name=op.f("ck_order_items_price")),
        sa.ForeignKeyConstraint(
            ["order_id"], ["twiggy.orders.id"], name=op.f("fk_order_items_order_id_orders")
        ),
        sa.PrimaryKeyConstraint("order_id", "dish_id", name=op.f("pk_order_items")),
        schema="twiggy",
    )
    op.execute("""
        CREATE FUNCTION twiggy.reject_history_edit() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Order history rows are immutable' USING ERRCODE = '23514';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER protect_order_items BEFORE UPDATE OR DELETE ON twiggy.order_items
        FOR EACH ROW EXECUTE FUNCTION twiggy.reject_history_edit()
    """)
    op.execute("""
        CREATE TRIGGER protect_order_events BEFORE UPDATE OR DELETE ON twiggy.order_events
        FOR EACH ROW EXECUTE FUNCTION twiggy.reject_history_edit()
    """)
    op.execute("""
        CREATE FUNCTION twiggy.protect_order_snapshot() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF (to_jsonb(NEW) - 'status') IS DISTINCT FROM (to_jsonb(OLD) - 'status') THEN
                RAISE EXCEPTION 'Order snapshots are immutable' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER protect_order_snapshot BEFORE UPDATE ON twiggy.orders
        FOR EACH ROW EXECUTE FUNCTION twiggy.protect_order_snapshot()
    """)


def downgrade() -> None:
    op.drop_table("order_items", schema="twiggy")
    op.drop_table("order_events", schema="twiggy")
    op.drop_index("ix_orders_owner_history", table_name="orders", schema="twiggy")
    op.drop_table("orders", schema="twiggy")
    op.drop_index(
        "uq_checkout_confirmations_open_cart",
        table_name="checkout_confirmations",
        schema="twiggy",
        postgresql_where=sa.text("invalidated_at IS NULL AND consumed_at IS NULL"),
    )
    op.drop_index(
        "ix_checkout_confirmations_expiry", table_name="checkout_confirmations", schema="twiggy"
    )
    op.drop_index(
        "ix_checkout_confirmations_cart", table_name="checkout_confirmations", schema="twiggy"
    )
    op.drop_table("checkout_confirmations", schema="twiggy")
    op.drop_constraint("uq_carts_id_user_id", "carts", schema="twiggy", type_="unique")
    op.execute("DROP FUNCTION twiggy.protect_order_snapshot()")
    op.execute("DROP FUNCTION twiggy.reject_history_edit()")
