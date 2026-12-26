import asyncio
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers
from test_genie import PATH, new_conversation, payload, server, stream
from test_mcp import owner_token
from test_orders import order_state

from twiggy.mcp_smoke import connect, mint, success


def test_cancellation_resolves_exact_ids_or_one_owned_candidate(
    database_url: SecretStr, db: Engine
) -> None:
    async def verify() -> None:
        async with server(database_url, None) as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=900)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            empty = await stream(http, token, room, "Cancel my order")
            assert payload(empty, "clarification_required")

            async def place() -> str:
                events = await stream(http, token, room, "Order something spicy under ₹500")
                assert payload(events, "confirmation_required")
                placed = payload(await stream(http, token, room, "Yes"), "order_placed")
                return str(placed["order_id"])

            first = await place()
            second = await place()
            before = order_state(db, owner)
            for invalid in ("0" * 36, first[:15], f"{first} and {second}", str(uuid4())):
                denied = await stream(http, token, room, f"Cancel order {invalid}")
                assert not any(event["type"] == "order_status" for event in denied)
                assert order_state(db, owner) == before
            ambiguous = await stream(http, token, room, "Cancel my order")
            assert payload(ambiguous, "clarification_required")
            assert order_state(db, owner) == before

            stranger = await mint(http)
            stranger_id, _ = owner_token(db, stranger)
            stranger_before = order_state(db, stranger_id)
            denied = await stream(
                http, stranger, await new_conversation(http, stranger), f"Cancel order {first}"
            )
            assert payload(denied, "error")["code"] == "NOT_FOUND"
            assert (
                order_state(db, owner) == before and order_state(db, stranger_id) == stranger_before
            )

            cancelled = payload(
                await stream(http, token, room, f"Cancel order {first}"), "order_status"
            )
            assert (cancelled["order_id"], cancelled["status"]) == (first, "CANCELLED")
            cancelled = payload(await stream(http, token, room, "Cancel my order"), "order_status")
            assert (cancelled["order_id"], cancelled["status"]) == (second, "CANCELLED")
            after = order_state(db, owner)
            repeat = await stream(http, token, room, f"Cancel order {second}")
            assert payload(repeat, "order_status")["status"] == "CANCELLED"
            assert order_state(db, owner) == after

    asyncio.run(verify())


def test_single_displayed_card_is_the_only_reference_after_reload(
    database_url: SecretStr, db: Engine
) -> None:
    async def verify() -> None:
        async with server(database_url, None) as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1200)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            order = await stream(http, token, room, "Order something spicy under ₹1000")
            shown = payload(order, "recommendations")
            assert len(shown["items"]) == 1 and shown["portions"] == 1
            identity = shown["items"][0]["dish_id"]
            assert (
                payload(order, "confirmation_required")["quote"]["items"][0]["dish_id"] == identity
            )
            history = await http.get(f"{PATH}/{room}", headers=headers(token))
            assert history.json()["recommendations"] == shown["items"]
            before = order_state(db, owner)
            missing = await stream(http, token, room, "Add the second one")
            assert payload(missing, "clarification_required")
            assert order_state(db, owner) == before

            url = str(http.base_url).rstrip("/") + "/mcp"
            async with connect(url, token) as client:
                success(
                    await client.call_tool("update_cart_item", {"dish_id": identity, "quantity": 2})
                )
            history = await http.get(f"{PATH}/{room}", headers=headers(token))
            assert history.json()["recommendations"] == []
            before = order_state(db, owner)
            stale = await stream(http, token, room, "Add the first one")
            assert payload(stale, "clarification_required")
            assert order_state(db, owner) == before

    asyncio.run(verify())
