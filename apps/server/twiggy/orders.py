from uuid import UUID

from sqlalchemy.orm import Session

from twiggy.cart import persist
from twiggy.checkout import LockedQuote, apply_consent, lock_quote, require_consent
from twiggy.order_clock import Clock, database_now
from twiggy.order_lifecycle import deadlines, order_view
from twiggy.order_models import Order, OrderEvent, OrderItem, OrderStatus
from twiggy.order_schemas import ConsentResult, OrderView


def place_order(
    session: Session,
    user_id: UUID,
    confirmation_id: str,
    *,
    speed_factor: int = 60,
    clock: Clock = database_now,
) -> OrderView:
    locked = lock_quote(session, user_id, confirmation_id, clock)
    return place_locked_order(session, user_id, locked, speed_factor)


def place_mcp_order(
    session: Session,
    user_id: UUID,
    confirmation_id: str,
    *,
    approve_budget_override: bool,
    approve_high_value: bool,
    speed_factor: int,
    clock: Clock,
) -> OrderView | ConsentResult:
    locked = lock_quote(session, user_id, confirmation_id, clock, channel="mcp")
    consent = apply_consent(
        locked,
        approve=True,
        approve_budget_override=approve_budget_override,
        approve_high_value=approve_high_value,
    )
    if consent.state == "high_value_required":
        return consent
    return place_locked_order(session, user_id, locked, speed_factor)


def place_locked_order(
    session: Session, user_id: UUID, locked: LockedQuote, speed_factor: int
) -> OrderView:
    require_consent(locked)
    quote, now = locked.quote, locked.now
    accepted, preparing, dispatch, delivered = deadlines(
        now, quote.prep_minutes, quote.eta_minutes, speed_factor
    )
    order = Order(
        user_id=user_id,
        confirmation_id=locked.confirmation.id,
        restaurant_id=quote.restaurant_id,
        restaurant_name=quote.restaurant_name,
        delivery_address=quote.delivery_address.model_dump(mode="json"),
        total_paise=quote.total_paise,
        eta_minutes=quote.eta_minutes,
        status=OrderStatus.PLACED,
        speed_factor=speed_factor,
        placed_at=now,
        accepted_due_at=accepted,
        preparing_due_at=preparing,
        dispatch_due_at=dispatch,
        delivered_due_at=delivered,
    )
    session.add(order)
    session.flush()
    session.add_all(
        [
            OrderItem(
                order_id=order.id,
                dish_id=item.dish_id,
                name=item.name,
                quantity=item.quantity,
                unit_price_paise=item.unit_price_paise,
                prep_minutes=item.prep_minutes,
                veg_type=item.veg_type,
                jain_friendly=item.jain_friendly,
                allergens=item.allergens,
            )
            for item in quote.items
        ]
    )
    session.add(OrderEvent(order_id=order.id, status=OrderStatus.PLACED, at=now))
    locked.confirmation.consumed_at = now

    locked.basket.lines.clear()
    persist(session, locked.basket, reset=True)
    return order_view(session, order, now)
