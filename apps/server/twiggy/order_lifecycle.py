from datetime import UTC, datetime, timedelta
from math import ceil
from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from twiggy.errors import DomainError
from twiggy.order_clock import Clock, database_now
from twiggy.order_models import Order, OrderEvent, OrderItem, OrderStatus
from twiggy.order_schemas import DeliveryAddress, OrderFilters, OrderLine, OrderView, Transition
from twiggy.schemas import Page
from twiggy.values import Allergen, VegType

STATUS_RANK = {status: rank for rank, status in enumerate(OrderStatus)}
CANCELLABLE = {OrderStatus.PLACED, OrderStatus.ACCEPTED}
TERMINAL = {OrderStatus.DELIVERED, OrderStatus.CANCELLED}


def delivered_by(now: datetime) -> ColumnElement[bool]:
    """Read the effective delivery state without materializing scheduled events."""
    return or_(
        Order.status == OrderStatus.DELIVERED,
        (Order.status != OrderStatus.CANCELLED) & (Order.delivered_due_at <= now),
    )


def simulated_delay(minutes: int, speed_factor: int) -> timedelta:
    return timedelta(microseconds=60_000_000 * minutes // speed_factor)


def deadlines(
    now: datetime, prep_minutes: int, eta_minutes: int, speed_factor: int
) -> tuple[datetime, datetime, datetime, datetime]:
    prep = simulated_delay(prep_minutes, speed_factor)
    if prep_minutes < 3:
        # Admin-edited prep times can be shorter than the canonical seed's minimum.
        accepted, preparing = prep // 3, prep * 2 // 3
    else:
        accepted, preparing = simulated_delay(1, speed_factor), simulated_delay(2, speed_factor)
    return (
        now + accepted,
        now + preparing,
        now + prep,
        now + simulated_delay(eta_minutes, speed_factor),
    )


def advance(session: Session, order: Order, now: datetime) -> None:
    """Materialize due transitions. The caller holds the order's row lock."""
    status = OrderStatus(order.status)
    if status in TERMINAL:
        return
    scheduled = (
        (OrderStatus.ACCEPTED, order.accepted_due_at),
        (OrderStatus.PREPARING, order.preparing_due_at),
        (OrderStatus.OUT_FOR_DELIVERY, order.dispatch_due_at),
        (OrderStatus.DELIVERED, order.delivered_due_at),
    )
    for next_status, at in scheduled:
        if STATUS_RANK[next_status] <= STATUS_RANK[status]:
            continue
        if at > now:
            break
        session.add(OrderEvent(order_id=order.id, status=next_status, at=at))
        order.status = next_status


def lock_order(session: Session, user_id: UUID, order_id: UUID) -> Order:
    order = session.scalar(
        select(Order)
        .where(Order.id == order_id, Order.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise DomainError(404, "NOT_FOUND", "Order not found.")
    return order


def order_view(session: Session, order: Order, now: datetime) -> OrderView:
    status = OrderStatus(order.status)
    remaining_minutes = (
        0
        if status in TERMINAL
        else min(
            order.eta_minutes,
            max(0, ceil((order.delivered_due_at - now).total_seconds() * order.speed_factor / 60)),
        )
    )
    items = session.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.dish_id)
    )
    events = session.scalars(select(OrderEvent).where(OrderEvent.order_id == order.id)).all()
    return OrderView(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        delivery_address=DeliveryAddress.model_validate(order.delivery_address),
        status=status,
        items=[
            OrderLine(
                dish_id=item.dish_id,
                name=item.name,
                quantity=item.quantity,
                unit_price_paise=item.unit_price_paise,
                line_total_paise=item.unit_price_paise * item.quantity,
                prep_minutes=item.prep_minutes,
                veg_type=VegType(item.veg_type),
                jain_friendly=item.jain_friendly,
                allergens=[Allergen(label) for label in item.allergens],
            )
            for item in items
        ],
        total_paise=order.total_paise,
        eta_minutes=order.eta_minutes,
        remaining_minutes=remaining_minutes,
        created_at=order.placed_at.astimezone(UTC),
        events=[
            Transition(status=OrderStatus(event.status), at=event.at.astimezone(UTC))
            for event in sorted(events, key=lambda event: STATUS_RANK[OrderStatus(event.status)])
        ],
        cancellable=status in CANCELLABLE and now < order.preparing_due_at,
    )


def track_order(
    session: Session,
    user_id: UUID,
    order_id: UUID,
    *,
    clock: Clock = database_now,
) -> OrderView:
    order = lock_order(session, user_id, order_id)
    now = clock(session)
    advance(session, order, now)
    return order_view(session, order, now)


def cancel_order(
    session: Session,
    user_id: UUID,
    order_id: UUID,
    *,
    clock: Clock = database_now,
) -> OrderView:
    order = lock_order(session, user_id, order_id)
    now = clock(session)
    if order.status == OrderStatus.CANCELLED:
        return order_view(session, order, now)
    if order.status not in CANCELLABLE or now >= order.preparing_due_at:
        raise DomainError(
            409, "ORDER_NOT_CANCELLABLE", "Orders can be cancelled before preparation."
        )
    advance(session, order, now)
    last_at = order.accepted_due_at if order.status == OrderStatus.ACCEPTED else order.placed_at
    session.add(OrderEvent(order_id=order.id, status=OrderStatus.CANCELLED, at=max(last_at, now)))
    order.status = OrderStatus.CANCELLED
    return order_view(session, order, now)


def list_orders(
    session: Session,
    user_id: UUID,
    filters: OrderFilters,
    *,
    clock: Clock = database_now,
) -> Page[OrderView]:
    orders = session.scalars(
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.placed_at.desc(), Order.id.desc())
        .offset(filters.offset)
        .limit(filters.limit)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    now = clock(session)
    items = []
    for order in orders:
        advance(session, order, now)
        items.append(order_view(session, order, now))
    total = session.scalar(select(func.count()).select_from(Order).where(Order.user_id == user_id))
    assert total is not None
    return Page[OrderView](
        items=items,
        total_count=total,
        offset=filters.offset,
        limit=filters.limit,
        has_more=filters.offset + len(items) < total,
    )
