from collections.abc import Iterable
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.basket import dish_view, load_basket, restaurant_distance
from twiggy.catalogue.eta import travel_minutes
from twiggy.errors import DomainError
from twiggy.models import Dish, Profile, Restaurant
from twiggy.safety import allergen_conflict, diet_allows, strictest_diet
from twiggy.schemas import ActiveConstraints, CatalogueFilters, DishView, Menu, Page, RestaurantView
from twiggy.values import PAISE_PER_RUPEE, City, Cuisine, Diet


@dataclass
class Matches:
    restaurant: Restaurant
    distance: float
    travel: int
    dishes: list[DishView] = field(default_factory=list)

    def summary(self) -> RestaurantView:
        restaurant = self.restaurant
        return RestaurantView(
            restaurant_id=restaurant.id,
            name=restaurant.name,
            city=City(restaurant.city),
            cuisine=Cuisine(restaurant.cuisine),
            rating=restaurant.rating,
            open_hours=restaurant.open_hours,
            is_open=restaurant.is_open,
            price_band=restaurant.price_band,
            distance_km=round(self.distance, 3),
            eligible_dish_count=len(self.dishes) if restaurant.is_open else 0,
            min_price_paise=min((dish.price_paise for dish in self.dishes), default=None),
            min_eta_minutes=min((dish.eta_minutes for dish in self.dishes), default=None),
            matching_dishes=self.dishes[:3],
        )


def validate_city(profile: Profile, filters: CatalogueFilters) -> None:
    if filters.city is not None and filters.city != profile.city:
        raise DomainError(409, "CITY_MISMATCH", "Search within your profile’s delivery city.")


def exact_match(query: str, name: str, source_id: str) -> bool:
    return bool(query) and query in {name.casefold(), source_id.casefold()}


def collect_matches(
    profile: Profile,
    active: ActiveConstraints,
    filters: CatalogueFilters,
    candidates: Iterable[tuple[Restaurant, Dish]],
    groups: dict[str, Matches],
) -> None:
    query = filters.query.casefold() if filters.query else ""
    diet = strictest_diet(
        Diet(profile.diet), active.diet, filters.diet, Diet.VEG if filters.veg_only else None
    )
    excluded = (
        set(profile.allergens) | set(active.exclude_allergens) | set(filters.exclude_allergens)
    )
    eta_limit = min(
        (value for value in (active.max_eta_minutes, filters.max_eta_minutes) if value is not None),
        default=None,
    )
    requested = filters.max_price * PAISE_PER_RUPEE if filters.max_price is not None else None
    price_limit = min(
        (value for value in (active.max_unit_price_paise, requested) if value is not None),
        default=None,
    )
    for restaurant, dish in candidates:
        if (
            (filters.cuisine is not None and restaurant.cuisine != filters.cuisine)
            or (filters.min_rating is not None and restaurant.rating < filters.min_rating)
            or (filters.min_dish_rating is not None and dish.rating < filters.min_dish_rating)
            or (price_limit is not None and dish.price_paise > price_limit)
            or not filters.min_spice_level <= dish.spice_level <= filters.max_spice_level
            or not diet_allows(diet, dish.veg_type, dish.jain_friendly)
            or allergen_conflict(dish.allergens, excluded)
        ):
            continue
        if query and not (
            query in restaurant.name.casefold()
            or query in dish.name.casefold()
            or query in {restaurant.id.casefold(), dish.id.casefold()}
        ):
            continue
        match = groups.get(restaurant.id)
        if match is None:
            distance = restaurant_distance(profile, restaurant)
            match = groups[restaurant.id] = Matches(restaurant, distance, travel_minutes(distance))
        if eta_limit is None or dish.prep_minutes + match.travel <= eta_limit:
            match.dishes.append(
                dish_view(dish, match.travel, available=restaurant.is_open, constraint_match=True)
            )
    for group in groups.values():
        group.dishes.sort(
            key=lambda dish: (
                not exact_match(query, dish.name, dish.dish_id),
                -dish.rating,
                dish.eta_minutes,
                dish.price_paise,
                dish.dish_id,
            )
        )


def page[T](items: list[T], filters: CatalogueFilters) -> Page[T]:
    end = filters.offset + filters.limit
    return Page[T](
        items=items[filters.offset : end],
        total_count=len(items),
        limit=filters.limit,
        offset=filters.offset,
        has_more=end < len(items),
    )


def search_restaurants(
    session: Session, user_id: UUID, filters: CatalogueFilters
) -> Page[RestaurantView]:
    basket = load_basket(session, user_id, write=False)
    validate_city(basket.profile, filters)
    candidates = session.execute(
        select(Restaurant, Dish)
        .join(Dish, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.city == basket.profile.city, Restaurant.is_open.is_(True))
    )
    groups: dict[str, Matches] = {}
    collect_matches(
        basket.profile,
        ActiveConstraints.model_validate(basket.cart.active_constraints),
        filters,
        ((restaurant, dish) for restaurant, dish in candidates),
        groups,
    )
    query = filters.query.casefold() if filters.query else ""
    restaurants = [group.summary() for group in groups.values() if group.dishes]
    restaurants.sort(
        key=lambda item: (
            not (
                exact_match(query, item.name, item.restaurant_id)
                or any(exact_match(query, dish.name, dish.dish_id) for dish in item.matching_dishes)
            ),
            -item.rating,
            item.min_eta_minutes or 0,
            item.min_price_paise or 0,
            item.restaurant_id,
        )
    )
    return page(restaurants, filters)


def get_menu(
    session: Session, user_id: UUID, restaurant_id: str, filters: CatalogueFilters
) -> Menu:
    basket = load_basket(session, user_id, write=False)
    validate_city(basket.profile, filters)
    restaurant = session.scalar(
        select(Restaurant).where(
            Restaurant.id == restaurant_id, Restaurant.city == basket.profile.city
        )
    )
    if restaurant is None:
        raise DomainError(404, "NOT_FOUND", "Restaurant not found.")
    distance = restaurant_distance(basket.profile, restaurant)
    group = Matches(restaurant, distance, travel_minutes(distance))
    candidates = [
        (restaurant, dish)
        for dish in session.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id))
    ]
    collect_matches(
        basket.profile,
        ActiveConstraints.model_validate(basket.cart.active_constraints),
        filters,
        candidates,
        {restaurant_id: group},
    )
    return Menu(restaurant=group.summary(), menu=page(group.dishes, filters))
