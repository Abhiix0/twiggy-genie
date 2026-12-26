from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, insert
from sqlalchemy.orm import Session

from twiggy.basket import Basket, BasketLine, assess, dish_view, load_basket
from twiggy.errors import DomainError
from twiggy.models import CartItem, Dish, Restaurant
from twiggy.safety import allergen_conflict, diet_allows, strictest_diet
from twiggy.schemas import (
    ActiveConstraints,
    AddItem,
    CartConstraints,
    CartLine,
    CartView,
    ReplaceItem,
    SetItem,
)
from twiggy.values import HIGH_VALUE_PAISE, PAISE_PER_RUPEE, Diet


def snapshot(basket: Basket) -> CartView:
    cart, profile, restaurant = basket.cart, basket.profile, basket.restaurant
    constraints = ActiveConstraints.model_validate(cart.active_constraints)
    result = assess(profile, restaurant, basket.lines, constraints)
    available = restaurant is not None and restaurant.is_open and restaurant.city == profile.city
    diet = strictest_diet(Diet(profile.diet), constraints.diet)
    excluded = set(profile.allergens) | set(constraints.exclude_allergens)
    request_budget = constraints.max_total_paise
    budget = profile.default_budget_paise if request_budget is None else request_budget
    return CartView(
        cart_id=cart.id,
        version=cart.version,
        constraint_revision=cart.constraint_revision,
        restaurant_id=cart.restaurant_id,
        items=[
            CartLine(
                dish=dish_view(
                    line.dish,
                    result.travel_minutes,
                    available=available,
                    constraint_match=diet_allows(diet, line.dish.veg_type, line.dish.jain_friendly)
                    and not allergen_conflict(line.dish.allergens, excluded)
                    and (
                        constraints.max_unit_price_paise is None
                        or line.dish.price_paise <= constraints.max_unit_price_paise
                    ),
                ),
                quantity=line.quantity,
                line_total_paise=line.quantity * line.dish.price_paise,
            )
            for _, line in sorted(basket.lines.items())
        ],
        total_paise=result.total_paise,
        default_budget_paise=profile.default_budget_paise,
        request_budget_paise=request_budget,
        budget_remaining_paise=budget - result.total_paise,
        eta_minutes=result.eta_minutes,
        checks=result.checks,
        active_constraints=constraints,
        requires_budget_override=result.total_paise > profile.default_budget_paise,
        requires_high_value_confirmation=result.total_paise > HIGH_VALUE_PAISE,
    )


def view_cart(session: Session, user_id: UUID) -> CartView:
    return snapshot(load_basket(session, user_id, write=False))


def prepare(session: Session, user_id: UUID, expected_version: int | None) -> Basket:
    basket = load_basket(session, user_id, write=True)
    if expected_version is not None and expected_version != basket.cart.version:
        raise DomainError(
            409,
            "CART_VERSION_CONFLICT",
            "Refresh your cart before retrying.",
            {"current_version": str(basket.cart.version)},
        )
    return basket


def tighten(saved: ActiveConstraints, request: CartConstraints) -> ActiveConstraints:
    request_paise = request.max_total * PAISE_PER_RUPEE if request.max_total is not None else None
    unit_paise = (
        request.max_unit_price * PAISE_PER_RUPEE if request.max_unit_price is not None else None
    )
    return ActiveConstraints(
        max_total_paise=min(
            (v for v in (saved.max_total_paise, request_paise) if v is not None), default=None
        ),
        max_unit_price_paise=min(
            (v for v in (saved.max_unit_price_paise, unit_paise) if v is not None), default=None
        ),
        max_eta_minutes=min(
            (v for v in (saved.max_eta_minutes, request.max_eta_minutes) if v is not None),
            default=None,
        ),
        diet=strictest_diet(saved.diet, request.diet),
        exclude_allergens=sorted(set(saved.exclude_allergens) | set(request.exclude_allergens)),
    )


def persist(
    session: Session, basket: Basket, request: CartConstraints | None = None, *, reset: bool = False
) -> CartView:
    cart = basket.cart
    saved = ActiveConstraints.model_validate(cart.active_constraints)
    constraints = ActiveConstraints() if reset else tighten(saved, request or CartConstraints())
    if not basket.lines:
        basket.restaurant = None
    assess(basket.profile, basket.restaurant, basket.lines, constraints).require_valid()

    # The composite foreign keys require clearing old lines before changing the parent.
    session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = basket.restaurant.id if basket.restaurant else None
    if constraints != saved:
        cart.active_constraints = constraints.model_dump(mode="json", exclude_none=True)
        cart.constraint_revision += 1
    cart.version += 1
    cart.updated_at = datetime.now(UTC)
    session.flush()
    if basket.lines:
        session.execute(
            insert(CartItem),
            [
                {
                    "cart_id": cart.id,
                    "dish_id": line.dish.id,
                    "restaurant_id": line.dish.restaurant_id,
                    "quantity": line.quantity,
                }
                for line in basket.lines.values()
            ],
        )
    return snapshot(basket)


def dish_for_basket(session: Session, basket: Basket, dish_id: str) -> Dish:
    dish = session.get(Dish, dish_id)
    if dish is None:
        raise DomainError(404, "NOT_FOUND", "Dish not found.")
    if basket.restaurant is not None and basket.restaurant.id != dish.restaurant_id:
        raise DomainError(
            409,
            "CART_RESTAURANT_CONFLICT",
            "Clear your cart before choosing a different restaurant.",
        )
    if basket.restaurant is None:
        basket.restaurant = session.get(Restaurant, dish.restaurant_id)
    return dish


def existing_line(basket: Basket, dish_id: str) -> BasketLine:
    line = basket.lines.get(dish_id)
    if line is None:
        raise DomainError(404, "NOT_FOUND", "Dish is not in your cart.")
    return line


def add_item(session: Session, user_id: UUID, request: AddItem) -> CartView:
    basket = prepare(session, user_id, request.expected_version)
    dish = dish_for_basket(session, basket, request.dish_id)
    existing = basket.lines.get(dish.id)
    basket.lines[dish.id] = BasketLine(
        dish, request.quantity + (existing.quantity if existing else 0)
    )
    return persist(session, basket, request)


def set_item(session: Session, user_id: UUID, dish_id: str, request: SetItem) -> CartView:
    basket = prepare(session, user_id, request.expected_version)
    line = existing_line(basket, dish_id)
    basket.lines[dish_id] = BasketLine(line.dish, request.quantity)
    return persist(session, basket, request)


def replace_item(session: Session, user_id: UUID, request: ReplaceItem) -> CartView:
    basket = prepare(session, user_id, request.expected_version)
    old = existing_line(basket, request.old_dish_id)
    dish = dish_for_basket(session, basket, request.new_dish_id)
    del basket.lines[old.dish.id]
    remaining = basket.lines.get(dish.id)
    quantity = request.quantity if request.quantity is not None else old.quantity
    basket.lines[dish.id] = BasketLine(dish, quantity + (remaining.quantity if remaining else 0))
    return persist(session, basket, request)


def remove_item(session: Session, user_id: UUID, dish_id: str, version: int | None) -> CartView:
    basket = prepare(session, user_id, version)
    existing_line(basket, dish_id)
    del basket.lines[dish_id]
    return persist(session, basket)


def clear_cart(session: Session, user_id: UUID, version: int | None) -> CartView:
    basket = prepare(session, user_id, version)
    basket.lines.clear()
    return persist(session, basket, reset=True)
