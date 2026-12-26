import asyncio
from typing import Literal

import httpx2
import pytest
from live_http import live_server
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers, owner_token
from test_orders import ManualClock, make_app, order_state

from twiggy.mcp_smoke import connect, mint, success

MEALS = "/api/meal-recommendations"


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_ranked_meal_pages_and_query_types_across_rest_and_mcp(
    database_url: SecretStr, db: Engine, mode: Literal["legacy", "modern"]
) -> None:
    async def run() -> None:
        async with (
            live_server(make_app(database_url, ManualClock())) as origin,
            httpx2.AsyncClient(base_url=origin, trust_env=False) as http,
        ):
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            before = order_state(db, owner)
            auth = headers(token)
            async with connect(origin + "/mcp", token, mode=mode) as mcp:
                pages = []
                for offset in (0, 2, 500, 0):
                    filters: dict[str, str | int] = {
                        "period": "dinner",
                        "limit": 2,
                        "offset": offset,
                    }
                    rest = (
                        (await http.get(MEALS, params=filters, headers=auth))
                        .raise_for_status()
                        .json()
                    )
                    assert success(await mcp.call_tool("meal_recommendations", filters)) == rest
                    pages.append([item["dish_id"] for item in rest["items"]])
                assert len(set(pages[0] + pages[1])) == 4
                assert pages[2] == [] and pages[0] == pages[3]
                filters = {
                    "period": "dinner",
                    "dish_query": "Hyderabadi Chicken Biryani",
                    "limit": 2,
                }
                part = (
                    (await http.get(MEALS, params=filters, headers=auth)).raise_for_status().json()
                )
                assert len(part["items"]) == 1
                assert success(await mcp.call_tool("meal_recommendations", filters)) == part

                for query in (
                    "portions=2",
                    "max_total=500",
                    "max_price=250",
                    "max_total=400&portions=2",
                ):
                    body = (
                        (await http.get(MEALS + "?period=dinner&" + query, headers=auth))
                        .raise_for_status()
                        .json()
                    )
                    assert body["items"]
                    if "max_total=400" in query:
                        assert all(item["price_paise"] * 2 <= 40_000 for item in body["items"])
                for query in (
                    "portions=0",
                    "portions=51",
                    "portions=-2",
                    "portions=%2B2",
                    "portions=2.0",
                    "portions=true",
                    "portions=1&portions=2",
                    "max_total=2.5",
                    "max_total=abc",
                    "max_total=-1",
                    "max_price=250.0",
                    "limit=7",
                    "offset=-1",
                ):
                    assert (await http.get(MEALS + "?" + query, headers=auth)).status_code == 422
                assert (
                    await http.get(MEALS + "?max_total=0", headers=auth)
                ).raise_for_status().json()["items"] == []
                for args in ({"portions": "2"}, {"max_total": True}, {"limit": "2"}):
                    assert (await mcp.call_tool("meal_recommendations", args)).is_error
            assert order_state(db, owner) == before

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_browsing_match_does_not_authorize_basket_overflow(
    database_url: SecretStr, db: Engine, mode: Literal["legacy", "modern"]
) -> None:
    async def run() -> None:
        async with (
            live_server(make_app(database_url, ManualClock())) as origin,
            httpx2.AsyncClient(base_url=origin, trust_env=False) as http,
        ):
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            async with connect(origin + "/mcp", token, mode=mode) as mcp:
                cart = success(
                    await mcp.call_tool("add_to_cart", {"dish_id": "D1898", "max_total": 300})
                )
                assert cart["total_paise"] == 28_600
                before = order_state(db, owner)
                menu = success(
                    await mcp.call_tool(
                        "get_menu", {"restaurant_id": cart["restaurant_id"], "limit": 50}
                    )
                )
                match = next(d for d in menu["menu"]["items"] if d["price_paise"] > 30_000)
                assert match["constraint_match"]
                denied = await mcp.call_tool("add_to_cart", {"dish_id": match["dish_id"]})
                assert denied.is_error and denied.structured_content is not None
                assert denied.structured_content["error"]["code"] == "REQUEST_BUDGET_EXCEEDED"
                assert order_state(db, owner) == before
                quote = success(await mcp.call_tool("preview_order", {}))
                assert quote["total_paise"] == 28_600 and not order_state(db, owner).orders

    asyncio.run(run())
