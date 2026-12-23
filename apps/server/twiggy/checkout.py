import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from twiggy.basket import Basket, assess, lock_basket_owner, read_basket
from twiggy.errors import DomainError
from twiggy.identity import token_hash, unauthenticated
from twiggy.models import Cart, Profile, User
from twiggy.order_clock import Clock, database_now
from twiggy.order_models import CheckoutConfirmation
from twiggy.order_schemas import (
    ConsentInput,
    ConsentResult,
    DeliveryAddress,
    OrderLine,
    Preview,
    Quote,
)
from twiggy.schemas import ActiveConstraints
from twiggy.values import HIGH_VALUE_PAISE, Allergen, City, CoordinateSource, Diet, VegType

type CheckoutChannel = Literal["rest", "mcp"]
CONFIRMATION_PREFIX = {"rest": "tg_confirm_", "mcp": "tg_mcp_confirm_"}


def lock_checkout_owner(session: Session, user_id: UUID) -> tuple[Profile, Cart]:
    user = session.scalar(
        select(User.id)
        .where(User.id == user_id, User.disabled_at.is_(None))
        .with_for_update(read=True)
    )
    if user is None:
        raise unauthenticated()
    return lock_basket_owner(session, user_id, write=True)


def build_quote(basket: Basket) -> Quote:
    if not basket.lines:
        raise DomainError(409, "CART_EMPTY", "Add an item to the cart before requesting a quote.")
    profile, cart, restaurant = basket.profile, basket.cart, basket.restaurant
    constraints = ActiveConstraints.model_validate(cart.active_constraints)
    assessment = assess(profile, restaurant, basket.lines, constraints)
    assessment.require_valid()
    assert restaurant is not None and assessment.eta_minutes is not None
    items = [
        OrderLine(
            dish_id=line.dish.id,
            name=line.dish.name,
            quantity=line.quantity,
            unit_price_paise=line.dish.price_paise,
            line_total_paise=line.dish.price_paise * line.quantity,
            prep_minutes=line.dish.prep_minutes,
            veg_type=VegType(line.dish.veg_type),
            jain_friendly=line.dish.jain_friendly,
            allergens=sorted(Allergen(label) for label in line.dish.allergens),
        )
        for _, line in sorted(basket.lines.items())
    ]
    return Quote(
        cart_id=cart.id,
        cart_version=cart.version,
        profile_version=profile.version,
        constraint_revision=cart.constraint_revision,
        active_constraints=constraints,
        profile_diet=Diet(profile.diet),
        profile_allergens=sorted(Allergen(label) for label in profile.allergens),
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        delivery_address=DeliveryAddress(
            address_text=profile.address_text,
            city=City(profile.city),
            lat=profile.lat,
            lng=profile.lng,
            coordinate_source=CoordinateSource(profile.coordinate_source),
        ),
        items=items,
        total_paise=assessment.total_paise,
        prep_minutes=max(item.prep_minutes for item in items),
        travel_minutes=assessment.travel_minutes,
        eta_minutes=assessment.eta_minutes,
        default_budget_paise=profile.default_budget_paise,
        checks=assessment.checks,
        requires_budget_override=assessment.total_paise > profile.default_budget_paise,
        requires_high_value_confirmation=assessment.total_paise > HIGH_VALUE_PAISE,
    )


def quote_hash(snapshot: dict[str, object]) -> str:
    # ensure_ascii gives a stable ASCII representation for the same normalized quote.
    return token_hash(
        json.dumps(snapshot, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    )


def preview_order(
    session: Session,
    user_id: UUID,
    expected_version: int | None = None,
    *,
    ttl_seconds: int = 300,
    clock: Clock = database_now,
    channel: CheckoutChannel = "rest",
) -> Preview:
    profile, cart = lock_checkout_owner(session, user_id)
    if expected_version is not None and expected_version != cart.version:
        raise DomainError(
            409,
            "CART_VERSION_CONFLICT",
            "Refresh your cart before previewing.",
            {"current_version": str(cart.version)},
        )
    # Lock prior confirmations before locking catalogue rows, as in approval and placement.
    previous = (
        select(CheckoutConfirmation.id)
        .where(
            CheckoutConfirmation.cart_id == cart.id,
            CheckoutConfirmation.consumed_at.is_(None),
            CheckoutConfirmation.invalidated_at.is_(None),
        )
        .with_for_update()
    )
    prior_id = session.scalar(previous)
    quote = build_quote(read_basket(session, profile, cart, lock_catalogue=True))
    now = clock(session)
    expires = now + timedelta(seconds=ttl_seconds)
    if prior_id is not None:
        session.execute(
            update(CheckoutConfirmation)
            .where(CheckoutConfirmation.id == prior_id)
            .values(invalidated_at=now)
        )
    confirmation_id = CONFIRMATION_PREFIX[channel] + secrets.token_urlsafe(32)
    snapshot = quote.model_dump(mode="json")
    session.add(
        CheckoutConfirmation(
            user_id=user_id,
            cart_id=cart.id,
            token_hash=token_hash(confirmation_id),
            cart_version=cart.version,
            profile_version=profile.version,
            constraint_revision=cart.constraint_revision,
            quote=snapshot,
            quote_hash=quote_hash(snapshot),
            issued_at=now,
            expires_at=expires,
        )
    )
    session.flush()
    return Preview(**quote.model_dump(), confirmation_id=confirmation_id, expires_at=expires)


@dataclass(frozen=True)
class LockedQuote:
    confirmation: CheckoutConfirmation
    basket: Basket
    quote: Quote
    now: datetime


def invalid_confirmation() -> DomainError:
    return DomainError(
        409, "CONFIRMATION_INVALID", "The confirmation is invalid. Request a new preview."
    )


def stale_confirmation() -> DomainError:
    return DomainError(
        409, "CONFIRMATION_STALE", "Checkout details changed. Request a new preview."
    )


def lock_quote(
    session: Session,
    user_id: UUID,
    confirmation_id: str,
    clock: Clock,
    *,
    channel: CheckoutChannel = "rest",
) -> LockedQuote:
    prefix = CONFIRMATION_PREFIX[channel]
    if not confirmation_id.startswith(prefix) or not re.fullmatch(
        r"[A-Za-z0-9_-]{43}", confirmation_id[len(prefix) :]
    ):
        raise invalid_confirmation()
    profile, cart = lock_checkout_owner(session, user_id)
    confirmation = session.scalar(
        select(CheckoutConfirmation)
        .where(
            CheckoutConfirmation.user_id == user_id,
            CheckoutConfirmation.token_hash == token_hash(confirmation_id),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if confirmation is None:
        raise invalid_confirmation()
    if confirmation.consumed_at is not None:
        raise DomainError(
            409, "CONFIRMATION_USED", "This confirmation has already placed an order."
        )
    if (
        confirmation.invalidated_at is not None
        or confirmation.cart_id != cart.id
        or confirmation.cart_version != cart.version
        or confirmation.profile_version != profile.version
        or confirmation.constraint_revision != cart.constraint_revision
    ):
        raise stale_confirmation()
    basket = read_basket(session, profile, cart, lock_catalogue=True)
    now = clock(session)
    if now >= confirmation.expires_at:
        raise DomainError(409, "CONFIRMATION_EXPIRED", "This quote expired. Request a new preview.")
    if now < (
        confirmation.high_value_approved_at or confirmation.approved_at or confirmation.issued_at
    ):
        raise invalid_confirmation()
    quote = build_quote(basket)
    if quote_hash(quote.model_dump(mode="json")) != confirmation.quote_hash:
        raise stale_confirmation()
    return LockedQuote(confirmation, basket, quote, now)


def record_consent(
    session: Session,
    user_id: UUID,
    consent: ConsentInput,
    *,
    clock: Clock = database_now,
) -> ConsentResult:
    locked = lock_quote(session, user_id, consent.confirmation_id, clock)
    return apply_consent(
        locked,
        approve=consent.approve,
        approve_budget_override=consent.approve_budget_override,
        approve_high_value=consent.approve_high_value,
    )


def apply_consent(
    locked: LockedQuote,
    *,
    approve: bool,
    approve_budget_override: bool,
    approve_high_value: bool,
) -> ConsentResult:
    confirmation, quote = locked.confirmation, locked.quote
    if not approve:
        raise DomainError(
            409, "CONFIRMATION_APPROVAL_REQUIRED", "Explicitly approve the displayed quote."
        )
    if approve_high_value:
        if not quote.requires_high_value_confirmation:
            raise DomainError(
                422, "VALIDATION_ERROR", "This quote has no high-value approval step."
            )
        if confirmation.approved_at is None:
            raise high_value_required()
    if confirmation.approved_at is None:
        if quote.requires_budget_override and not approve_budget_override:
            raise budget_override_required()
        confirmation.approved_at = locked.now
        confirmation.budget_override_approved = quote.requires_budget_override
    elif approve_high_value and confirmation.high_value_approved_at is None:
        confirmation.high_value_approved_at = locked.now
    waiting = quote.requires_high_value_confirmation and confirmation.high_value_approved_at is None
    return ConsentResult(
        state="high_value_required" if waiting else "approved",
        code="HIGH_VALUE_APPROVAL_REQUIRED" if waiting else None,
        total_paise=quote.total_paise,
        expires_at=confirmation.expires_at.astimezone(UTC),
    )


def high_value_required() -> DomainError:
    return DomainError(
        409,
        "HIGH_VALUE_APPROVAL_REQUIRED",
        "Record the separate high-value approval for this quote.",
    )


def budget_override_required() -> DomainError:
    return DomainError(
        409,
        "BUDGET_APPROVAL_REQUIRED",
        "Explicitly authorize the displayed default-budget overage.",
    )


def require_consent(locked: LockedQuote) -> None:
    confirmation, quote = locked.confirmation, locked.quote
    if confirmation.approved_at is None:
        raise DomainError(
            409, "CONFIRMATION_APPROVAL_REQUIRED", "Approve the displayed quote before placement."
        )
    if quote.requires_budget_override and not confirmation.budget_override_approved:
        raise budget_override_required()
    if quote.requires_high_value_confirmation and confirmation.high_value_approved_at is None:
        raise high_value_required()
