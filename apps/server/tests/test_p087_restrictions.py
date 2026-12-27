import asyncio

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers, owner_token
from test_genie import PATH, new_conversation, payload, server, stream
from test_orders import order_state

from twiggy.mcp_smoke import mint

SEARCH = "Show me biryani restaurants"


@pytest.mark.parametrize(
    ("message", "resume", "cap"),
    [
        ("No dairy, keep it under ₹200 within my current quota", None, 200),
        ("No dairy, show me biryani restaurants within my current quota", "food budget", None),
        ("No dairy, show me biryani restaurants within my current quota", "AI quota", None),
        ("No dairy, send to my delivery address", None, None),
        ("No dairy, change my address to 200 Market Street", None, None),
        ("No dairy, show my AI quota under 200 tokens", None, None),
    ],
)
def test_address_and_quota_preserve_restrictions_before_returning(
    database_url: SecretStr, db: Engine, message: str, resume: str | None, cap: int | None
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            original = payload(await stream(http, token, room, SEARCH), "recommendations")["items"]
            assert "dairy" in original[2]["allergens"]
            before = order_state(db, owner)
            await stream(http, token, room, message)
            history = (
                (await http.get(f"{PATH}/{room}", headers=headers(token))).raise_for_status().json()
            )
            constraints = history["conversation"]["constraints"]
            assert constraints["exclude_allergens"] == ["dairy"]
            assert constraints["max_total"] == cap
            assert not history["recommendations"]
            assert order_state(db, owner) == before
            if resume:
                reply = await stream(http, token, room, resume)
                assert all(
                    event["type"] not in {"order_placed", "confirmation_required"}
                    for event in reply
                )
                assert order_state(db, owner) == before
                if resume == "food budget":
                    cards = payload(reply, "recommendations")["items"]
                    assert cards and all("dairy" not in card["allergens"] for card in cards)
                    return
            for prompt in ("add the third one", "checkout", "yes"):
                await stream(http, token, room, prompt)
                assert order_state(db, owner) == before

    asyncio.run(run())


def test_compound_nut_clarification_survives_reload_and_cuisine_switch(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            await stream(http, token, room, SEARCH)
            events = await stream(
                http,
                token,
                room,
                "Find Jain food without dairy, soy and nuts under ₹200 within 25 minutes",
            )
            questions = [event for event in events if event["type"] == "clarification_required"]
            assert len(questions) == 1 and "tree nuts" in questions[0]["payload"]["question"]
            await stream(http, token, room, "dono")
            await stream(http, token, room, "Show me Chinese restaurants")
            history = (
                (await http.get(f"{PATH}/{room}", headers=headers(token))).raise_for_status().json()
            )
            assert history["conversation"]["constraints"] == {
                "diet": "jain",
                "exclude_allergens": ["dairy", "peanut", "soy", "tree_nut"],
                "max_eta_minutes": 25,
                "max_total": 200,
            }
            assert not history["recommendations"]
            await stream(http, token, room, "Add the third one")
            assert order_state(db, owner) == before

    asyncio.run(run())


@pytest.mark.parametrize(
    ("condition", "cap", "excluded"),
    [
        ("haan agar dairy nahi hai", None, ["dairy"]),
        ("haan agar ₹200 ke andar hai", 200, []),
        ("haan agar no dairy", None, ["dairy"]),
        ("haan lekin dairy nahi", None, ["dairy"]),
        ("yes only if it is under ₹200", 200, []),
    ],
)
def test_conditional_checkout_keeps_the_new_limit_for_the_next_quote(
    database_url: SecretStr, db: Engine, condition: str, cap: int | None, excluded: list[str]
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            await stream(http, token, room, SEARCH)
            await stream(http, token, room, "add the third one")
            quote = payload(await stream(http, token, room, "checkout"), "confirmation_required")
            assert quote["quote"]["total_paise"] > 20_000
            assert "dairy" in quote["quote"]["items"][0]["allergens"]
            before = order_state(db, owner)
            await stream(http, token, room, condition)
            revoked = order_state(db, owner)
            assert revoked.confirmations[0].invalidated_at is not None
            assert not revoked.orders and revoked.basket == before.basket
            history = (
                (await http.get(f"{PATH}/{room}", headers=headers(token))).raise_for_status().json()
            )
            limits = history["conversation"]["constraints"]
            assert limits["max_total"] == cap and limits["exclude_allergens"] == excluded
            invalid = await stream(
                http, token, room, approval={"preview_id": quote["preview_id"], "action": "approve"}
            )
            assert payload(invalid, "error")["code"] == "APPROVAL_REQUIRED"
            for prompt in ("checkout", "yes"):
                result = await stream(http, token, room, prompt)
                assert payload(result, "error")
                assert order_state(db, owner) == revoked
            await stream(http, token, room, "clear my cart")
            await stream(http, token, room, "Clear my cuisine filter")
            foods = payload(await stream(http, token, room, "Mujhe veg dikhao"), "recommendations")[
                "items"
            ]
            assert foods and all(
                (cap is None or food["price_paise"] <= cap * 100)
                and not set(food["allergens"]).intersection(excluded)
                for food in foods
            )
            await stream(http, token, room, "add the first one")
            assert payload(await stream(http, token, room, "checkout"), "confirmation_required")
            assert payload(await stream(http, token, room, "yes"), "order_placed")
            assert len(order_state(db, owner).orders) == 1

    asyncio.run(run())
