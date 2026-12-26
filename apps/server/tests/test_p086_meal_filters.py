import asyncio

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers, owner_token
from test_genie import PATH, new_conversation, payload, server, stream
from test_orders import order_state

from twiggy.mcp_smoke import mint


@pytest.mark.parametrize(
    ("message", "period", "dish"),
    [
        ("Mujhe dinner mein dosa chahiye", "dinner", "dosa"),
        ("Mujhe 500 ke andar dinner ke liye paneer dikhao", "dinner", "paneer"),
        ("Mujhe breakfast mein idli dikhao", "breakfast", "idli"),
        ("Mujhe lunch mein biryani dikhao", "lunch", "biryani"),
        ("Mujhe evening snacks mein chaat dikhao", "evening", "chaat"),
        ("Mujhe late-night mein dosa dikhao", "late_night", "dosa"),
    ],
)
def test_named_meals_use_current_eligible_dishes(
    database_url: SecretStr, db: Engine, message: str, period: str, dish: str
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            result = await stream(http, token, room, message)
            cards = payload(result, "recommendations")["items"]
            live = await http.get(
                "/api/meal-recommendations",
                params={"period": period, "dish_query": dish},
                headers=headers(token),
            )
            if "500" not in message:
                assert [item["dish_id"] for item in cards] == [
                    item["dish_id"] for item in live.raise_for_status().json()["items"]
                ]
            assert all(dish in card["name"].casefold() for card in cards)
            if not cards:
                assert "alternatives" in payload(result, "clarification_required")["question"]
            assert order_state(db, owner) == before

    asyncio.run(run())


def test_ambiguous_nuts_and_confirmed_allergens_restrict_meal_cards(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="veg", allergens=["egg"], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            dairy = await stream(http, token, room, "Mujhe dinner bina dairy ke dikhao")
            assert payload(dairy, "recommendations")["items"]
            unknown = await stream(
                http, token, room, "Mujhe 500 ke andar dinner chahiye bina nuts ke"
            )
            assert "dono" in payload(unknown, "clarification_required")["question"]
            assert not (await http.get(f"{PATH}/{room}", headers=headers(token))).json()[
                "recommendations"
            ]
            assert order_state(db, owner) == before
            confirmed = await stream(http, token, room, "dono")
            cards = payload(confirmed, "recommendations")["items"]
            assert cards and all(
                card["price_paise"] <= 50_000
                and card["veg_type"] == "veg"
                and not {"dairy", "peanut", "tree_nut", "egg"}.intersection(card["allergens"])
                for card in cards
            )
            assert order_state(db, owner) == before
            picked = await stream(http, token, room, "Pehle wala add kar do")
            assert (
                payload(picked, "cart_updated")["items"][0]["dish"]["dish_id"]
                == cards[0]["dish_id"]
            )
            assert not order_state(db, owner).orders

    asyncio.run(run())


def test_unknown_ingredient_stays_blocked_until_user_chooses_supported_diet(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            for message in (
                "Mujhe biryani chahiye chicken nahi",
                "Pehle wala add kar do",
                "checkout",
            ):
                result = await stream(http, token, room, message)
                assert "cannot verify" in payload(result, "clarification_required")["question"]
                assert order_state(db, owner) == before
            cards = payload(
                await stream(http, token, room, "Mujhe veg biryani dikhao"), "recommendations"
            )["items"]
            assert cards and all(card["veg_type"] == "veg" for card in cards)
            assert order_state(db, owner) == before

    asyncio.run(run())


def test_unlisted_ingredient_is_not_forgotten_on_a_later_named_meal(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            for message in (
                "Mujhe dinner chahiye paneer nahi",
                "Mujhe dinner mein paneer dikhao",
                "Add the first one",
                "checkout",
            ):
                result = await stream(http, token, room, message)
                assert "cannot verify" in payload(result, "clarification_required")["question"]
                assert not any(event["type"] == "recommendations" for event in result)
                assert order_state(db, owner) == before
            await stream(http, token, room, "clear my request constraints")
            result = await stream(http, token, room, "Mujhe dinner mein paneer dikhao")
            assert payload(result, "recommendations")["items"]
            assert order_state(db, owner) == before

    asyncio.run(run())
