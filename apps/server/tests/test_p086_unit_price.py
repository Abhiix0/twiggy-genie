import asyncio
from typing import Literal

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_commerce import headers, owner_token
from test_genie import PATH, new_conversation, payload, server, stream
from test_orders import order_state

from twiggy.genie_policy import apply_text_constraints
from twiggy.genie_state import ConversationState
from twiggy.mcp_smoke import connect, mint, success
from twiggy.models import Dish, Restaurant


def test_unit_and_total_are_saved_without_ordering_any_portions(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            before = order_state(db, owner)
            set_limits = await stream(http, token, room, "₹250 per item for three portions")
            assert all(
                event["type"] not in {"error", "confirmation_required"} for event in set_limits
            )
            saved = (await http.get(f"{PATH}/{room}", headers=headers(token))).json()
            policy = saved["conversation"]["constraints"]
            assert policy["max_unit_price"] == 250 and policy["max_total"] == 750
            assert order_state(db, owner) == before
            options = await stream(http, token, room, "show me biryani restaurants")
            cards = payload(options, "recommendations")["items"]
            assert cards and all(card["price_paise"] <= 25_000 for card in cards)
            assert order_state(db, owner) == before
            added = await stream(http, token, room, "add the first one")
            basket = payload(added, "cart_updated")
            assert basket["items"][0]["quantity"] == 1
            assert basket["active_constraints"]["max_unit_price_paise"] == 25_000
            quote = payload(await stream(http, token, room, "checkout"), "confirmation_required")
            assert quote["quote"]["items"][0]["unit_price_paise"] <= 25_000
            assert not order_state(db, owner).orders
            assert payload(await stream(http, token, room, "yes"), "order_placed")
            assert len(order_state(db, owner).orders) == 1

    asyncio.run(run())


def test_independent_money_scopes_and_explicit_unit_revision() -> None:
    state = ConversationState()
    assert apply_text_constraints(state, "₹250 per item for two people")
    assert state.constraints.max_unit_price == 250 and state.constraints.max_total is None
    assert apply_text_constraints(state, "₹900 total") is None
    assert apply_text_constraints(state, "₹300 per person for two people") is None
    assert state.constraints.max_unit_price == 250 and state.constraints.max_total == 600
    assert apply_text_constraints(state, "₹240 per item and ₹550 total") is None
    assert state.constraints.max_unit_price == 240 and state.constraints.max_total == 550
    assert apply_text_constraints(state, "Change my per-item budget to ₹260") is None
    assert state.constraints.max_unit_price == 260 and state.constraints.max_total == 550


@pytest.mark.parametrize("mode", ["legacy", "modern"])
def test_unit_price_mcp_boundaries_and_stale_quote(
    database_url: SecretStr, db: Engine, mode: Literal["legacy", "modern"]
) -> None:
    with Session(db) as session, session.begin():
        restaurant = session.scalar(
            select(Restaurant.id)
            .where(Restaurant.city == "Hyderabad", Restaurant.is_open)
            .order_by(Restaurant.id)
        )
        dishes = session.scalars(
            select(Dish).where(Dish.restaurant_id == restaurant).order_by(Dish.id).limit(4)
        ).all()
        originals = {dish.id: dish.price_paise for dish in dishes}
        cheap, boundary, over_paise, over_rupee = originals
        for dish, amount in zip(dishes, (24_900, 25_000, 25_001, 25_100), strict=True):
            dish.price_paise = amount

    def set_price(identity: str, paise: int) -> None:
        with Session(db) as session, session.begin():
            row = session.get(Dish, identity)
            assert row is not None
            row.price_paise = paise

    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=1000)
            owner, _ = owner_token(db, token)
            async with connect(str(http.base_url).rstrip("/") + "/mcp", token, mode=mode) as mcp:
                basket = success(
                    await mcp.call_tool(
                        "add_to_cart",
                        {
                            "dish_id": boundary,
                            "max_unit_price": 250,
                            "max_total": 750,
                        },
                    )
                )
                assert basket["total_paise"] == 25_000
                kept = order_state(db, owner)
                for identity in (over_paise, over_rupee):
                    for tool, args in (
                        ("add_to_cart", {"dish_id": identity}),
                        ("replace_cart_item", {"old_dish_id": boundary, "new_dish_id": identity}),
                    ):
                        result = await mcp.call_tool(tool, args)
                        assert result.is_error and result.structured_content
                        assert result.structured_content["error"]["code"] == "UNIT_PRICE_EXCEEDED"
                        assert order_state(db, owner) == kept
                mixed = success(await mcp.call_tool("add_to_cart", {"dish_id": cheap}))
                assert mixed["total_paise"] == 49_900
                updated = success(
                    await mcp.call_tool(
                        "update_cart_item",
                        {
                            "dish_id": boundary,
                            "quantity": 2,
                            "expected_version": mixed["version"],
                        },
                    )
                )
                assert updated["total_paise"] == 74_900
                quote = success(await mcp.call_tool("preview_order", {}))
                set_price(boundary, 25_001)
                before = order_state(db, owner)
                attempt = await mcp.call_tool(
                    "place_order", {"confirmation_id": quote["confirmation_id"]}
                )
                assert attempt.is_error and order_state(db, owner) == before

    try:
        asyncio.run(run())
    finally:
        for identity, amount in originals.items():
            set_price(identity, amount)
