from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from twiggy.values import (
    MAX_LINE_QUANTITY,
    MAX_RUPEES,
    PAISE_PER_RUPEE,
    Allergen,
    City,
    CoordinateSource,
    Cuisine,
    Diet,
    VegType,
)

SCHEMA = "twiggy"


class Base(DeclarativeBase):
    metadata = MetaData(
        schema=SCHEMA,
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        },
    )


def choices(column: str, values: type[City | Diet | Cuisine | VegType | CoordinateSource]) -> str:
    return f"{column} IN ({', '.join(repr(value.value) for value in values)})"


ALLERGEN_CHECK = (
    "array_position(allergens, NULL) IS NULL AND allergens <@ ARRAY["
    + ", ".join(repr(value.value) for value in Allergen)
    + "]::text[] AND cardinality(allergens) <= 7"
)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'human' AND auth_subject IS NOT NULL) OR "
            "(kind = 'eval' AND auth_subject IS NULL)",
            name="kind_subject",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    auth_subject: Mapped[UUID | None] = mapped_column(unique=True)
    kind: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint(choices("city", City), name="city"),
        CheckConstraint(choices("diet", Diet), name="diet"),
        CheckConstraint(choices("coordinate_source", CoordinateSource), name="coordinate_source"),
        CheckConstraint("lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="coordinates"),
        CheckConstraint("length(trim(address_text)) BETWEEN 1 AND 300", name="address"),
        CheckConstraint(ALLERGEN_CHECK, name="allergens"),
        CheckConstraint(
            f"default_budget_paise BETWEEN 0 AND {MAX_RUPEES * PAISE_PER_RUPEE}", name="budget"
        ),
        CheckConstraint("version >= 1", name="version"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    city: Mapped[str]
    address_text: Mapped[str] = mapped_column(Text)
    lat: Mapped[float]
    lng: Mapped[float]
    coordinate_source: Mapped[str]
    diet: Mapped[str]
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text))
    default_budget_paise: Mapped[int] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AccessToken(Base):
    __tablename__ = "access_tokens"
    __table_args__ = (
        CheckConstraint("purpose IN ('eval', 'external_mcp', 'genie_internal')", name="purpose"),
        CheckConstraint("scope <> ''", name="scope"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="hash"),
        CheckConstraint("expires_at > issued_at", name="expiry"),
        CheckConstraint("revoked_at IS NULL OR revoked_at >= issued_at", name="revocation"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(unique=True)
    purpose: Mapped[str]
    scope: Mapped[str]
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("id ~ '^R(00[1-9]|0[1-9][0-9]|1[01][0-9]|120)$'", name="source_id"),
        CheckConstraint(choices("city", City), name="city"),
        CheckConstraint(choices("cuisine", Cuisine), name="cuisine"),
        CheckConstraint("lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="coordinates"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="rating"),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="price_band"),
        CheckConstraint("length(trim(name)) > 0", name="name"),
        CheckConstraint(
            "open_hours ~ '^([01][0-9]|2[0-3]):[0-5][0-9]-([01][0-9]|2[0-3]):[0-5][0-9]$'",
            name="open_hours",
        ),
        Index("ix_restaurants_city_availability_cuisine", "city", "is_open", "cuisine"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    city: Mapped[str]
    cuisine: Mapped[str]
    description: Mapped[str] = mapped_column(Text)
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        UniqueConstraint("id", "restaurant_id", name="uq_dishes_id_restaurant_id"),
        CheckConstraint(
            "id ~ '^D(0[0-9]{3}|[12][0-9]{3}|3000)$' AND id <> 'D0000'", name="source_id"
        ),
        CheckConstraint(choices("veg_type", VegType), name="veg_type"),
        CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name="jain_veg"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="spice_level"),
        CheckConstraint(ALLERGEN_CHECK, name="allergens"),
        CheckConstraint("price_paise > 0", name="price"),
        CheckConstraint("prep_minutes BETWEEN 1 AND 1440", name="prep_minutes"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="rating"),
        CheckConstraint("length(trim(name)) > 0", name="name"),
        Index("ix_dishes_restaurant_diet_price", "restaurant_id", "veg_type", "price_paise"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(Text, ForeignKey("restaurants.id"))
    name: Mapped[str] = mapped_column(Text)
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text))
    price_paise: Mapped[int] = mapped_column(BigInteger)
    prep_minutes: Mapped[int]
    rating: Mapped[float]


class Cart(Base):
    __tablename__ = "carts"
    __table_args__ = (
        UniqueConstraint("id", "restaurant_id", name="uq_carts_id_restaurant_id"),
        UniqueConstraint("id", "user_id", name="uq_carts_id_user_id"),
        CheckConstraint("version >= 1 AND constraint_revision >= 0", name="versions"),
        CheckConstraint("jsonb_typeof(active_constraints) = 'object'", name="constraints"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("profiles.user_id", ondelete="CASCADE"), unique=True
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        Text, ForeignKey("restaurants.id"), index=True
    )
    version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    constraint_revision: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    active_constraints: Mapped[dict[str, object]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["carts.id", "carts.restaurant_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["dish_id", "restaurant_id"], ["dishes.id", "dishes.restaurant_id"]),
        CheckConstraint(f"quantity BETWEEN 1 AND {MAX_LINE_QUANTITY}", name="quantity"),
        Index("ix_cart_items_dish_id", "dish_id"),
    )

    cart_id: Mapped[UUID] = mapped_column(primary_key=True)
    dish_id: Mapped[str] = mapped_column(Text, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(Text)
    quantity: Mapped[int]


class CatalogueSeed(Base):
    __tablename__ = "catalogue_seeds"
    __table_args__ = (
        CheckConstraint("restaurant_count > 0 AND dish_count > 0", name="counts"),
        CheckConstraint("jsonb_typeof(file_sha256) = 'object'", name="hashes"),
    )

    version: Mapped[str] = mapped_column(primary_key=True)
    file_sha256: Mapped[dict[str, str]] = mapped_column(JSONB)
    restaurant_count: Mapped[int]
    dish_count: Mapped[int]
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
