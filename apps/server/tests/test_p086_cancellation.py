import asyncio
from datetime import timedelta
from uuid import uuid4

import httpx2
from live_http import live_server
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers, owner_token
from test_genie import PATH, new_conversation, payload, stream
from test_orders import ManualClock, make_app, order_state

from twiggy.mcp_smoke import mint


def test_questions_and_voice_require_the_owned_cancel_control(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        clock = ManualClock()
        app = make_app(database_url, clock)
        async with (
            live_server(app) as origin,
            httpx2.AsyncClient(base_url=origin, trust_env=False) as http,
        ):
            app.state.genie.settings.genie_mcp_url = f"{origin}/mcp"
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            foreign = await mint(http)
            room = await new_conversation(http, token)

            async def next_order() -> str:
                prepared = await stream(http, token, room, "Order something spicy under ₹500")
                assert payload(prepared, "confirmation_required")
                order = payload(await stream(http, token, room, "yes"), "order_placed")
                return str(order["order_id"])

            async def speak(text: str) -> str:
                response = await http.post(
                    f"{PATH}/{room}/messages",
                    headers=headers(token),
                    json={"request_id": str(uuid4()), "text": text, "source": "voice"},
                )
                return response.raise_for_status().text

            async def cancel(identity: str, bearer: str) -> httpx2.Response:
                return await http.post(f"/api/orders/{identity}/cancel", headers=headers(bearer))

            first = await next_order()
            before = order_state(db, owner)
            for text in (
                "Cancel my order?",
                "cancel my order?!",
                "Order cancel kar do?!",
                "Order cancel kar do！？",
                "Should I cancel my order",
            ):
                question = await stream(http, token, room, text)
                assert payload(question, "clarification_required")
                assert order_state(db, owner) == before
            assert "Cancel order" in await speak("Cancel my order?")
            assert order_state(db, owner) == before
            assert first in await speak("Order cancel kar do")
            assert order_state(db, owner) == before
            assert (await cancel(first, foreign)).status_code == 404
            assert order_state(db, owner) == before
            assert (await cancel(first, token)).raise_for_status().json()["status"] == "CANCELLED"
            cancelled = order_state(db, owner)
            assert len(cancelled.events) == len(before.events) + 1
            assert (await cancel(first, token)).raise_for_status().json()["status"] == "CANCELLED"
            assert order_state(db, owner) == cancelled

            second = await next_order()
            assert second in await speak("Order cancel kar do")
            before = order_state(db, owner)
            clock.now += timedelta(minutes=3)
            late = await cancel(second, token)
            assert late.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"
            assert order_state(db, owner) == before

    asyncio.run(run())
