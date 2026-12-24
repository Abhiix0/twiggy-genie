from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.basket import assess, load_basket, load_profile
from twiggy.catalogue.eta import distance_km
from twiggy.errors import DomainError
from twiggy.identity import Principal, create_profile_and_cart, demo_location
from twiggy.models import Profile, User
from twiggy.schemas import ActiveConstraints, ProfilePatch, ProfileView
from twiggy.values import CITY_CENTERS, PAISE_PER_RUPEE, City, CoordinateSource, Diet

DELIVERY_RADIUS_KM = 35


def get_profile(session: Session, user_id: UUID) -> ProfileView:
    return ProfileView.model_validate(load_profile(session, user_id))


def update_profile(session: Session, principal: Principal, change: ProfilePatch) -> ProfileView:
    if principal.kind != "human":
        raise DomainError(403, "FORBIDDEN", "Evaluator profiles have fixed preferences.")
    lookup = select(Profile).where(Profile.user_id == principal.user_id).with_for_update()
    profile = session.scalar(lookup)
    if profile is None:
        session.scalar(select(User.id).where(User.id == principal.user_id).with_for_update())
        profile = session.scalar(lookup)
    if change.expected_version is not None and (
        profile is None or change.expected_version != profile.version
    ):
        raise DomainError(409, "PROFILE_VERSION_CONFLICT", "Refresh your profile before retrying.")

    candidate = next_profile(principal.user_id, profile, change)
    if profile is None:
        create_profile_and_cart(session, candidate)
        return ProfileView.model_validate(candidate)

    basket = load_basket(session, principal.user_id, write=True, profile=profile)
    try:
        assess(
            candidate,
            basket.restaurant,
            basket.lines,
            ActiveConstraints.model_validate(basket.cart.active_constraints),
        ).require_valid()
    except DomainError as error:
        raise DomainError(
            409,
            "PROFILE_CART_CONFLICT",
            "Remove the conflicting items or clear your cart before updating the profile.",
            {"reason": error.code},
        ) from None
    profile.city = candidate.city
    profile.address_text = candidate.address_text
    profile.lat = candidate.lat
    profile.lng = candidate.lng
    profile.coordinate_source = candidate.coordinate_source
    profile.diet = candidate.diet
    profile.allergens = candidate.allergens
    profile.default_budget_paise = candidate.default_budget_paise
    profile.version += 1
    profile.updated_at = datetime.now(UTC)
    basket.cart.version += 1
    basket.cart.updated_at = profile.updated_at
    return ProfileView.model_validate(profile)


def next_profile(user_id: UUID, current: Profile | None, change: ProfilePatch) -> Profile:
    if current is None:
        if change.city is None or change.diet is None or change.coordinate_source is None:
            raise DomainError(
                422, "VALIDATION_ERROR", "Specify a city, diet, and delivery location."
            )
        city, diet, source = change.city, change.diet, change.coordinate_source
        budget_paise = 500 * PAISE_PER_RUPEE
        allergens: list[str] = []
    else:
        city = change.city or City(current.city)
        diet = change.diet or Diet(current.diet)
        source = change.coordinate_source or CoordinateSource(current.coordinate_source)
        budget_paise = current.default_budget_paise
        allergens = current.allergens
    if source == CoordinateSource.DEMO_CITY_CENTER:
        address, lat, lng = demo_location(city)
        if change.address_text is not None:
            address = change.address_text
        elif current is not None and city == current.city and change.coordinate_source is None:
            address = current.address_text
    elif change.address_text is not None and change.lat is not None and change.lng is not None:
        address, lat, lng = change.address_text, change.lat, change.lng
        if distance_km(lat, lng, *CITY_CENTERS[city]) > DELIVERY_RADIUS_KM:
            raise DomainError(
                422,
                "LOCATION_CITY_MISMATCH",
                "That location is outside the selected city's delivery area. "
                "Choose the correct city or use an approximate estimate.",
            )
    elif current is not None and city == current.city and change.coordinate_source is None:
        address, lat, lng = current.address_text, current.lat, current.lng
    else:
        raise DomainError(
            422,
            "VALIDATION_ERROR",
            "Provide a delivery address and coordinates in the selected city.",
        )
    return Profile(
        user_id=user_id,
        city=city,
        diet=diet,
        coordinate_source=source,
        address_text=address,
        lat=lat,
        lng=lng,
        version=1,
        allergens=change.allergens if change.allergens is not None else allergens,
        default_budget_paise=change.default_budget * PAISE_PER_RUPEE
        if change.default_budget is not None
        else budget_paise,
    )
