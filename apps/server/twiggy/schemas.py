from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from twiggy.safety import normalize_allergens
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

# FastAPI must see the list annotation itself to collect repeated query parameters.
Allergens = Annotated[list[Allergen], BeforeValidator(normalize_allergens)]
type Rupees = Annotated[int, Field(strict=True, ge=0, le=MAX_RUPEES)]
type Paise = Annotated[int, Field(strict=True, ge=0, le=MAX_RUPEES * PAISE_PER_RUPEE)]
type Minutes = Annotated[int, Field(strict=True, ge=0, le=100_000)]
type Quantity = Annotated[int, Field(strict=True, ge=1, le=MAX_LINE_QUANTITY)]
type Version = Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]
type SourceId = Annotated[str, StringConstraints(min_length=1, max_length=16)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class EvalInput(Input):
    diet: Diet
    allergens: Allergens
    city: City
    budget: Rupees = 500


class EvalToken(BaseModel):
    token: str


class IntegrationToken(BaseModel):
    token_id: UUID
    token: str
    expires_at: datetime


class ProfilePatch(Input):
    expected_version: Version | None = None
    city: City | None = None
    address_text: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
        | None
    ) = None
    lat: Annotated[float, Field(strict=True, ge=-90, le=90, allow_inf_nan=False)] | None = None
    lng: Annotated[float, Field(strict=True, ge=-180, le=180, allow_inf_nan=False)] | None = None
    coordinate_source: CoordinateSource | None = None
    diet: Diet | None = None
    allergens: Allergens | None = None
    default_budget: Rupees | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        changed = self.model_fields_set - {"expected_version"}
        if not changed:
            raise ValueError("Supply at least one profile field")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Explicit null is not a profile value")
        location_fields = {"address_text", "lat", "lng"}
        if self.coordinate_source == CoordinateSource.USER_SUPPLIED:
            if not location_fields <= changed:
                raise ValueError("Provide address_text, lat, and lng together")
        elif self.coordinate_source == CoordinateSource.DEMO_CITY_CENTER:
            if {"lat", "lng"} & changed:
                raise ValueError("The server assigns approximate city-centre coordinates")
        elif location_fields & changed:
            raise ValueError("An address requires an explicit coordinate source")
        return self


class ProfileView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    city: City
    address_text: str
    lat: float
    lng: float
    coordinate_source: CoordinateSource
    diet: Diet
    allergens: list[Allergen]
    default_budget_paise: int
    version: int


class CartConstraints(Input):
    max_total: Rupees | None = None
    max_unit_price: Rupees | None = Field(default=None, exclude_if=lambda value: value is None)
    max_eta_minutes: Minutes | None = None
    diet: Diet | None = None
    exclude_allergens: Allergens = Field(default_factory=list)


class ActiveConstraints(Input):
    max_total_paise: Paise | None = None
    max_unit_price_paise: Paise | None = Field(default=None, exclude_if=lambda value: value is None)
    max_eta_minutes: Minutes | None = None
    diet: Diet | None = None
    exclude_allergens: Allergens = Field(default_factory=list)


class CartMutation(CartConstraints):
    expected_version: Version | None = None


class AddItem(CartMutation):
    dish_id: SourceId
    quantity: Quantity = 1


class SetItem(CartMutation):
    quantity: Quantity


class ReplaceItem(CartMutation):
    old_dish_id: SourceId
    new_dish_id: SourceId
    quantity: Quantity | None = None


class DishFilters(Input):
    query: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
        | None
    ) = None
    diet: Diet | None = None
    veg_only: bool = False
    exclude_allergens: Allergens = Field(default_factory=list)
    max_price: int | None = Field(None, ge=0, le=MAX_RUPEES)
    min_dish_rating: float | None = Field(None, ge=0, le=5, allow_inf_nan=False)
    min_spice_level: int = Field(0, ge=0, le=5)
    max_spice_level: int = Field(5, ge=0, le=5)
    max_eta_minutes: int | None = Field(None, ge=0, le=100_000)
    limit: int = Field(20, ge=1, le=50)
    offset: int = Field(0, ge=0, le=100_000)

    @model_validator(mode="after")
    def verify_spice_range(self) -> Self:
        if self.min_spice_level > self.max_spice_level:
            raise ValueError("Minimum spice cannot exceed maximum spice")
        return self


class CatalogueFilters(DishFilters):
    city: City | None = None
    cuisine: Cuisine | None = None
    min_rating: float | None = Field(None, ge=0, le=5, allow_inf_nan=False)


class DishView(BaseModel):
    dish_id: str
    restaurant_id: str
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[Allergen]
    price_paise: int
    prep_minutes: int
    eta_minutes: int
    rating: float
    available: bool
    constraint_match: bool


class RestaurantView[D: DishView = DishView](BaseModel):
    restaurant_id: str
    name: str
    city: City
    cuisine: Cuisine
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float
    eligible_dish_count: int
    min_price_paise: int | None
    min_eta_minutes: int | None
    matching_dishes: list[D]


class Page[T](BaseModel):
    items: list[T]
    total_count: int
    limit: int
    offset: int
    has_more: bool


class Menu(BaseModel):
    restaurant: RestaurantView
    menu: Page[DishView]


class CartLine[D: DishView = DishView](BaseModel):
    dish: D
    quantity: int
    line_total_paise: int


class ConstraintCheck(BaseModel):
    code: str
    passed: bool
    message: str


class CartView[D: DishView = DishView](BaseModel):
    cart_id: UUID
    version: int
    constraint_revision: int
    restaurant_id: str | None
    items: list[CartLine[D]]
    total_paise: int
    default_budget_paise: int
    request_budget_paise: int | None
    budget_remaining_paise: int
    eta_minutes: int | None
    active_constraints: ActiveConstraints
    checks: list[ConstraintCheck]
    requires_budget_override: bool
    requires_high_value_confirmation: bool
    currency: Literal["INR"] = "INR"
