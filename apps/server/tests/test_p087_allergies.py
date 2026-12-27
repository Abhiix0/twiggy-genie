import asyncio

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers, owner_token
from test_genie import PATH, new_conversation, payload, server, stream
from test_orders import order_state

from twiggy.genie_policy import read_allergen_exclusions
from twiggy.genie_state import ConversationState
from twiggy.mcp_smoke import mint


@pytest.mark.parametrize(
    "statement",
    (
        "Mujhe dairy se allergy hai",
        "I cannot eat dairy",
        "I can't have milk",
        "I have a dairy allergy",
    ),
)
def test_allergy_declarations_tighten_search_and_checkout(
    database_url: SecretStr, db: Engine, statement: str
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            await stream(http, token, room, "Show me biryani restaurants")
            await stream(http, token, room, statement)
            history = (
                (await http.get(f"{PATH}/{room}", headers=headers(token))).raise_for_status().json()
            )
            assert history["conversation"]["constraints"]["exclude_allergens"] == ["dairy"]
            assert not history["recommendations"]
            await stream(http, token, room, "add the third one")
            assert order_state(db, owner) == before
            choices = payload(
                await stream(http, token, room, "Show me biryani restaurants"), "recommendations"
            )
            assert choices["items"] and all("dairy" not in d["allergens"] for d in choices["items"])
            added = payload(await stream(http, token, room, "add the first one"), "cart_updated")
            assert added["items"][0]["dish"]["dish_id"] == choices["items"][0]["dish_id"]
            preview = payload(await stream(http, token, room, "checkout"), "confirmation_required")
            assert all("dairy" not in d["allergens"] for d in preview["quote"]["items"])
            assert not order_state(db, owner).orders
            assert payload(await stream(http, token, room, "yes"), "order_placed")

    asyncio.run(run())


@pytest.mark.parametrize(
    "phrase", ("I do not have a dairy allergy", "I have no dairy allergy", "No more than ₹200")
)
def test_negated_allergy_or_price_wording_does_not_add_a_food_exclusion(phrase: str) -> None:
    assert read_allergen_exclusions(phrase.casefold(), None) == (set(), None)


@pytest.mark.parametrize(
    "phrases",
    [
        ("Mujhe dinner bina paneer ke dikhao", "chicken nahi", "chicken nahi"),
        ("chicken nahi", "Mujhe dinner bina paneer ke dikhao"),
        ("Mujhe dinner bina paneer ke dikhao aur chicken nahi",),
    ],
)
def test_vegetarian_resolution_keeps_other_unsupported_ingredients(
    database_url: SecretStr, db: Engine, phrases: tuple[str, ...]
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            for phrase in phrases:
                assert payload(await stream(http, token, room, phrase), "clarification_required")
            for text in ("Mujhe veg biryani dikhao", "add the third one", "checkout"):
                assert payload(await stream(http, token, room, text), "clarification_required")
                assert order_state(db, owner) == before
            history = (
                (await http.get(f"{PATH}/{room}", headers=headers(token))).raise_for_status().json()
            )
            assert not history["recommendations"]
            await stream(http, token, room, "clear my request constraints")
            assert payload(
                await stream(http, token, room, "Mujhe veg biryani dikhao"), "recommendations"
            )["items"]
            assert order_state(db, owner) == before

    asyncio.run(run())


def test_legacy_ingredient_state_preserves_other_constraints() -> None:
    state = ConversationState.model_validate(
        {
            "unverified_ingredient": "paneer",
            "constraints": {"max_total": 200, "exclude_allergens": ["soy"]},
        }
    )
    assert state.model_dump()["unverified_ingredients"] == ["paneer"]
    assert state.constraints.max_total == 200 and set(state.constraints.exclude_allergens) == {
        "soy"
    }
