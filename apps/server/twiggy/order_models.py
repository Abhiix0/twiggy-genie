from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from twiggy.models import ALLERGEN_CHECK
from twiggy.models import Base as Base
from twiggy.values import MAX_LINE_QUANTITY


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


VALID_STATUS = "status IN (" + ", ".join(repr(status.value) for status in OrderStatus) + ")"


class CheckoutConfirmation(Base):
    __tablename__ = "checkout_confirmations"
    __table_args__ = (
        ForeignKeyConstraint(["cart_id", "user_id"], ["carts.id", "carts.user_id"]),
        UniqueConstraint("id", "user_id", name="uq_checkout_confirmations_id_user_id"),
        CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$' AND quote_hash ~ '^[0-9a-f]{64}$'", name="hashes"
        ),
        CheckConstraint(
            "cart_version >= 1 AND profile_version >= 1 AND constraint_revision >= 0",
            name="versions",
        ),
        CheckConstraint("jsonb_typeof(quote) = 'object'", name="quote"),
        CheckConstraint("expires_at > issued_at", name="expiry"),
        CheckConstraint(
            "invalidated_at IS NULL OR invalidated_at >= issued_at", name="invalidation"
        ),
        CheckConstraint(
            "approved_at IS NULL OR (approved_at >= issued_at AND approved_at < expires_at)",
            name="approval_time",
        ),
        CheckConstraint(
            "high_value_approved_at IS NULL OR (approved_at IS NOT NULL "
            "AND high_value_approved_at >= approved_at AND high_value_approved_at < expires_at)",
            name="high_value_time",
        ),
        CheckConstraint("NOT budget_override_approved OR approved_at IS NOT NULL", name="budget"),
        CheckConstraint(
            "consumed_at IS NULL OR (approved_at IS NOT NULL AND invalidated_at IS NULL "
            "AND consumed_at >= coalesce(high_value_approved_at, approved_at) "
            "AND consumed_at < expires_at)",
            name="consumption",
        ),
        Index(
            "uq_checkout_confirmations_open_cart",
            "cart_id",
            unique=True,
            postgresql_where=text("invalidated_at IS NULL AND consumed_at IS NULL"),
        ),
        Index("ix_checkout_confirmations_expiry", "expires_at"),
        Index("ix_checkout_confirmations_cart", "cart_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    cart_id: Mapped[UUID]
    token_hash: Mapped[str] = mapped_column(unique=True)
    cart_version: Mapped[int] = mapped_column(BigInteger)
    profile_version: Mapped[int] = mapped_column(BigInteger)
    constraint_revision: Mapped[int] = mapped_column(BigInteger)
    quote: Mapped[dict[str, object]] = mapped_column(JSONB)
    quote_hash: Mapped[str]
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    budget_override_approved: Mapped[bool] = mapped_column(server_default=text("false"))
    high_value_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["confirmation_id", "user_id"],
            ["checkout_confirmations.id", "checkout_confirmations.user_id"],
        ),
        CheckConstraint(VALID_STATUS, name="status"),
        CheckConstraint("total_paise > 0 AND eta_minutes > 0", name="total_eta"),
        CheckConstraint("jsonb_typeof(delivery_address) = 'object'", name="address"),
        CheckConstraint("speed_factor BETWEEN 1 AND 3600", name="speed"),
        CheckConstraint(
            "placed_at < accepted_due_at AND accepted_due_at < preparing_due_at "
            "AND preparing_due_at < dispatch_due_at AND dispatch_due_at <= delivered_due_at",
            name="schedule",
        ),
        Index("ix_orders_owner_history", "user_id", "placed_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    confirmation_id: Mapped[UUID] = mapped_column(unique=True)
    restaurant_id: Mapped[str] = mapped_column(Text)
    restaurant_name: Mapped[str] = mapped_column(Text)
    delivery_address: Mapped[dict[str, object]] = mapped_column(JSONB)
    total_paise: Mapped[int] = mapped_column(BigInteger)
    eta_minutes: Mapped[int]
    status: Mapped[str]
    speed_factor: Mapped[int]
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    preparing_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    dispatch_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delivered_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint(f"quantity BETWEEN 1 AND {MAX_LINE_QUANTITY}", name="quantity"),
        CheckConstraint("unit_price_paise > 0", name="price"),
        CheckConstraint("prep_minutes BETWEEN 1 AND 1440", name="prep"),
        CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="veg_type"),
        CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name="jain_veg"),
        CheckConstraint(ALLERGEN_CHECK, name="allergens"),
    )

    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    quantity: Mapped[int]
    unit_price_paise: Mapped[int] = mapped_column(BigInteger)
    prep_minutes: Mapped[int]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text))


class OrderEvent(Base):
    __tablename__ = "order_events"
    __table_args__ = (CheckConstraint(VALID_STATUS, name="status"),)

    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    status: Mapped[str] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
