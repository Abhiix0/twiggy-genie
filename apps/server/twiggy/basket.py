from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.catalogue.eta import distance_km, travel_minutes
from twiggy.errors import DomainError
from twiggy.models import Cart, CartItem, Dish, Profile, Restaurant
from twiggy.safety import allergen_conflict, diet_allows, strictest_diet
from twiggy.schemas import ActiveConstraints, ConstraintCheck, DishView
from twiggy.values import (
    MAX_CART_QUANTITY,
    MAX_LINE_QUANTITY,
    Allergen,
    Diet,
    VegType,
)


@dataclass(frozen=True)
class BasketLine:
    dish: Dish
    quantity: int


@dataclass
class Basket:
    profile: Profile
    cart: Cart
    restaurant: Restaurant | None
    lines: dict[str, BasketLine]


def load_profile(session: Session, user_id: UUID) -> Profile:
    profile = session.get(Profile, user_id)
    if profile is None:
        raise DomainError(409, "PROFILE_REQUIRED", "Set up your profile before using commerce.")
    return profile


def lock_basket_owner(
    session: Session, user_id: UUID, *, write: bool, profile: Profile | None = None
) -> tuple[Profile, Cart]:
    if profile is None:
        profile = session.scalar(
            select(Profile)
            .where(Profile.user_id == user_id)
            .with_for_update(read=not write)
            .execution_options(populate_existing=True)
        )
        if profile is None:
            raise DomainError(409, "PROFILE_REQUIRED", "Set up your profile before using commerce.")
    cart = session.scalar(
        select(Cart)
        .where(Cart.user_id == user_id)
        .with_for_update(read=not write)
        .execution_options(populate_existing=True)
    )
    if cart is None:
        raise DomainError(503, "SERVICE_UNAVAILABLE", "Cart is temporarily unavailable.")
    return profile, cart


def read_basket(
    session: Session, profile: Profile, cart: Cart, *, lock_catalogue: bool = False
) -> Basket:
    restaurant = None
    if cart.restaurant_id is not None:
        query = select(Restaurant).where(Restaurant.id == cart.restaurant_id)
        if lock_catalogue:
            query = query.with_for_update(read=True).execution_options(populate_existing=True)
        restaurant = session.scalar(query)
    dish_query = (
        select(Dish, CartItem.quantity)
        .join(CartItem, CartItem.dish_id == Dish.id)
        .where(CartItem.cart_id == cart.id)
        .order_by(Dish.id)
    )
    if lock_catalogue:
        dish_query = dish_query.with_for_update(read=True, of=Dish).execution_options(
            populate_existing=True
        )
    lines = {dish.id: BasketLine(dish, quantity) for dish, quantity in session.execute(dish_query)}
    return Basket(profile, cart, restaurant, lines)


def load_basket(
    session: Session, user_id: UUID, *, write: bool, profile: Profile | None = None
) -> Basket:
    return read_basket(session, *lock_basket_owner(session, user_id, write=write, profile=profile))


def restaurant_distance(profile: Profile, restaurant: Restaurant) -> float:
    return distance_km(profile.lat, profile.lng, restaurant.lat, restaurant.lng)


def dish_view(dish: Dish, travel: int, *, available: bool, constraint_match: bool) -> DishView:
    return DishView(
        dish_id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=VegType(dish.veg_type),
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=[Allergen(label) for label in dish.allergens],
        price_paise=dish.price_paise,
        prep_minutes=dish.prep_minutes,
        eta_minutes=dish.prep_minutes + travel,
        rating=dish.rating,
        available=available,
        constraint_match=constraint_match,
    )


@dataclass
class Assessment:
    total_paise: int
    travel_minutes: int
    eta_minutes: int | None
    checks: list[ConstraintCheck]
    conflicting_allergens: tuple[str, ...] = ()

    def require_valid(self) -> None:
        failure = next((check for check in self.checks if not check.passed), None)
        if failure:
            details = (
                {"allergens": ",".join(self.conflicting_allergens)}
                if failure.code == "ALLERGEN_CONFLICT" and self.conflicting_allergens
                else {}
            )
            raise DomainError(409, failure.code, failure.message, details)


def check(code: str, passed: bool, message: str) -> ConstraintCheck:
    return ConstraintCheck(code=code, passed=passed, message="Satisfied." if passed else message)


def assess(
    profile: Profile,
    restaurant: Restaurant | None,
    lines: dict[str, BasketLine],
    constraints: ActiveConstraints,
) -> Assessment:
    total = sum(line.dish.price_paise * line.quantity for line in lines.values())
    travel = travel_minutes(restaurant_distance(profile, restaurant)) if restaurant else 0
    eta = max((line.dish.prep_minutes + travel for line in lines.values()), default=None)
    diet = strictest_diet(Diet(profile.diet), constraints.diet)
    allergens = set(profile.allergens) | set(constraints.exclude_allergens)
    checks = [
        check(
            code="CITY_MISMATCH",
            passed=not restaurant or profile.city == restaurant.city,
            message="The restaurant is outside your delivery city.",
        ),
        check(
            code="RESTAURANT_CLOSED",
            passed=not restaurant or restaurant.is_open,
            message="This restaurant is closed. Remove its items or clear your cart.",
        ),
        check(
            code="CART_RESTAURANT_CONFLICT",
            passed=all(
                restaurant is not None and line.dish.restaurant_id == restaurant.id
                for line in lines.values()
            ),
            message="Clear your cart before choosing a different restaurant.",
        ),
        check(
            code="QUANTITY_LIMIT",
            passed=all(1 <= line.quantity <= MAX_LINE_QUANTITY for line in lines.values())
            and sum(line.quantity for line in lines.values()) <= MAX_CART_QUANTITY,
            message=f"Choose up to {MAX_LINE_QUANTITY} per dish and {MAX_CART_QUANTITY} per cart.",
        ),
        check(
            code="DIET_VIOLATION",
            passed=all(
                diet_allows(diet, line.dish.veg_type, line.dish.jain_friendly)
                for line in lines.values()
            ),
            message="A dish conflicts with the active dietary restrictions.",
        ),
        check(
            code="ALLERGEN_CONFLICT",
            passed=all(
                not allergen_conflict(line.dish.allergens, allergens) for line in lines.values()
            ),
            message="A dish lists an allergen excluded by your active restrictions.",
        ),
        check(
            code="REQUEST_BUDGET_EXCEEDED",
            passed=constraints.max_total_paise is None or total <= constraints.max_total_paise,
            message="The total exceeds your active request budget.",
        ),
        check(
            code="ETA_EXCEEDED",
            passed=constraints.max_eta_minutes is None
            or eta is None
            or eta <= constraints.max_eta_minutes,
            message="The estimated delivery time exceeds your active limit.",
        ),
    ]
    if (unit_cap := constraints.max_unit_price_paise) is not None:
        checks.append(
            check(
                code="UNIT_PRICE_EXCEEDED",
                passed=all(line.dish.price_paise <= unit_cap for line in lines.values()),
                message="A dish exceeds your maximum price per item.",
            )
        )
    conflicts = allergens.intersection(
        label for line in lines.values() for label in line.dish.allergens
    )
    return Assessment(total, travel, eta, checks, tuple(sorted(conflicts & set(Allergen))))
