"""Independent ordering regressions using the existing live fixture and SQL assertions."""

import asyncio

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers, owner_token
from test_genie import PATH, new_conversation, payload, server, stream
from test_orders import order_state

from twiggy.genie_policy import apply_text_constraints, read_allergen_exclusions
from twiggy.genie_state import ConversationState
from twiggy.mcp_smoke import mint


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("No egg/dairy", {"egg", "dairy"}),
        ("I am allergic to egg and also dairy", {"egg", "dairy"}),
        ("Egg and dairy free please", {"egg", "dairy"}),
        ("soy, egg and dairy-free", {"soy", "egg", "dairy"}),
        ("No soy and dairy", {"soy", "dairy"}),
        ("must not contain peanuts or tree nuts", {"peanut", "tree_nut"}),
        ("only if it doesn't contain milk", {"dairy"}),
        ("Does it contain milk?", set()),
        ("I am not allergic to dairy", set()),
        ("egg fried rice with gluten-free sauce", {"gluten"}),
    ],
)
def test_compound_exclusions(message: str, expected: set[str]) -> None:
    blocked, clarify = read_allergen_exclusions(message.casefold(), None)
    assert blocked == expected and not clarify


@pytest.mark.parametrize(
    ("message", "dish", "allergens", "budget"),
    [
        ("Use my delivery address and avoid dairy", "D0079", ["dairy"], None),
        ("Send to my delivery address, no dairy and keep it under ₹200", "D0079", ["dairy"], 200),
        ("Change my address to 200 Market Street, avoid milk", "D0079", ["dairy"], None),
        ("Yes only if it is under ₹500 and does not contain dairy", "D0079", ["dairy"], 500),
        ("No egg/dairy", "D0079", ["dairy", "egg"], None),
        ("Egg and dairy free please", "D0081", ["dairy", "egg"], None),
        ("No dairy, send to my delivery address", "D0079", ["dairy"], None),
    ],
)
def test_restricted_requote(
    database_url: SecretStr,
    db: Engine,
    message: str,
    dish: str,
    allergens: list[str],
    budget: int | None,
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            auth = headers(token)
            room = await new_conversation(http, token)
            (
                await http.post(
                    "/api/cart/items", headers=auth, json={"dish_id": dish, "quantity": 1}
                )
            ).raise_for_status()
            prev = payload(await stream(http, token, room, "checkout"), "confirmation_required")[
                "quote"
            ]
            assert set(prev["items"][0]["allergens"]).intersection(allergens)
            before = order_state(db, owner)
            await stream(http, token, room, message)
            changed = order_state(db, owner)
            view = (await http.get(f"{PATH}/{room}", headers=auth)).raise_for_status().json()
            limits = view["conversation"]["constraints"]
            assert not changed.orders and changed.basket == before.basket
            retry = await stream(http, token, room, "checkout")
            await stream(http, token, room, "yes")
            final = order_state(db, owner)
            assert len(final.orders) == 0
            assert not final.lines and not final.events and final.basket == before.basket
            assert changed.confirmations[0].invalidated_at is not None
            assert len(final.confirmations) == 1
            assert limits["exclude_allergens"] == allergens and limits["max_total"] == budget
            assert not any(e["type"] == "confirmation_required" for e in retry)

    asyncio.run(run())


def test_both_with_an_extra_exclusion() -> None:
    labels, question = read_allergen_exclusions("both and no egg", "nuts")
    assert labels == {"peanut", "tree_nut", "egg"} and question is None


def test_explicit_budget_resolves_the_budget_question(database_url: SecretStr, db: Engine) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            (
                await http.post(
                    "/api/cart/items",
                    headers=headers(token),
                    json={"dish_id": "D1898", "quantity": 1},
                )
            ).raise_for_status()
            await stream(http, token, room, "checkout")
            cond = await stream(http, token, room, "yes only if you can meet my budget")
            assert payload(cond, "clarification_required")
            await stream(http, token, room, "my budget is ₹500")
            assert not order_state(db, owner).orders
            retry = await stream(http, token, room, "checkout")
            assert payload(retry, "confirmation_required")["stage"] == "ordinary"
            await stream(http, token, room, "yes")
            assert len(order_state(db, owner).orders) == 1

    asyncio.run(run())


def test_request_to_avoid_non_veg() -> None:
    state = ConversationState()
    assert apply_text_constraints(state, "No non-veg please") is None
    assert state.constraints.diet == "veg" and state.allergen_clarification is None
    apply_text_constraints(state, "Jain")
    apply_text_constraints(state, "avoid nonveg")
    assert state.constraints.diet == "jain"
