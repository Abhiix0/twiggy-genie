import asyncio
from datetime import timedelta
from typing import Literal
from uuid import UUID

import httpx2
import pytest
from live_http import live_server
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from starlette.testclient import TestClient
from test_commerce import dish, evaluator, headers, owner_token
from test_genie import new_conversation, payload, stream
from test_orders import ManualClock, add, confirm, make_app, order_state, place, preview

from twiggy.mcp_smoke import connect, mint, success
from twiggy.order_models import Order


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_delivered_memory_at_deadline_without_tracking_or_duplicate_events(
    database_url: SecretStr, db: Engine, mode: Literal["legacy", "modern"]
) -> None:
    async def run() -> None:
        clock = ManualClock()
        app = make_app(database_url, clock)
        async with (
            live_server(app) as origin,
            httpx2.AsyncClient(base_url=origin, trust_env=False) as http,
        ):
            app.state.genie.settings.genie_mcp_url = f"{origin}/mcp"
            token, stranger = await mint(http, budget=1000), await mint(http, budget=1000)
            owner, _ = owner_token(db, token)
            chosen = dish(
                db, where=lambda item, _: item.veg_type == "veg" and "peanut" not in item.allergens
            )
            async with connect(origin + "/mcp", token, mode=mode) as mcp:

                async def place() -> str:
                    success(await mcp.call_tool("add_to_cart", {"dish_id": chosen.id}))
                    quote = success(await mcp.call_tool("preview_order", {}))
                    order = success(
                        await mcp.call_tool(
                            "place_order", {"confirmation_id": quote["confirmation_id"]}
                        )
                    )
                    return str(order["order_id"])

                delivered = await place()
                cancelled = await place()
                success(await mcp.call_tool("cancel_order", {"order_id": cancelled}))
                with Session(db) as session:
                    row = session.get(Order, UUID(delivered))
                    assert row is not None
                    due = row.delivered_due_at
                before = order_state(db, owner)
                for offset in (-1, 0, 1):
                    clock.now = due + timedelta(microseconds=offset)
                    expected = None if offset < 0 else chosen.id
                    rest = await http.get("/api/meal-recommendations", headers=headers(token))
                    mcp_result = success(await mcp.call_tool("meal_recommendations", {}))
                    assert rest.raise_for_status().json() == mcp_result
                    assert mcp_result["usual_id"] == expected
                    assert [i["previous_orders"] for i in mcp_result["favourites"]] == (
                        [] if offset < 0 else [1]
                    )
                    assert order_state(db, owner) == before
                foreign = await http.get("/api/meal-recommendations", headers=headers(stranger))
                assert foreign.raise_for_status().json()["usual_id"] is None
                assert (
                    await http.get(f"/api/orders/{delivered}/events", headers=headers(stranger))
                ).status_code == 404

            room = await new_conversation(http, token)
            prepared = await stream(http, token, room, "Order my usual")
            assert (
                payload(prepared, "confirmation_required")["quote"]["items"][0]["dish_id"]
                == chosen.id
            )
            assert order_state(db, owner).orders == before.orders
            assert payload(await stream(http, token, room, "yes"), "order_placed")
            assert len(order_state(db, owner).orders) == len(before.orders) + 1

    asyncio.run(run())


def test_older_eligible_deliveries_outside_history_window_do_not_break_a_tie(
    database_url: SecretStr, db: Engine
) -> None:
    clock = ManualClock()
    one = dish(db, where=lambda item, _: item.veg_type == "veg" and item.price_paise <= 100_000)
    two = dish(
        db,
        where=lambda item, _: (
            item.restaurant_id == one.restaurant_id
            and item.id != one.id
            and item.veg_type == "veg"
            and item.price_paise <= 100_000
        ),
    )
    with TestClient(make_app(database_url, clock)) as client:
        token = evaluator(client, diet="veg", budget=1000)
        owner, _ = owner_token(db, token)
        for chosen in (one, *[one, two] * 12):
            add(client, token, chosen.id)
            quote = preview(client, token)["confirmation_id"]
            confirm(client, token, quote).raise_for_status()
            place(client, token, quote).raise_for_status()
            clock.now += timedelta(minutes=90)
        before = order_state(db, owner)
        picks = (
            client.get("/api/meal-recommendations", headers=headers(token))
            .raise_for_status()
            .json()
        )
        assert len(before.orders) == 25
        assert picks["usual_id"] is None
        assert {card["dish_id"]: card["previous_orders"] for card in picks["favourites"]} == {
            one.id: 12,
            two.id: 12,
        }
        assert order_state(db, owner) == before
