from collections import Counter
from datetime import datetime, timedelta, timezone, tzinfo
from enum import StrEnum
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.basket import load_basket
from twiggy.catalogue.discovery import Matches, collect_matches, validate_city
from twiggy.models import Dish, Restaurant
from twiggy.order_clock import Clock
from twiggy.order_lifecycle import delivered_by
from twiggy.order_models import Order, OrderItem
from twiggy.schemas import ActiveConstraints, CatalogueFilters, DishView, Quantity, Rupees
from twiggy.values import PAISE_PER_RUPEE

DELIVERY_TIMEZONE: tzinfo
try:
    DELIVERY_TIMEZONE = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    # All supported cities use present-day Indian Standard Time, also on Windows.
    DELIVERY_TIMEZONE = timezone(timedelta(hours=5, minutes=30), "Asia/Kolkata")


class MealPeriod(StrEnum):
    BREAKFAST = "breakfast"
    LUNCH = "lunch"
    EVENING = "evening"
    DINNER = "dinner"
    LATE_NIGHT = "late_night"


MEAL_WORDS: dict[MealPeriod, tuple[str, ...]] = {
    MealPeriod.BREAKFAST: ("idli", "dosa", "upma", "poha", "paratha"),
    MealPeriod.LUNCH: ("rice", "biryani", "thali", "curry", "dal"),
    MealPeriod.EVENING: ("chaat", "bhel", "puri", "dabeli", "roll", "brownie"),
    MealPeriod.DINNER: ("biryani", "curry", "paneer", "rice", "chettinad", "dal"),
    MealPeriod.LATE_NIGHT: ("idli", "dosa", "roll", "wrap", "soup"),
}


class PickFilters(CatalogueFilters):
    period: MealPeriod | None = None
    max_price: Rupees | None = None
    max_total: Rupees | None = None
    dish_query: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
        | None
    ) = None
    portions: Quantity = 1
    limit: int = Field(6, strict=True, ge=1, le=6)
    offset: int = Field(0, strict=True, ge=0, le=100_000)


class MealPick(DishView):
    restaurant_name: str
    previous_orders: int


class MealPicks(BaseModel):
    period: MealPeriod
    items: list[MealPick]
    favourites: list[MealPick]
    matched_period: bool
    usual_id: str | None


def meal_period(now: datetime) -> MealPeriod:
    hour = now.astimezone(DELIVERY_TIMEZONE).hour
    if 5 <= hour < 11:
        return MealPeriod.BREAKFAST
    if 11 <= hour < 15:
        return MealPeriod.LUNCH
    if 15 <= hour < 18:
        return MealPeriod.EVENING
    if 18 <= hour < 22:
        return MealPeriod.DINNER
    return MealPeriod.LATE_NIGHT


def delivered_preferences(session: Session, user_id: UUID, now: datetime) -> Counter[str]:
    recent = (
        select(Order.id)
        .where(Order.user_id == user_id, delivered_by(now))
        .order_by(Order.placed_at.desc(), Order.id.desc())
        .limit(24)
    )
    return Counter(session.scalars(select(OrderItem.dish_id).where(OrderItem.order_id.in_(recent))))


def recommend(session: Session, user_id: UUID, filters: PickFilters, *, clock: Clock) -> MealPicks:
    basket = load_basket(session, user_id, write=False)
    validate_city(basket.profile, filters)
    now = clock(session)
    period = filters.period or meal_period(now)
    active = ActiveConstraints.model_validate(basket.cart.active_constraints)
    cap = (
        min(
            value
            for value in (
                basket.profile.default_budget_paise,
                active.max_total_paise,
                None if filters.max_total is None else filters.max_total * PAISE_PER_RUPEE,
            )
            if value is not None
        )
        // filters.portions
    )
    candidates = session.execute(
        select(Restaurant, Dish)
        .join(Dish, Dish.restaurant_id == Restaurant.id)
        .where(
            Restaurant.city == basket.profile.city,
            Restaurant.is_open.is_(True),
            Dish.price_paise <= cap,
        )
    )
    groups: dict[str, Matches] = {}
    collect_matches(
        basket.profile,
        active,
        filters,
        ((restaurant, dish) for restaurant, dish in candidates),
        groups,
    )
    frequency = delivered_preferences(session, user_id, now)
    preferred = frequency.most_common(2)
    usual = (
        preferred[0][0]
        if preferred and (len(preferred) == 1 or preferred[0][1] > preferred[1][1])
        else None
    )

    def relevant(dish: DishView) -> bool:
        return any(word in dish.name.casefold() for word in MEAL_WORDS[period])

    query = filters.dish_query.casefold() if filters.dish_query else None
    dishes = [
        (dish, group.restaurant.name)
        for group in groups.values()
        for dish in group.dishes
        if query is None or query in dish.name.casefold() or query == dish.dish_id.casefold()
    ]
    ranked = sorted(
        dishes,
        key=lambda pair: (
            not relevant(pair[0]),
            -frequency[pair[0].dish_id],
            pair[0].eta_minutes if period is MealPeriod.LATE_NIGHT else -pair[0].rating,
            pair[0].price_paise,
            pair[0].dish_id,
        ),
    )
    favourites = sorted(
        (pair for pair in dishes if frequency[pair[0].dish_id]),
        key=lambda pair: (-frequency[pair[0].dish_id], -pair[0].rating, pair[0].dish_id),
    )[:4]
    distinct = []
    seen_names: set[str] = set()
    for pair in ranked:
        name = pair[0].name.split(" (")[0].casefold()
        if name in seen_names:
            continue
        seen_names.add(name)
        distinct.append(pair)
    picks = distinct[filters.offset : filters.offset + filters.limit]

    def project(pair: tuple[DishView, str]) -> MealPick:
        dish, restaurant = pair
        return MealPick(
            **dish.model_dump(), restaurant_name=restaurant, previous_orders=frequency[dish.dish_id]
        )

    return MealPicks(
        period=period,
        items=[project(pair) for pair in picks],
        favourites=[project(pair) for pair in favourites],
        matched_period=bool(picks and relevant(picks[0][0])),
        usual_id=usual if any(dish.dish_id == usual for dish, _ in favourites) else None,
    )
