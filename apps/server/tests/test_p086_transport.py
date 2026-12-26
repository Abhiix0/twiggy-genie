import asyncio
from typing import Literal

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers, owner_token
from test_genie import server
from test_orders import order_state

from twiggy.mcp_smoke import MANDATORY_TOOLS, connect, mint, success


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_release_tools_keep_typed_contracts_and_owner_boundaries(
    database_url: SecretStr, db: Engine, mode: Literal["legacy", "modern"]
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            mcp_path = str(http.base_url).rstrip("/") + "/mcp"
            assert (await http.post("/mcp", json={})).status_code == 401
            assert (
                await http.post("/mcp", headers={"Authorization": "Bearer invalid"}, json={})
            ).status_code == 401
            first, second = await mint(http, budget=1000), await mint(http, budget=1000)
            owner, _ = owner_token(db, first)
            stranger, _ = owner_token(db, second)
            untouched = order_state(db, stranger)
            async with connect(mcp_path, first, mode=mode) as own:
                listed = {tool.name: tool for tool in (await own.list_tools()).tools}
                assert listed.keys() == MANDATORY_TOOLS | {
                    "update_cart_item",
                    "remove_from_cart",
                    "replace_cart_item",
                    "clear_cart",
                    "list_orders",
                    "meal_recommendations",
                }
                assert all(
                    tool.input_schema.get("type") == "object"
                    and tool.output_schema
                    and tool.output_schema.get("type") == "object"
                    and tool.annotations is not None
                    for tool in listed.values()
                )
                assert listed["place_order"].input_schema["required"] == ["confirmation_id"]
                picks = success(await own.call_tool("meal_recommendations", {"limit": 1}))
                choice = picks["items"][0]["dish_id"]
                success(await own.call_tool("add_to_cart", {"dish_id": choice}))
                quote = success(await own.call_tool("preview_order", {}))
                prepared = order_state(db, owner)
                async with connect(mcp_path, second, mode=mode) as foreign:
                    assert not success(await foreign.call_tool("view_cart", {}))["items"]
                    assert not success(await foreign.call_tool("list_orders", {}))["items"]
                    assert not success(await foreign.call_tool("meal_recommendations", {}))[
                        "favourites"
                    ]
                    rejected = await foreign.call_tool(
                        "place_order", {"confirmation_id": quote["confirmation_id"]}
                    )
                    assert rejected.is_error and order_state(db, owner) == prepared
                    order = success(
                        await own.call_tool(
                            "place_order", {"confirmation_id": quote["confirmation_id"]}
                        )
                    )
                    committed = order_state(db, owner)
                    identity = order["order_id"]
                    for tool in ("track_order", "cancel_order"):
                        assert (await foreign.call_tool(tool, {"order_id": identity})).is_error
                    assert (
                        await http.get(f"/api/orders/{identity}/events", headers=headers(second))
                    ).status_code == 404
                    assert order_state(db, owner) == committed
                    assert order_state(db, stranger) == untouched

    asyncio.run(run())
