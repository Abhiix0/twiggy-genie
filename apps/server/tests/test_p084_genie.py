import asyncio
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers, owner_token
from test_genie import PATH, new_conversation, payload, server, stream
from test_orders import order_state

from twiggy.genie_mcp import McpBridge
from twiggy.genie_provider import Payload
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


def test_cuisine_switch_and_food_quota_resume_without_a_provider(database_url: SecretStr) -> None:
    async def verify() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=500)
            room = await new_conversation(http, token)
            await stream(http, token, room, "Avoid peanuts and tree nuts")
            chinese = await stream(http, token, room, "Show me Chinese restaurants")
            assert payload(chinese, "recommendations")["items"] == []
            ambiguous = await stream(
                http, token, room, "biryani restaurants within my current quota"
            )
            assert "food budget" in payload(ambiguous, "clarification_required")["question"]
            resolved = await stream(http, token, room, "Food budget")
            matches = payload(resolved, "recommendations")["items"]
            assert matches and all("biryani" in row["name"].casefold() for row in matches)
            follow_up = await stream(http, token, room, "Something spicy under ₹500")
            spicy = payload(follow_up, "recommendations")["items"]
            assert spicy and all(
                "biryani" in row["name"].casefold()
                and row["spice_level"] >= 3
                and not {"peanut", "tree_nut"} & set(row["allergens"])
                for row in spicy
            )
            await stream(http, token, room, "Clear my cuisine filter")
            again = await stream(http, token, room, "Something spicy under ₹500")
            assert any(
                "biryani" not in row["name"].casefold()
                for row in payload(again, "recommendations")["items"]
            )

    asyncio.run(verify())


def test_unavailable_named_requests_and_conflicts_never_add_alternatives(
    database_url: SecretStr,
) -> None:
    async def verify() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Pune", diet="nonveg", allergens=["egg"], budget=500)
            room = await new_conversation(http, token)
            auth = headers(token)
            for message, phrase in (
                (
                    "Order from Kitchen That Does Not Exist, whatever they recommend",
                    "could not find",
                ),
                ("Order ten paneer biryanis for the office", "10 portions"),
                ("Egg fried rice please", "egg exclusion"),
            ):
                result = await stream(http, token, room, message)
                assert phrase in payload(result, "text_delta")["delta"]
                cards = payload(result, "recommendations")["items"]
                assert all("egg" not in dish["allergens"] for dish in cards)
                basket = (await http.get("/api/cart", headers=auth)).json()
                assert not basket["items"]
                assert not (await http.get("/api/orders", headers=auth)).json()["items"]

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
            stranger = await mint(http)
            preview_id = payload(order, "confirmation_required")["preview_id"]
            denied = await http.post(
                f"{PATH}/{room}/approve",
                headers=headers(stranger),
                json={"preview_id": preview_id, "action": "approve", "request_id": str(uuid4())},
            )
            assert denied.status_code == 404
            assert order_state(db, owner) == before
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


def test_disconnected_cart_write_recovers_committed_quantity_without_replay(
    database_url: SecretStr, db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def verify() -> None:
        stored = asyncio.Event()
        call = McpBridge.call

        async def lose_reply(bridge: McpBridge, name: str, args: Payload) -> Payload:
            result = await call(bridge, name, args)
            if name == "update_cart_item":
                stored.set()
                await asyncio.Future()
            return result

        monkeypatch.setattr(McpBridge, "call", lose_reply)
        async with server(database_url, None) as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=900)
            owner, _ = owner_token(db, token)
            auth = headers(token)
            room = await new_conversation(http, token)
            await stream(http, token, room, "Show me biryani restaurants under ₹900")
            added = await stream(http, token, room, "Add the first one")
            cart = payload(added, "cart_updated")
            async with http.stream(
                "POST",
                f"{PATH}/{room}/messages",
                headers=auth,
                json={"text": "Make it two instead", "request_id": str(uuid4())},
            ) as response:
                assert response.status_code == 200
                async with asyncio.timeout(5):
                    await stored.wait()
            async with asyncio.timeout(8):
                while True:
                    history = (await http.get(f"{PATH}/{room}", headers=auth)).json()
                    if history["turns"][-1]["status"] != "running":
                        break
                    await asyncio.sleep(0.05)
            authoritative = (await http.get("/api/cart", headers=auth)).json()
            assert authoritative["items"][0]["quantity"] == 2
            assert authoritative["version"] == cart["version"] + 1
            before = order_state(db, owner)
            recovered = await stream(http, token, room, "Another portion")
            assert payload(recovered, "cart_updated")["items"][0]["quantity"] == 2
            assert order_state(db, owner) == before and not before.orders

    asyncio.run(verify())
