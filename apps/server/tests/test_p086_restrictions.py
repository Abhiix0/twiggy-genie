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
    ("initial", "change", "after", "eta", "diet"),
    [
        ("", "Mujhe veg biryani dikhao 200 ke andar lekin dairy nahi", SEARCH, None, "veg"),
        (SEARCH, "dairy nahi chahiye lekin 200 ke andar", "", None, None),
        (
            "",
            "Mujhe biryani 200 ke andar aur 20 minutes ke andar dikhao, lekin dairy nahi",
            "",
            20,
            None,
        ),
    ],
)
def test_mixed_restrictions_persist_before_clarification(
    database_url: SecretStr,
    db: Engine,
    initial: str,
    change: str,
    after: str,
    eta: int | None,
    diet: str | None,
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            if initial:
                assert payload(await stream(http, token, room, initial), "recommendations")["items"]
                assert order_state(db, owner) == before
            reply = await stream(http, token, room, change)
            assert payload(reply, "clarification_required")
            saved = (
                (await http.get(f"{PATH}/{room}", headers=headers(token))).raise_for_status().json()
            )
            assert not saved["recommendations"]
            assert saved["recommendation_portions"] == 1
            rule = saved["conversation"]["constraints"]
            assert rule["max_total"] == 200 and rule["max_eta_minutes"] == eta
            assert rule["exclude_allergens"] == ["dairy"] and rule["diet"] == diet
            assert order_state(db, owner) == before
            if after:
                events = await stream(http, token, room, after)
                cards = payload(events, "recommendations")["items"]
                assert all(
                    d["price_paise"] <= 20_000 and "dairy" not in d["allergens"] for d in cards
                )
                assert order_state(db, owner) == before
            for message in ("add the third one", "checkout", "yes"):
                events = await stream(http, token, room, message)
                assert all(
                    event["type"] not in {"order_placed", "confirmation_required"}
                    for event in events
                )
                assert order_state(db, owner) == before

    asyncio.run(run())


def test_new_restriction_revokes_an_incompatible_current_quote(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            await stream(http, token, room, SEARCH)
            await stream(http, token, room, "add the first one")
            quote = payload(await stream(http, token, room, "checkout"), "confirmation_required")
            before = order_state(db, owner)
            assert len(before.confirmations) == 1
            cap = quote["quote"]["total_paise"] // 100 - 1
            await stream(http, token, room, f"{cap} ke andar lekin dairy nahi")
            revoked = order_state(db, owner)
            assert revoked.basket == before.basket
            assert revoked.confirmations[0].invalidated_at is not None
            assert not revoked.orders and not revoked.events
            for text in ("checkout", "yes"):
                result = await stream(http, token, room, text)
                assert payload(result, "error")
                assert order_state(db, owner) == revoked
            result = await stream(
                http, token, room, approval={"preview_id": quote["preview_id"], "action": "approve"}
            )
            assert payload(result, "error")["code"] == "APPROVAL_REQUIRED"
            assert order_state(db, owner) == revoked

    asyncio.run(run())
