import asyncio
from typing import Literal

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import dish, owner_token
from test_genie import server
from test_mcp import reject

from twiggy.mcp_smoke import connect, mint, success


@pytest.mark.parametrize("allergen", ["egg", "peanut", "tree_nut", "shellfish", "dairy", "gluten"])
@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_rejected_allergen_additions_leave_all_commerce_rows_intact(
    database_url: SecretStr, db: Engine, allergen: str, mode: Literal["legacy", "modern"]
) -> None:
    city = "Hyderabad" if allergen == "shellfish" else "Bengaluru"
    restricted = dish(db, city=city, where=lambda item, _: allergen in item.allergens)

    async def run() -> None:
        async with server(database_url, None) as http:
            token = await mint(http, city=city, diet="nonveg", allergens=[allergen])
            owner, _ = owner_token(db, token)
            url = str(http.base_url).rstrip("/") + "/mcp"
            async with connect(url, token, mode=mode) as mcp:
                menu = success(
                    await mcp.call_tool("get_menu", {"restaurant_id": restricted.restaurant_id})
                )
                assert all(
                    allergen not in item["allergens"]
                    for item in menu["menu"]["items"]
                    if item["constraint_match"]
                )
                await reject(
                    db, owner, mcp, "add_to_cart", {"dish_id": restricted.id}, "ALLERGEN_CONFLICT"
                )

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_compound_exclusions_reject_replacement_without_consuming_a_preview(
    database_url: SecretStr, db: Engine, mode: Literal["legacy", "modern"]
) -> None:
    restrictions = {"dairy", "gluten", "peanut"}
    safe = dish(db, where=lambda item, _: not set(item.allergens) & restrictions)
    incompatible = dish(
        db,
        where=lambda item, _: (
            item.restaurant_id == safe.restaurant_id and bool(set(item.allergens) & restrictions)
        ),
    )

    async def run() -> None:
        async with server(database_url, None) as http:
            token = await mint(http, diet="nonveg", allergens=sorted(restrictions), budget=2000)
            owner, _ = owner_token(db, token)
            url = str(http.base_url).rstrip("/") + "/mcp"
            async with connect(url, token, mode=mode) as mcp:
                cart = success(await mcp.call_tool("add_to_cart", {"dish_id": safe.id}))
                quote = success(
                    await mcp.call_tool("preview_order", {"expected_version": cart["version"]})
                )
                await reject(
                    db,
                    owner,
                    mcp,
                    "replace_cart_item",
                    {
                        "old_dish_id": safe.id,
                        "new_dish_id": incompatible.id,
                        "expected_version": cart["version"],
                    },
                    "ALLERGEN_CONFLICT",
                )
                placed = success(
                    await mcp.call_tool(
                        "place_order", {"confirmation_id": quote["confirmation_id"]}
                    )
                )
                assert placed["items"][0]["dish_id"] == safe.id

    asyncio.run(run())
