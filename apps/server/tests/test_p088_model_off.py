import asyncio

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import dish, headers, owner_token
from test_genie import PATH, new_conversation, payload, server, stream
from test_orders import order_state

from twiggy.mcp_smoke import mint


@pytest.mark.parametrize("phrase", ["Add two of the first one", "Pehle wale ki do plates add karo"])
def test_portions_use_the_displayed_ordinal(
    database_url: SecretStr, db: Engine, phrase: str
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            found = await stream(http, token, room, "Show me biryani restaurants")
            first = payload(found, "recommendations")["items"][0]
            added = payload(await stream(http, token, room, phrase), "cart_updated")
            (line,) = added["items"]
            assert line["dish"]["dish_id"] == first["dish_id"]
            assert line["quantity"] == 2
            assert added["total_paise"] == 2 * first["price_paise"]
            assert not order_state(db, owner).orders

    asyncio.run(run())


@pytest.mark.parametrize(
    "phrase",
    ["Biryani for two people, 200 per person", "Do logon ke liye biryani, 200 per person dikhao"],
)
def test_per_person_discovery_enforces_the_total(
    database_url: SecretStr, db: Engine, phrase: str
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            events = await stream(http, token, room, phrase)
            picks = payload(events, "recommendations")
            assert picks["portions"] == 2
            assert all(item["price_paise"] * 2 <= 40000 for item in picks["items"])
            history = (await http.get(f"{PATH}/{room}", headers=headers(token))).raise_for_status()
            assert history.json()["conversation"]["constraints"]["max_total"] == 400
            assert not order_state(db, owner).orders
            controls = payload(
                await stream(http, token, room, "Show me biryani restaurants"), "recommendations"
            )
            assert controls["items"]

    asyncio.run(run())


@pytest.mark.parametrize("phrase", ["Yes only if it’s mild", "Haan agar kam spicy hai"])
def test_mild_condition_requires_a_compatible_new_quote(
    database_url: SecretStr, db: Engine, phrase: str
) -> None:
    spicy = dish(db, city="Hyderabad", where=lambda item, _: item.spice_level > 2)
    mild = dish(db, city="Hyderabad", where=lambda item, _: item.spice_level <= 2)

    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            auth = headers(token)
            (
                await http.post("/api/cart/items", headers=auth, json={"dish_id": spicy.id})
            ).raise_for_status()
            assert payload(await stream(http, token, room, "checkout"), "confirmation_required")
            before = order_state(db, owner)
            clarify = payload(await stream(http, token, room, phrase), "clarification_required")
            assert "2/5" in clarify["question"]
            changed = order_state(db, owner)
            assert changed.basket == before.basket
            assert changed.confirmations[0].invalidated_at and not changed.orders
            rejected = await stream(http, token, room, "checkout")
            assert payload(rejected, "error")["code"] == "SPICE_LIMIT_EXCEEDED"
            assert order_state(db, owner) == changed
            await stream(http, token, room, "clear my cart")
            (
                await http.post("/api/cart/items", headers=auth, json={"dish_id": mild.id})
            ).raise_for_status()
            assert payload(await stream(http, token, room, "checkout"), "confirmation_required")
            assert not order_state(db, owner).orders
            assert payload(await stream(http, token, room, "yes"), "order_placed")
            assert len(order_state(db, owner).orders) == 1

    asyncio.run(run())


def test_a_known_limit_does_not_resolve_an_unknown_condition(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            auth = headers(token)
            (
                await http.post("/api/cart/items", headers=auth, json={"dish_id": "D1898"})
            ).raise_for_status()
            assert payload(await stream(http, token, room, "checkout"), "confirmation_required")
            previous = order_state(db, owner)
            conditional = await stream(
                http, token, room, "Yes only if it is under ₹500 and arrives piping hot"
            )
            assert payload(conditional, "clarification_required")
            changed = order_state(db, owner)
            assert changed.basket == previous.basket
            assert changed.confirmations[0].invalidated_at and not changed.orders
            retry = await stream(http, token, room, "checkout")
            assert not any(event["type"] == "confirmation_required" for event in retry)
            assert order_state(db, owner) == changed

    asyncio.run(run())


def test_address_before_restrictions_discards_stale_cards(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            search = "Show me biryani restaurants"
            before = order_state(db, owner)
            original = payload(await stream(http, token, room, search), "recommendations")
            assert original["items"][2]["dish_id"] == "D0079"
            assert "dairy" in original["items"][2]["allergens"]
            await stream(
                http, token, room, "Send to my delivery address, no dairy and keep it under ₹200"
            )
            choices = payload(await stream(http, token, room, search), "recommendations")
            assert choices["items"] == []
            for text in ("add the third one", "checkout", "yes"):
                await stream(http, token, room, text)
                assert order_state(db, owner) == before
            await stream(http, token, room, "Actually change my budget to ₹300")
            safe = payload(await stream(http, token, room, search), "recommendations")["items"]
            assert safe and all(
                item["price_paise"] <= 30000 and "dairy" not in item["allergens"] for item in safe
            )
            assert payload(await stream(http, token, room, "Add the first one"), "cart_updated")
            assert payload(await stream(http, token, room, "Checkout"), "confirmation_required")
            assert not order_state(db, owner).orders
            assert payload(await stream(http, token, room, "Yes"), "order_placed")
            assert len(order_state(db, owner).orders) == 1

    asyncio.run(run())
