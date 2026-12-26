import asyncio

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from test_commerce import headers, owner_token
from test_genie import new_conversation, payload, server, stream
from test_orders import order_state

from twiggy.mcp_smoke import mint


@pytest.mark.parametrize(
    ("quantity", "budget", "questions", "approve"),
    [
        (
            1,
            1000,
            (
                "yes? ",
                "haan?!",
                "haan!?",
                "haan？",
                "Haan, order kar do?!",
                "Should I approve this order",
            ),
            "Yes!",
        ),
        (
            2,
            500,
            ("Budget se zyada kharch approve kar do?", "Approve budget?!"),
            "Budget se zyada kharch approve kar do!",
        ),
        (
            8,
            3000,
            ("Mehenge order ko approve kar do?", "Approve high value！？"),
            "Mehenge order ko approve kar do!",
        ),
    ],
)
def test_approval_questions_leave_the_current_stage_and_commerce_state_intact(
    database_url: SecretStr,
    db: Engine,
    quantity: int,
    budget: int,
    questions: tuple[str, ...],
    approve: str,
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=budget)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            response = await http.post(
                "/api/cart/items",
                headers=headers(token),
                json={"dish_id": "D1898", "quantity": quantity},
            )
            assert response.raise_for_status().json()["total_paise"] == 28_600 * quantity
            assert payload(await stream(http, token, room, "checkout"), "confirmation_required")
            if quantity > 1:
                stage = payload(await stream(http, token, room, "yes"), "confirmation_required")
                assert stage["stage"] == ("budget" if quantity == 2 else "high_value")
            before = order_state(db, owner)
            for question in questions:
                result = await stream(http, token, room, question)
                assert all(event["type"] != "order_placed" for event in result)
                assert order_state(db, owner) == before
            assert payload(await stream(http, token, room, approve), "order_placed")
            after = order_state(db, owner)
            assert len(after.orders) == len(after.lines) == len(after.events) == 1
            await stream(http, token, room, approve)
            assert order_state(db, owner) == after

    asyncio.run(run())
