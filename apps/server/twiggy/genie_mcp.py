import asyncio
import json
import re
from typing import Any

from mcp import Client
from pydantic import BaseModel, ValidationError

from twiggy.catalogue.recommendations import MealPicks, PickFilters
from twiggy.commerce_mcp import (
    McpCart,
    McpMenu,
    McpPlacement,
    McpRestaurant,
    MenuInput,
    OrderInput,
    RemoveItem,
    UpdateItem,
)
from twiggy.errors import DomainError
from twiggy.genie_provider import Payload, tool_definition
from twiggy.mcp_smoke import connect as connect  # Shared official HTTP transport and URL guard.
from twiggy.order_schemas import OrderFilters, OrderView, Preview, PreviewInput
from twiggy.schemas import AddItem, CatalogueFilters, Input, Page, ReplaceItem

INPUTS: dict[str, type[Input]] = {
    "search_restaurants": CatalogueFilters,
    "get_menu": MenuInput,
    "meal_recommendations": PickFilters,
    "view_cart": Input,
    "add_to_cart": AddItem,
    "update_cart_item": UpdateItem,
    "remove_from_cart": RemoveItem,
    "replace_cart_item": ReplaceItem,
    "clear_cart": PreviewInput,
    "preview_order": PreviewInput,
    "list_orders": OrderFilters,
    "track_order": OrderInput,
    "cancel_order": OrderInput,
    "place_order": McpPlacement,
}
READS = {
    "search_restaurants",
    "get_menu",
    "meal_recommendations",
    "view_cart",
    "track_order",
    "list_orders",
}
EDITS = {"add_to_cart", "update_cart_item", "remove_from_cart", "replace_cart_item", "clear_cart"}
CATALOGUE_TOOLS = {"search_restaurants", "get_menu"}
RESULTS: dict[str, type[BaseModel]] = {
    "search_restaurants": Page[McpRestaurant],
    "get_menu": McpMenu,
    "meal_recommendations": MealPicks,
    "preview_order": Preview,
    "list_orders": Page[OrderView],
    "place_order": OrderView,
    "track_order": OrderView,
    "cancel_order": OrderView,
    "view_cart": McpCart,
    **dict.fromkeys(EDITS, McpCart),
}


def validated_arguments(name: str, arguments: Payload) -> Payload:
    model = INPUTS.get(name)
    if model is None:
        raise DomainError(422, "TOOL_NOT_ALLOWED", "Genie cannot invoke that tool.")
    try:
        return model.model_validate_json(json.dumps(arguments), strict=True).model_dump(
            mode="json", exclude_unset=True
        )
    except ValidationError, ValueError:
        raise DomainError(
            422, "INVALID_TOOL_ARGUMENTS", "The proposed tool arguments were invalid."
        ) from None


def compact_schema(value: Any, definitions: Payload) -> Any:
    if isinstance(value, list):
        return [compact_schema(item, definitions) for item in value]
    if not isinstance(value, dict):
        return value
    ref = value.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/"):
        return compact_schema(definitions[ref.removeprefix("#/$defs/")], definitions)
    options = value.get("anyOf")
    if isinstance(options, list) and len(options) == 2 and {"type": "null"} in options:
        # Omit an optional field instead of asking the planner to send explicit null.
        return compact_schema(
            next(item for item in options if item != {"type": "null"}), definitions
        )
    return {
        key: compact_schema(item, definitions)
        for key, item in value.items()
        if key
        not in {
            "title",
            "default",
            "$defs",
            "minimum",
            "maximum",
            "minLength",
            "maxLength",
            "pattern",
        }
    }


def provider_tool(name: str, description: str, schema: Payload) -> Payload:
    # These values are bound by the application from the authenticated context.
    managed = {"city", "expected_version"}
    if name in CATALOGUE_TOOLS:
        managed.update(
            {"diet", "veg_only", "exclude_allergens", "max_eta_minutes", "offset", "limit"}
        )
    if name in EDITS:
        managed.update(
            {"max_total", "max_unit_price", "max_eta_minutes", "diet", "exclude_allergens"}
        )
    required = schema.get("required", [])
    properties = {
        key: compact_schema(value, schema.get("$defs", {}))
        for key, value in schema.get("properties", {}).items()
        if key not in managed or key in required
    }
    return tool_definition(
        name,
        description,
        {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    )


class McpBridge:
    def __init__(self, client: Client, timeout: int) -> None:
        self.client, self.timeout = client, timeout

    async def definitions(self, allowed: set[str]) -> list[Payload]:
        try:
            async with asyncio.timeout(self.timeout):
                result = await self.client.list_tools()
        except Exception:
            raise DomainError(
                503, "MCP_UNAVAILABLE", "Commerce discovery did not complete."
            ) from None
        definitions = [
            provider_tool(tool.name, tool.description or tool.name, tool.input_schema)
            for tool in result.tools
            if tool.name in allowed
        ]
        if {item["function"]["name"] for item in definitions} != allowed:
            raise DomainError(503, "MCP_CONTRACT_CHANGED", "Some commerce tools are unavailable.")
        return definitions

    async def call(self, name: str, arguments: Payload) -> Payload:
        arguments = validated_arguments(name, arguments)
        try:
            async with asyncio.timeout(self.timeout):
                result = await self.client.call_tool(
                    name, arguments, read_timeout_seconds=self.timeout
                )
        except Exception:
            if name in READS:
                raise DomainError(
                    503, "MCP_UNAVAILABLE", "The commerce read did not complete."
                ) from None
            raise DomainError(
                503, "WRITE_UNCERTAIN", "Check the current cart or order before retrying."
            ) from None
        content: Any = result.structured_content
        if isinstance(content, dict) and result.is_error and content.get("ok") is False:
            error = content.get("error")
            if isinstance(error, dict) and isinstance(error.get("code"), str):
                code = error["code"]
                if re.fullmatch(r"[A-Z_]{1,64}", code):
                    if code in {"INTERNAL_ERROR", "SERVICE_UNAVAILABLE"} and name not in READS:
                        raise DomainError(
                            503,
                            "WRITE_UNCERTAIN",
                            "Check the current cart or order before retrying.",
                        )
                    details = error.get("details")
                    safe = {}
                    if code == "ALLERGEN_CONFLICT" and isinstance(details, dict):
                        labels = details.get("allergens")
                        if isinstance(labels, str) and len(labels) <= 80:
                            safe["allergens"] = labels
                    raise DomainError(409, code, "Commerce could not apply that request.", safe)
        if isinstance(content, dict) and not result.is_error and content.get("ok") is True:
            data = content.get("data")
            if isinstance(data, dict):
                try:
                    return RESULTS[name].model_validate(data).model_dump(mode="json")
                except ValidationError:
                    pass
        ambiguous = name not in READS
        raise DomainError(
            502,
            "WRITE_UNCERTAIN" if ambiguous else "MCP_RESULT_INVALID",
            "Commerce returned an unexpected response.",
        )
