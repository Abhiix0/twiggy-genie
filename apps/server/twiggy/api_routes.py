import asyncio
from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import BeforeValidator, Field, ValidationError
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from starlette.requests import ClientDisconnect
from starlette.responses import StreamingResponse

from twiggy import cart, profiles
from twiggy.catalogue.discovery import get_menu, search_restaurants
from twiggy.catalogue.recommendations import MealPicks, PickFilters, recommend
from twiggy.checkout import preview_order, record_consent
from twiggy.errors import DomainError
from twiggy.identity import (
    Principal,
    SupabaseVerifier,
    issue_eval_token,
    issue_mcp_token,
    require_human,
    resolve_principal,
    revoke_access_token,
)
from twiggy.order_clock import Clock
from twiggy.order_lifecycle import cancel_order, list_orders, track_order
from twiggy.order_schemas import (
    ConsentInput,
    ConsentResult,
    OrderFilters,
    OrderTracking,
    OrderView,
    PlacementInput,
    Preview,
    PreviewInput,
)
from twiggy.order_stream import tracking_events
from twiggy.orders import place_order
from twiggy.quotas import admit_eval
from twiggy.schemas import (
    AddItem,
    CartView,
    CatalogueFilters,
    EvalInput,
    EvalToken,
    IntegrationToken,
    Menu,
    Page,
    ProfilePatch,
    ProfileView,
    Quantity,
    ReplaceItem,
    RestaurantView,
    Rupees,
    SetItem,
)


def private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api", dependencies=[Depends(private_response)])


def database_session(request: Request) -> Iterator[Session]:
    engine: Engine | None = request.app.state.engine
    if engine is None:
        raise DomainError(503, "SERVICE_UNAVAILABLE", "Database is not available.")
    with Session(engine) as session, session.begin():
        yield session


Database = Annotated[Session, Depends(database_session, scope="function")]


def authenticated(request: Request, session: Database) -> Principal:
    verifier: SupabaseVerifier | None = request.app.state.supabase_verifier
    return resolve_principal(session, request.headers.getlist("authorization"), verifier)


Owner = Annotated[Principal, Depends(authenticated)]
Filters = Annotated[CatalogueFilters, Query()]
IdPath = Annotated[str, Path(min_length=1, max_length=16)]
ExpectedVersion = Annotated[int | None, Query(ge=1, le=2**63 - 1)]


async def bounded_eval_input(request: Request) -> EvalInput:
    body = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                if len(body) + len(chunk) > 2048:
                    raise DomainError(
                        413, "BODY_TOO_LARGE", "Evaluator request exceeds 2048 bytes."
                    )
                body.extend(chunk)
        return EvalInput.model_validate_json(body)
    except TimeoutError, ClientDisconnect:
        raise DomainError(
            408, "BODY_TIMEOUT", "Evaluator request did not finish in time."
        ) from None
    except ValidationError:
        raise DomainError(422, "VALIDATION_ERROR", "Request validation failed.") from None


@router.post("/eval/token", status_code=201)
def mint_eval_token(
    data: Annotated[EvalInput, Depends(bounded_eval_input)], request: Request, session: Database
) -> EvalToken:
    settings = request.app.state.settings
    admit_eval(session, settings, request.client.host if request.client else None)
    return EvalToken(token=issue_eval_token(session, data, settings.eval_token_ttl))


@router.post("/mcp/tokens", status_code=201)
def mint_integration_token(session: Database, owner: Owner) -> IntegrationToken:
    token_id, token, expires_at = issue_mcp_token(session, owner)
    return IntegrationToken(token_id=token_id, token=token, expires_at=expires_at)


@router.delete("/mcp/tokens/{id}", status_code=204)
def revoke_integration_token(id: UUID, session: Database, owner: Owner) -> None:
    require_human(owner)
    if not revoke_access_token(session, owner.user_id, id, purpose="external_mcp"):
        raise DomainError(404, "NOT_FOUND", "Integration token not found.")


@router.get("/profile")
def profile(session: Database, owner: Owner) -> ProfileView:
    return profiles.get_profile(session, owner.user_id)


@router.patch("/profile")
def patch_profile(data: ProfilePatch, session: Database, owner: Owner) -> ProfileView:
    return profiles.update_profile(session, owner, data)


@router.get("/restaurants")
def restaurants(session: Database, owner: Owner, filters: Filters) -> Page[RestaurantView]:
    return search_restaurants(session, owner.user_id, filters)


@router.get("/restaurants/{id}/menu")
def menu(id: IdPath, session: Database, owner: Owner, filters: Filters) -> Menu:
    return get_menu(session, owner.user_id, id, filters)


@router.get("/cart")
def view_cart(session: Database, owner: Owner) -> CartView:
    return cart.view_cart(session, owner.user_id)


@router.post("/cart/items")
def add_item(data: AddItem, session: Database, owner: Owner) -> CartView:
    return cart.add_item(session, owner.user_id, data)


@router.patch("/cart/items/{dish_id}")
def set_item(dish_id: IdPath, data: SetItem, session: Database, owner: Owner) -> CartView:
    return cart.set_item(session, owner.user_id, dish_id, data)


@router.delete("/cart/items/{dish_id}")
def remove_item(
    dish_id: IdPath, session: Database, owner: Owner, expected_version: ExpectedVersion = None
) -> CartView:
    return cart.remove_item(session, owner.user_id, dish_id, expected_version)


@router.post("/cart/replace")
def replace_item(data: ReplaceItem, session: Database, owner: Owner) -> CartView:
    return cart.replace_item(session, owner.user_id, data)


@router.delete("/cart")
def clear_cart(
    session: Database, owner: Owner, expected_version: ExpectedVersion = None
) -> CartView:
    return cart.clear_cart(session, owner.user_id, expected_version)


def checkout_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.order_clock
    return clock


CheckoutClock = Annotated[Clock, Depends(checkout_clock)]


@router.post("/cart/preview")
def preview(
    request: Request,
    session: Database,
    owner: Owner,
    clock: CheckoutClock,
    data: PreviewInput | None = None,
) -> Preview:
    ttl: int = request.app.state.checkout_confirmation_ttl
    return preview_order(
        session,
        owner.user_id,
        data.expected_version if data else None,
        ttl_seconds=ttl,
        clock=clock,
    )


@router.post("/cart/confirm")
def confirm(
    data: ConsentInput, session: Database, owner: Owner, clock: CheckoutClock
) -> ConsentResult:
    return record_consent(session, owner.user_id, data, clock=clock)


@router.post("/orders", status_code=201)
def create_order(
    data: PlacementInput, request: Request, session: Database, owner: Owner, clock: CheckoutClock
) -> OrderView:
    speed: int = request.app.state.sim_speed_factor
    return place_order(
        session, owner.user_id, data.confirmation_id, speed_factor=speed, clock=clock
    )


@router.get("/orders")
def order_history(
    session: Database, owner: Owner, clock: CheckoutClock, filters: Annotated[OrderFilters, Query()]
) -> Page[OrderView]:
    return list_orders(session, owner.user_id, filters, clock=clock)


def query_integer(value: object) -> object:
    if isinstance(value, str):
        if len(value) > 10 or not value.isascii() or not value.isdecimal():
            raise ValueError("Expected an unsigned integer")
        return int(value)
    return value


class MealQuery(PickFilters):
    max_price: Annotated[Rupees, BeforeValidator(query_integer)] | None = None
    max_total: Annotated[Rupees, BeforeValidator(query_integer)] | None = None
    portions: Annotated[Quantity, BeforeValidator(query_integer)] = 1
    limit: Annotated[int, Field(strict=True, ge=1, le=6), BeforeValidator(query_integer)] = 6
    offset: Annotated[int, Field(strict=True, ge=0, le=100_000), BeforeValidator(query_integer)] = 0


@router.get("/meal-recommendations")
def meal_recommendations(
    request: Request,
    session: Database,
    owner: Owner,
    clock: CheckoutClock,
    filters: Annotated[MealQuery, Query()],
) -> MealPicks:
    for field in MealQuery.model_fields.keys() - {"exclude_allergens"}:
        if len(request.query_params.getlist(field)) > 1:
            raise DomainError(422, "VALIDATION_ERROR", "Request validation failed.")
    return recommend(session, owner.user_id, filters, clock=clock)


@router.get("/orders/{id}")
def order_detail(id: UUID, session: Database, owner: Owner, clock: CheckoutClock) -> OrderView:
    return track_order(session, owner.user_id, id, clock=clock)


@router.get("/orders/{id}/events")
def order_events(
    id: UUID,
    request: Request,
    session: Database,
    owner: Owner,
    clock: CheckoutClock,
) -> StreamingResponse:
    first = OrderTracking.from_order(track_order(session, owner.user_id, id, clock=clock))
    engine: Engine = request.app.state.engine

    def snapshot() -> OrderTracking:
        with Session(engine) as tick, tick.begin():
            return OrderTracking.from_order(track_order(tick, owner.user_id, id, clock=clock))

    return StreamingResponse(
        tracking_events(first, snapshot),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/orders/{id}/cancel")
def cancel(id: UUID, session: Database, owner: Owner, clock: CheckoutClock) -> OrderView:
    return cancel_order(session, owner.user_id, id, clock=clock)
