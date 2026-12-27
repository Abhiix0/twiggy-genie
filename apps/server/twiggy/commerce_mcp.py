import json
import logging
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

from mcp import types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel, StrictBool, ValidationError, computed_field
from pydantic.json_schema import models_json_schema
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from twiggy import cart
from twiggy.api import ErrorDetail
from twiggy.catalogue import discovery
from twiggy.catalogue.recommendations import MealPicks, PickFilters, recommend
from twiggy.checkout import preview_order
from twiggy.config import Settings
from twiggy.errors import DomainError
from twiggy.identity import Principal
from twiggy.order_clock import Clock
from twiggy.order_lifecycle import cancel_order, list_orders, track_order
from twiggy.order_schemas import (
    ConsentResult,
    OrderFilters,
    OrderView,
    PlacementInput,
    Preview,
    PreviewInput,
)
from twiggy.orders import place_mcp_order
from twiggy.schemas import (
    AddItem,
    CartView,
    CatalogueFilters,
    DishFilters,
    DishView,
    Input,
    Page,
    ReplaceItem,
    RestaurantView,
    SetItem,
    SourceId,
)
from twiggy.values import PAISE_PER_RUPEE

logger = logging.getLogger(__name__)
request_principal: ContextVar[Principal] = ContextVar("mcp_request_principal")


def rupees(paise: int) -> int | float:
    whole, remainder = divmod(paise, PAISE_PER_RUPEE)
    return whole if remainder == 0 else paise / PAISE_PER_RUPEE


class McpDish(DishView):
    @computed_field  # type: ignore[prop-decorator]
    @property
    def price(self) -> int | float:
        return rupees(self.price_paise)


class McpRestaurant(RestaurantView[McpDish]):
    @computed_field  # type: ignore[prop-decorator]
    @property
    def min_price(self) -> int | float | None:
        return rupees(self.min_price_paise) if self.min_price_paise is not None else None


class McpMenu(BaseModel):
    restaurant: McpRestaurant
    menu: Page[McpDish]


class McpCart(CartView[McpDish]):
    @computed_field  # type: ignore[prop-decorator]
    @property
    def total(self) -> int | float:
        return rupees(self.total_paise)


class MenuInput(DishFilters):
    restaurant_id: SourceId


class UpdateItem(SetItem):
    dish_id: SourceId


class RemoveItem(PreviewInput):
    dish_id: SourceId


class McpPlacement(PlacementInput):
    approve_budget_override: StrictBool = False
    approve_high_value: StrictBool = False


class OrderInput(Input):
    order_id: UUID


class Success[R: BaseModel](BaseModel):
    ok: Literal[True] = True
    trace_id: str
    data: R


class Failure(BaseModel):
    ok: Literal[False] = False
    trace_id: str
    error: ErrorDetail


def tool_result(body: BaseModel, *, is_error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=body.model_dump_json())],
        structured_content=body.model_dump(mode="json"),
        is_error=is_error,
    )


def tool_error(trace_id: str, error: DomainError) -> types.CallToolResult:
    return tool_result(
        Failure(
            trace_id=trace_id,
            error=ErrorDetail(code=error.code, message=error.message, details=error.details),
        ),
        is_error=True,
    )


@dataclass(frozen=True)
class Tool:
    definition: types.Tool
    invoke: Callable[[Session, UUID, dict[str, object], str], types.CallToolResult]


def bind_tool[A: Input, R: BaseModel](
    name: str,
    description: str,
    input_model: type[A],
    result_model: type[Success[R]],
    action: Callable[[Session, UUID, A], R | ConsentResult],
    *,
    read_only: bool = False,
    destructive: bool = False,
    idempotent: bool = False,
) -> Tool:
    def invoke(
        session: Session, user_id: UUID, arguments: dict[str, object], trace_id: str
    ) -> types.CallToolResult:
        try:
            data = input_model.model_validate_json(json.dumps(arguments), strict=True)
        except ValidationError, ValueError:
            raise DomainError(
                422, "VALIDATION_ERROR", "Use the published tool argument schema."
            ) from None
        result = action(session, user_id, data)
        if isinstance(result, ConsentResult):
            # This one intermediate outcome intentionally persists the first acknowledgment.
            return tool_error(
                trace_id,
                DomainError(
                    409,
                    "HIGH_VALUE_APPROVAL_REQUIRED",
                    "Ask for separate approval, then call place_order with approve_high_value.",
                    {
                        "total_paise": str(result.total_paise),
                        "expires_at": result.expires_at.isoformat(),
                    },
                ),
            )
        return tool_result(result_model(trace_id=trace_id, data=result))

    # Inspector validates structuredContent even for isError results. Generate a
    # single definitions table so nested references resolve for either variant.
    schemas, definitions = models_json_schema(
        [(result_model, "serialization"), (Failure, "serialization")]
    )
    return Tool(
        types.Tool(
            name=name,
            description=description,
            input_schema=input_model.model_json_schema(),
            output_schema={
                **definitions,
                "type": "object",
                "required": ["ok", "trace_id"],
                "oneOf": [
                    schemas[result_model, "serialization"],
                    schemas[Failure, "serialization"],
                ],
            },
            annotations=types.ToolAnnotations(
                read_only_hint=read_only,
                destructive_hint=destructive,
                idempotent_hint=idempotent,
                open_world_hint=False,
            ),
        ),
        invoke,
    )


def catalogue_search(
    session: Session, user_id: UUID, data: CatalogueFilters
) -> Page[McpRestaurant]:
    result = discovery.search_restaurants(session, user_id, data)
    return Page[McpRestaurant].model_validate(result.model_dump())


def catalogue_menu(session: Session, user_id: UUID, data: MenuInput) -> McpMenu:
    filters = CatalogueFilters.model_validate(data.model_dump(exclude={"restaurant_id"}))
    result = discovery.get_menu(session, user_id, data.restaurant_id, filters)
    return McpMenu.model_validate(result.model_dump())


def as_mcp_cart(result: CartView) -> McpCart:
    return McpCart.model_validate(result.model_dump())


def commerce_tools(settings: Settings, clock: Clock) -> list[Tool]:
    def preview(session: Session, user_id: UUID, data: PreviewInput) -> Preview:
        return preview_order(
            session,
            user_id,
            data.expected_version,
            ttl_seconds=settings.checkout_confirmation_ttl_seconds,
            clock=clock,
            channel="mcp",
        )

    def place(session: Session, user_id: UUID, data: McpPlacement) -> OrderView | ConsentResult:
        return place_mcp_order(
            session,
            user_id,
            data.confirmation_id,
            approve_budget_override=data.approve_budget_override,
            approve_high_value=data.approve_high_value,
            speed_factor=settings.sim_speed_factor,
            clock=clock,
        )

    return [
        bind_tool(
            "search_restaurants",
            "Find open restaurants in your city with compatible dishes.",
            CatalogueFilters,
            Success[Page[McpRestaurant]],
            catalogue_search,
            read_only=True,
        ),
        bind_tool(
            "get_menu",
            "Read a restaurant's compatible menu in your city.",
            MenuInput,
            Success[McpMenu],
            catalogue_menu,
            read_only=True,
        ),
        bind_tool(
            "meal_recommendations",
            "Find eligible meal-time picks and favourites from your own delivered orders.",
            PickFilters,
            Success[MealPicks],
            lambda db, uid, data: recommend(db, uid, data, clock=clock),
            read_only=True,
        ),
        bind_tool(
            "add_to_cart",
            "Add units to your cart using catalogue prices and active restrictions.",
            AddItem,
            Success[McpCart],
            lambda db, uid, data: as_mcp_cart(cart.add_item(db, uid, data)),
        ),
        bind_tool(
            "view_cart",
            "Read your cart, current restrictions, total and ETA.",
            Input,
            Success[McpCart],
            lambda db, uid, _: as_mcp_cart(cart.view_cart(db, uid)),
            read_only=True,
        ),
        bind_tool(
            "preview_order",
            "Validate and quote your cart, superseding any previous preview.",
            PreviewInput,
            Success[Preview],
            preview,
            destructive=True,
        ),
        bind_tool(
            "place_order",
            "Place the displayed quote after approval. A budget overage requires its own "
            "acknowledgment. Above INR 2,000, obtain a challenge and separate approval first.",
            McpPlacement,
            Success[OrderView],
            place,
            destructive=True,
            idempotent=True,
        ),
        bind_tool(
            "list_orders",
            "Read recent orders belonging to the authenticated caller.",
            OrderFilters,
            Success[Page[OrderView]],
            lambda db, uid, data: list_orders(db, uid, data, clock=clock),
            idempotent=True,
        ),
        bind_tool(
            "track_order",
            "Read your order and materialize due simulated transitions.",
            OrderInput,
            Success[OrderView],
            lambda db, uid, data: track_order(db, uid, data.order_id, clock=clock),
            idempotent=True,
        ),
        bind_tool(
            "cancel_order",
            "Cancel your order before preparation starts.",
            OrderInput,
            Success[OrderView],
            lambda db, uid, data: cancel_order(db, uid, data.order_id, clock=clock),
            destructive=True,
            idempotent=True,
        ),
        bind_tool(
            "update_cart_item",
            "Set an existing line's absolute quantity.",
            UpdateItem,
            Success[McpCart],
            lambda db, uid, data: as_mcp_cart(cart.set_item(db, uid, data.dish_id, data)),
            destructive=True,
        ),
        bind_tool(
            "remove_from_cart",
            "Remove one existing dish from your cart.",
            RemoveItem,
            Success[McpCart],
            lambda db, uid, data: as_mcp_cart(
                cart.remove_item(db, uid, data.dish_id, data.expected_version)
            ),
            destructive=True,
        ),
        bind_tool(
            "replace_cart_item",
            "Swap an existing dish for another in one transaction.",
            ReplaceItem,
            Success[McpCart],
            lambda db, uid, data: as_mcp_cart(cart.replace_item(db, uid, data)),
            destructive=True,
        ),
        bind_tool(
            "clear_cart",
            "Explicitly clear your cart and its active request constraints.",
            PreviewInput,
            Success[McpCart],
            lambda db, uid, data: as_mcp_cart(cart.clear_cart(db, uid, data.expected_version)),
            destructive=True,
        ),
    ]


def make_commerce_server(settings: Settings, engine: Engine | None, clock: Clock) -> Server[None]:
    tools = {tool.definition.name: tool for tool in commerce_tools(settings, clock)}

    async def list_tools(
        _ctx: ServerRequestContext[None], _params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[tool.definition for tool in tools.values()])

    def invoke(tool: Tool, owner: Principal, arguments: dict[str, object]) -> types.CallToolResult:
        trace_id = str(uuid4())
        if engine is None:
            return tool_error(
                trace_id, DomainError(503, "SERVICE_UNAVAILABLE", "Database unavailable.")
            )
        try:
            with Session(engine) as session, session.begin():
                result = tool.invoke(session, owner.user_id, arguments, trace_id)
        except DomainError as error:
            return tool_error(trace_id, error)
        except OperationalError:
            logger.warning("MCP database unavailable, trace_id=%s", trace_id)
            return tool_error(
                trace_id, DomainError(503, "SERVICE_UNAVAILABLE", "Database unavailable.")
            )
        except Exception as error:
            logger.error("MCP tool failed (%s), trace_id=%s", type(error).__name__, trace_id)
            return tool_error(
                trace_id, DomainError(500, "INTERNAL_ERROR", "The tool could not finish.")
            )
        return result

    async def call_tool(
        _ctx: ServerRequestContext[None], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        tool = tools.get(params.name)
        if tool is None:
            raise MCPError(code=types.INVALID_PARAMS, message="Unknown tool. Use tools/list.")
        return await run_in_threadpool(
            invoke, tool, request_principal.get(), params.arguments or {}
        )

    return Server[None](
        "Twiggy Genie",
        version="0.3.0",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )
