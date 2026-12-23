from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from twiggy import cart, profiles
from twiggy.catalogue.discovery import get_menu, search_restaurants
from twiggy.checkout import preview_order, record_consent
from twiggy.errors import DomainError
from twiggy.identity import (
    EvalRateLimit,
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
    OrderView,
    PlacementInput,
    Preview,
    PreviewInput,
)
from twiggy.orders import place_order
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
    ReplaceItem,
    RestaurantView,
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


@router.post("/eval/token", status_code=201)
def mint_eval_token(data: EvalInput, request: Request, session: Database) -> EvalToken:
    limiter: EvalRateLimit = request.app.state.eval_rate_limit
    limiter.admit(request.client.host if request.client else "unknown")
    ttl: int = request.app.state.eval_token_ttl
    return EvalToken(token=issue_eval_token(session, data, ttl))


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


@router.get("/orders/{id}")
def order_detail(id: UUID, session: Database, owner: Owner, clock: CheckoutClock) -> OrderView:
    return track_order(session, owner.user_id, id, clock=clock)


@router.post("/orders/{id}/cancel")
def cancel(id: UUID, session: Database, owner: Owner, clock: CheckoutClock) -> OrderView:
    return cancel_order(session, owner.user_id, id, clock=clock)
