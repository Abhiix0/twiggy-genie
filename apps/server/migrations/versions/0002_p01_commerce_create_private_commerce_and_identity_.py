"""Create private commerce and identity tables."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_p01_commerce"
down_revision = "0001_p00_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA twiggy")
    op.create_table(
        "catalogue_seeds",
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("file_sha256", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("restaurant_count", sa.Integer(), nullable=False),
        sa.Column("dish_count", sa.Integer(), nullable=False),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "jsonb_typeof(file_sha256) = 'object'", name=op.f("ck_catalogue_seeds_hashes")
        ),
        sa.CheckConstraint(
            "restaurant_count > 0 AND dish_count > 0", name=op.f("ck_catalogue_seeds_counts")
        ),
        sa.PrimaryKeyConstraint("version", name=op.f("pk_catalogue_seeds")),
        schema="twiggy",
    )
    op.create_table(
        "restaurants",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("cuisine", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("lng", sa.Double(), nullable=False),
        sa.Column("rating", sa.Double(), nullable=False),
        sa.Column("open_hours", sa.String(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune')",
            name=op.f("ck_restaurants_city"),
        ),
        sa.CheckConstraint(
            "cuisine IN ('South Indian', 'Chinese', 'Street Food', 'Healthy', "
            "'North Indian', 'Seafood', 'Biryani', 'Desserts')",
            name=op.f("ck_restaurants_cuisine"),
        ),
        sa.CheckConstraint(
            "id ~ '^R(00[1-9]|0[1-9][0-9]|1[01][0-9]|120)$'", name=op.f("ck_restaurants_source_id")
        ),
        sa.CheckConstraint(
            "open_hours ~ '^([01][0-9]|2[0-3]):[0-5][0-9]-([01][0-9]|2[0-3]):[0-5][0-9]$'",
            name=op.f("ck_restaurants_open_hours"),
        ),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name=op.f("ck_restaurants_coordinates"),
        ),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_restaurants_name")),
        sa.CheckConstraint("price_band BETWEEN 1 AND 4", name=op.f("ck_restaurants_price_band")),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name=op.f("ck_restaurants_rating")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restaurants")),
        schema="twiggy",
    )
    op.create_index(
        "ix_restaurants_city_availability_cuisine",
        "restaurants",
        ["city", "is_open", "cuisine"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("auth_subject", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(kind = 'human' AND auth_subject IS NOT NULL) OR "
            "(kind = 'eval' AND auth_subject IS NULL)",
            name=op.f("ck_users_kind_subject"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("auth_subject", name=op.f("uq_users_auth_subject")),
        schema="twiggy",
    )
    op.create_table(
        "access_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("purpose", sa.String(), nullable=False),
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column(
            "issued_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "purpose IN ('eval', 'external_mcp', 'genie_internal')",
            name=op.f("ck_access_tokens_purpose"),
        ),
        sa.CheckConstraint("scope <> ''", name=op.f("ck_access_tokens_scope")),
        sa.CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_access_tokens_hash")),
        sa.CheckConstraint("expires_at > issued_at", name=op.f("ck_access_tokens_expiry")),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= issued_at",
            name=op.f("ck_access_tokens_revocation"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_access_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_access_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_access_tokens_token_hash")),
        schema="twiggy",
    )
    op.create_index(
        op.f("ix_access_tokens_user_id"),
        "access_tokens",
        ["user_id"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "dishes",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("veg_type", sa.String(), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.Integer(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("price_paise", sa.BigInteger(), nullable=False),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Double(), nullable=False),
        sa.CheckConstraint(
            "NOT jain_friendly OR veg_type = 'veg'", name=op.f("ck_dishes_jain_veg")
        ),
        sa.CheckConstraint(
            "array_position(allergens, NULL) IS NULL AND allergens <@ "
            "ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[] "
            "AND cardinality(allergens) <= 7",
            name=op.f("ck_dishes_allergens"),
        ),
        sa.CheckConstraint(
            "id ~ '^D(0[0-9]{3}|[12][0-9]{3}|3000)$' AND id <> 'D0000'",
            name=op.f("ck_dishes_source_id"),
        ),
        sa.CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name=op.f("ck_dishes_veg_type")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_dishes_name")),
        sa.CheckConstraint("prep_minutes BETWEEN 1 AND 1440", name=op.f("ck_dishes_prep_minutes")),
        sa.CheckConstraint("price_paise > 0", name=op.f("ck_dishes_price")),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name=op.f("ck_dishes_rating")),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 5", name=op.f("ck_dishes_spice_level")),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["twiggy.restaurants.id"],
            name=op.f("fk_dishes_restaurant_id_restaurants"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dishes")),
        sa.UniqueConstraint("id", "restaurant_id", name="uq_dishes_id_restaurant_id"),
        schema="twiggy",
    )
    op.create_index(
        "ix_dishes_restaurant_diet_price",
        "dishes",
        ["restaurant_id", "veg_type", "price_paise"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("address_text", sa.Text(), nullable=False),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("lng", sa.Double(), nullable=False),
        sa.Column("coordinate_source", sa.String(), nullable=False),
        sa.Column("diet", sa.String(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("default_budget_paise", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "array_position(allergens, NULL) IS NULL AND allergens <@ "
            "ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[] "
            "AND cardinality(allergens) <= 7",
            name=op.f("ck_profiles_allergens"),
        ),
        sa.CheckConstraint(
            "city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune')",
            name=op.f("ck_profiles_city"),
        ),
        sa.CheckConstraint(
            "coordinate_source IN ('user_supplied', 'demo_city_center')",
            name=op.f("ck_profiles_coordinate_source"),
        ),
        sa.CheckConstraint(
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name=op.f("ck_profiles_diet")
        ),
        sa.CheckConstraint(
            "default_budget_paise BETWEEN 0 AND 100000000000", name=op.f("ck_profiles_budget")
        ),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name=op.f("ck_profiles_coordinates"),
        ),
        sa.CheckConstraint(
            "length(trim(address_text)) BETWEEN 1 AND 300", name=op.f("ck_profiles_address")
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_profiles_version")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_profiles_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_profiles")),
        schema="twiggy",
    )
    op.create_table(
        "carts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=True),
        sa.Column("version", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "constraint_revision", sa.BigInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "active_constraints",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "jsonb_typeof(active_constraints) = 'object'", name=op.f("ck_carts_constraints")
        ),
        sa.CheckConstraint(
            "version >= 1 AND constraint_revision >= 0", name=op.f("ck_carts_versions")
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["twiggy.restaurants.id"],
            name=op.f("fk_carts_restaurant_id_restaurants"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.profiles.user_id"],
            name=op.f("fk_carts_user_id_profiles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_carts")),
        sa.UniqueConstraint("id", "restaurant_id", name="uq_carts_id_restaurant_id"),
        sa.UniqueConstraint("user_id", name=op.f("uq_carts_user_id")),
        schema="twiggy",
    )
    op.create_index(
        op.f("ix_carts_restaurant_id"), "carts", ["restaurant_id"], unique=False, schema="twiggy"
    )
    op.create_table(
        "cart_items",
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Text(), nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity BETWEEN 1 AND 50", name=op.f("ck_cart_items_quantity")),
        sa.ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["twiggy.carts.id", "twiggy.carts.restaurant_id"],
            name=op.f("fk_cart_items_cart_id_carts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["twiggy.dishes.id", "twiggy.dishes.restaurant_id"],
            name=op.f("fk_cart_items_dish_id_dishes"),
        ),
        sa.PrimaryKeyConstraint("cart_id", "dish_id", name=op.f("pk_cart_items")),
        schema="twiggy",
    )
    op.create_index(
        "ix_cart_items_dish_id", "cart_items", ["dish_id"], unique=False, schema="twiggy"
    )


def downgrade() -> None:
    op.drop_index("ix_cart_items_dish_id", table_name="cart_items", schema="twiggy")
    op.drop_table("cart_items", schema="twiggy")
    op.drop_index(op.f("ix_carts_restaurant_id"), table_name="carts", schema="twiggy")
    op.drop_table("carts", schema="twiggy")
    op.drop_table("profiles", schema="twiggy")
    op.drop_index("ix_dishes_restaurant_diet_price", table_name="dishes", schema="twiggy")
    op.drop_table("dishes", schema="twiggy")
    op.drop_index(op.f("ix_access_tokens_user_id"), table_name="access_tokens", schema="twiggy")
    op.drop_table("access_tokens", schema="twiggy")
    op.drop_table("users", schema="twiggy")
    op.drop_index(
        "ix_restaurants_city_availability_cuisine", table_name="restaurants", schema="twiggy"
    )
    op.drop_table("restaurants", schema="twiggy")
    op.drop_table("catalogue_seeds", schema="twiggy")
    op.execute("DROP SCHEMA twiggy")
