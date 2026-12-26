from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool, StringConstraints

from twiggy.order_models import OrderStatus
from twiggy.schemas import ActiveConstraints, ConstraintCheck, Input, Version
from twiggy.values import Allergen, City, CoordinateSource, Diet, VegType

type ConfirmationId = Annotated[str, StringConstraints(min_length=1, max_length=96)]


class PreviewInput(Input):
    expected_version: Version | None = None


class PlacementInput(Input):
    confirmation_id: ConfirmationId


class ConsentInput(PlacementInput):
    approve: StrictBool
    approve_budget_override: StrictBool = False
    approve_high_value: StrictBool = False


class DeliveryAddress(BaseModel):
    address_text: str
    city: City
    lat: float
    lng: float
    coordinate_source: CoordinateSource


class OrderLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price_paise: int
    line_total_paise: int
    prep_minutes: int
    veg_type: VegType
    jain_friendly: bool
    allergens: list[Allergen]


class Quote(BaseModel):
    cart_id: UUID
    cart_version: int
    profile_version: int
    constraint_revision: int
    active_constraints: ActiveConstraints
    profile_diet: Diet
    profile_allergens: list[Allergen]
    restaurant_id: str
    restaurant_name: str
    delivery_address: DeliveryAddress
    items: list[OrderLine]
    total_paise: int
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int
    default_budget_paise: int
    checks: list[ConstraintCheck]
    requires_budget_override: bool
    requires_high_value_confirmation: bool
    currency: Literal["INR"] = "INR"


class Preview(Quote):
    confirmation_id: str
    expires_at: datetime


class ConsentResult(BaseModel):
    state: Literal["approved", "high_value_required"]
    code: Literal["HIGH_VALUE_APPROVAL_REQUIRED"] | None = None
    total_paise: int
    expires_at: datetime


class Transition(BaseModel):
    status: OrderStatus
    at: datetime


class OrderView(BaseModel):
    order_id: UUID
    restaurant_id: str
    restaurant_name: str
    delivery_address: DeliveryAddress
    status: OrderStatus
    items: list[OrderLine]
    total_paise: int
    eta_minutes: int
    remaining_minutes: int
    created_at: datetime
    events: list[Transition]
    cancellable: bool
    simulated: Literal[True] = True
    currency: Literal["INR"] = "INR"


class OrderFilters(Input):
    limit: int = Field(20, ge=1, le=50)
    offset: int = Field(0, ge=0, le=100_000)


class OrderTracking(BaseModel):
    order_id: UUID
    restaurant_id: str
    restaurant_name: str
    status: OrderStatus
    items: list[OrderLine]
    total_paise: int
    remaining_minutes: int
    events: list[Transition]
    cancellable: bool

    @classmethod
    def from_order(cls, order: OrderView) -> OrderTracking:
        return cls.model_validate(order.model_dump(include=set(cls.model_fields)))
