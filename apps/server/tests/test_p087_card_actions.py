import asyncio
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers, owner_token
from test_genie import PATH, new_conversation, server, stream
from test_orders import order_state

from twiggy.mcp_smoke import mint


def test_stale_card_submission_is_rejected_before_creating_a_turn(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            auth = headers(token)
            await stream(http, token, room, "Show me biryani restaurants")
            shown = (await http.get(f"{PATH}/{room}", headers=auth)).raise_for_status().json()
            assert "dairy" in shown["recommendations"][2]["allergens"]
            await stream(http, token, room, "No dairy, keep it under ₹200 within my current quota")
            before = (await http.get(f"{PATH}/{room}", headers=auth)).raise_for_status().json()
            basket = order_state(db, owner)
            rejected = await http.post(
                f"{PATH}/{room}/messages",
                headers=auth,
                json={
                    "text": "Add the third one",
                    "request_id": str(uuid4()),
                    "expected_version": shown["conversation"]["version"],
                },
            )
            assert rejected.status_code == 409
            assert rejected.json()["error"]["code"] == "CONVERSATION_VERSION_CONFLICT"
            assert order_state(db, owner) == basket
            assert (
                await http.get(f"{PATH}/{room}", headers=auth)
            ).raise_for_status().json() == before

    asyncio.run(run())
