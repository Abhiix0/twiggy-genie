import argparse
import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from getpass import getpass
from typing import Any, Literal
from urllib.parse import urlsplit

from httpx2 import AsyncClient, Response
from mcp import Client, types
from mcp.client.streamable_http import streamable_http_client

MANDATORY_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
)


def validate_endpoint(url: str) -> str:
    parts = urlsplit(url)
    if (
        parts.path != "/mcp"
        or not parts.hostname
        or parts.username is not None
        or parts.query
        or parts.fragment
        or (
            parts.scheme != "https"
            and not (parts.scheme == "http" and parts.hostname in {"127.0.0.1", "localhost"})
        )
    ):
        raise ValueError("Use exact /mcp on loopback HTTP or HTTPS.")
    return f"{parts.scheme}://{parts.netloc}"


@asynccontextmanager
async def connect(
    url: str,
    token: str,
    *,
    mode: Literal["legacy", "modern"] = "legacy",
    wire: list[tuple[int, str]] | None = None,
) -> AsyncIterator[Client]:
    validate_endpoint(url)

    async def record(response: Response) -> None:
        if response.is_redirect or response.request.url.path != "/mcp":
            raise RuntimeError("MCP endpoint redirected or changed path.")
        if response.headers.get("mcp-session-id"):
            raise RuntimeError("Expected stateless MCP transport.")
        if wire is not None:
            wire.append((response.status_code, response.headers.get("content-type", "")))

    async with AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        event_hooks={"response": [record]},
        timeout=90,
        trust_env=False,
    ) as http:
        protocol = "2026-07-28" if mode == "modern" else "legacy"
        async with Client(streamable_http_client(url, http_client=http), mode=protocol) as client:
            yield client


async def mint(http: AsyncClient, **profile: object) -> str:
    response = await http.post(
        "/api/eval/token",
        json={
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanut"],
            "budget": 500,
            **profile,
        },
    )
    response.raise_for_status()
    token: str = response.json()["token"]
    return token


def success(result: types.CallToolResult) -> dict[str, Any]:
    payload = result.structured_content
    if result.is_error or payload is None or payload.get("ok") is not True:
        raise RuntimeError("Unexpected tool failure. Inspect the redacted workflow output.")
    data = payload["data"]
    if not isinstance(data, dict):
        raise RuntimeError("Malformed tool result.")
    return data


async def smoke(
    url: str, token: str | None, *, order: bool, mode: Literal["legacy", "modern"]
) -> None:
    origin = validate_endpoint(url)
    if token is None:
        async with AsyncClient(base_url=origin, timeout=90, trust_env=False) as http:
            token = await mint(http)
    wire: list[tuple[int, str]] = []
    async with connect(url, token, mode=mode, wire=wire) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
        if not MANDATORY_TOOLS <= names:
            raise RuntimeError("A mandatory tool is missing.")
        restaurants = success(await client.call_tool("search_restaurants", {"limit": 1}))
        restaurant = restaurants["items"][0]
        menu = success(
            await client.call_tool(
                "get_menu",
                {"restaurant_id": restaurant["restaurant_id"], "limit": 1},
            )
        )
        dish = menu["menu"]["items"][0]
        print(
            json.dumps(
                {
                    "protocol": client.protocol_version,
                    "tools": sorted(names),
                    "restaurant_id": restaurant["restaurant_id"],
                    "dish_id": dish["dish_id"],
                    "sse": any(mime.startswith("text/event-stream") for _, mime in wire),
                }
            )
        )
        if not order:
            return
        success(await client.call_tool("add_to_cart", {"dish_id": dish["dish_id"]}))
        cart = success(await client.call_tool("view_cart", {}))
        quote = success(
            await client.call_tool("preview_order", {"expected_version": cart["version"]})
        )
        confirmation = quote.pop("confirmation_id")
        print(json.dumps(quote, indent=2))
        if input("Type PLACE to approve this simulated order: ").strip() != "PLACE":
            return
        budget = quote["requires_budget_override"]
        if (
            budget
            and input("Type APPROVE BUDGET to accept the displayed overage: ") != "APPROVE BUDGET"
        ):
            return
        args = {"confirmation_id": confirmation, "approve_budget_override": budget}
        result = await client.call_tool("place_order", args)
        if quote["requires_high_value_confirmation"]:
            error = (result.structured_content or {}).get("error", {})
            if not result.is_error or error.get("code") != "HIGH_VALUE_APPROVAL_REQUIRED":
                raise RuntimeError("Expected a separate high-value challenge.")
            if input("Type APPROVE HIGH VALUE to confirm again: ") != "APPROVE HIGH VALUE":
                return
            result = await client.call_tool("place_order", {**args, "approve_high_value": True})
        placed = success(result)
        order_args = {"order_id": placed["order_id"]}
        tracked = success(await client.call_tool("track_order", order_args))
        print(json.dumps({"order_id": tracked["order_id"], "events": tracked["events"]}))
        if tracked["cancellable"] and input("Type CANCEL to request cancellation: ") == "CANCEL":
            cancelled = await client.call_tool("cancel_order", order_args)
            payload = cancelled.structured_content or {}
            print(
                json.dumps(
                    payload.get("error") if cancelled.is_error else success(cancelled)["status"]
                )
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify Twiggy Genie with the official MCP SDK.")
    parser.add_argument("--url", default="http://127.0.0.1:8000/mcp")
    parser.add_argument("--mode", choices=("legacy", "modern"), default="legacy")
    parser.add_argument(
        "--existing-token", action="store_true", help="Prompt for a bearer securely."
    )
    parser.add_argument(
        "--order", action="store_true", help="Exercise interactive simulated placement."
    )
    args = parser.parse_args()
    try:
        token = getpass("MCP bearer: ") if args.existing_token else None
        asyncio.run(smoke(args.url, token, order=args.order, mode=args.mode))
    except (Exception, KeyboardInterrupt) as error:
        parser.exit(
            1, f"MCP smoke failed ({type(error).__name__}). Check endpoint and server health.\n"
        )


if __name__ == "__main__":
    main()
