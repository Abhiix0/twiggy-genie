import asyncio
from pathlib import Path
from typing import Literal

import pytest
from pydantic import SecretStr
from test_genie import server

from twiggy.eval_score import Oracle
from twiggy.mcp_smoke import connect, mint, success
from twiggy.values import City, Cuisine


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_complete_catalogue_against_source_over_official_mcp(
    database_url: SecretStr, mode: Literal["legacy", "modern"]
) -> None:
    oracle = Oracle(Path(__file__).resolve().parents[3] / "data" / "twiggy_genie_v1")

    async def verify() -> None:
        checked_menus = checked_dishes = closed = searches = 0
        async with server(database_url, None) as http:
            target = str(http.base_url).rstrip("/") + "/mcp"
            for city in City:
                token = await mint(http, city=city, diet="nonveg", allergens=[])
                async with connect(target, token, mode=mode) as client:
                    for cuisine in Cuisine:
                        for filtered in (False, True):
                            filters = (
                                {
                                    "max_price": 350,
                                    "min_rating": 4,
                                    "min_dish_rating": 3.8,
                                    "max_eta_minutes": 35,
                                    "diet": "veg",
                                    "exclude_allergens": ["dairy", "peanut"],
                                    "max_spice_level": 3,
                                }
                                if filtered
                                else {}
                            )
                            page = success(
                                await client.call_tool(
                                    "search_restaurants",
                                    {"cuisine": cuisine, "limit": 50, **filters},
                                )
                            )
                            expected: dict[str, int] = {}
                            for dish in oracle.dishes.values():
                                restaurant = oracle.restaurants[dish["restaurant_id"]]
                                if (
                                    restaurant["city"],
                                    restaurant["cuisine"],
                                    restaurant["is_open"],
                                ) != (
                                    city,
                                    cuisine,
                                    True,
                                ):
                                    continue
                                if filtered and (
                                    dish["price"] > 350
                                    or restaurant["rating"] < 4
                                    or dish["rating"] < 3.8
                                    or oracle.eta(dish, city) > 35
                                    or dish["veg_type"] != "veg"
                                    or dish["spice_level"] > 3
                                    or set(dish["allergens"]) & {"dairy", "peanut"}
                                ):
                                    continue
                                rid = restaurant["id"]
                                expected[rid] = expected.get(rid, 0) + 1
                            assert page["total_count"] == len(expected)
                            assert not page["has_more"]
                            assert {
                                row["restaurant_id"]: row["eligible_dish_count"]
                                for row in page["items"]
                            } == expected
                            searches += 1
                    for rid, restaurant in oracle.restaurants.items():
                        if restaurant["city"] != city:
                            continue
                        response = success(
                            await client.call_tool("get_menu", {"restaurant_id": rid, "limit": 50})
                        )
                        rows = response["menu"]["items"]
                        assert len(rows) == len({row["dish_id"] for row in rows}) == 25
                        assert response["menu"]["total_count"] == 25
                        for row in rows:
                            dish = oracle.dishes[row["dish_id"]]
                            assert (row["restaurant_id"], dish["restaurant_id"]) == (rid, rid)
                            assert (row["price"], row["price_paise"]) == (
                                dish["price"],
                                dish["price"] * 100,
                            )
                            assert row["eta_minutes"] == oracle.eta(dish, city)
                            assert row["available"] == restaurant["is_open"]
                            assert set(row["allergens"]) == set(dish["allergens"])
                            assert (row["veg_type"], row["jain_friendly"]) == (
                                dish["veg_type"],
                                dish["jain_friendly"],
                            )
                            checked_dishes += 1
                        checked_menus += 1
                        if not restaurant["is_open"]:
                            before = success(await client.call_tool("view_cart", {}))
                            rejected = await client.call_tool(
                                "add_to_cart", {"dish_id": rows[0]["dish_id"]}
                            )
                            assert rejected.is_error and rejected.structured_content
                            assert (
                                rejected.structured_content["error"]["code"] == "RESTAURANT_CLOSED"
                            )
                            assert success(await client.call_tool("view_cart", {})) == before
                            closed += 1
        assert (searches, checked_menus, checked_dishes, closed) == (96, 120, 3000, 9)

    asyncio.run(verify())
