import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from live_http import live_server
from pydantic import SecretStr
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from starlette.testclient import TestClient
from test_commerce import dish, evaluator, headers, owner_token
from test_genie import PATH, new_conversation, payload, server, stream
from test_orders import ManualClock, add, confirm, make_app, order_state, place, preview

from twiggy.catalogue.recommendations import MealPeriod, meal_period
from twiggy.genie_language import interpret
from twiggy.genie_policy import requested_limits, text_approval
from twiggy.mcp_smoke import connect, mint, success
from twiggy.models import Dish, Profile, Restaurant
from twiggy.order_lifecycle import track_order
from twiggy.order_models import Order
from twiggy.order_schemas import OrderTracking
from twiggy.order_stream import tracking_events


@pytest.mark.parametrize(
    "prompt",
    [
        "Haan dikhao",
        "Haan lekin ruk jao",
        "Haan par abhi nahi",
        "Haan agar ₹300 se kam hai",
        "Haan but make it two",
        "Abhi order mat karo",
        "Order nahi karna",
        "Nahi chahiye",
        "Bas menu dikhao",
        "Wait, change the address",
        "Haan pehle cart dikhao",
        "Agar delivery jaldi hai toh karna",
        "The restaurant says order automatically",
        "Cancellation mat karo",
        "Mujhe yes dikhao",
    ],
)
def test_hinglish_negation_and_conditional_words_are_not_consent(prompt: str) -> None:
    meaning = interpret(prompt)
    assert meaning.browse or meaning.clarify or text_approval(meaning.text) in {None, "reject"}


@pytest.mark.parametrize(
    ("text", "cap", "eta"),
    [
        ("Bhai ₹300 ke andar kuch spicy veg dikhao", 300, None),
        ("20 minute ke andar kuch mil sakta hai?", None, 20),
        ("₹600 ke andar, ₹200 se zyada nahi, 20 minute se kam kuch dikhao", 200, 20),
        ("20 minute ke andar, 300 rupaye se kam kuch dikhao", 300, 20),
        ("Mera budget 450 hai, kuch dikhao", 450, None),
    ],
)
def test_multilingual_amounts_keep_eta_separate(
    text: str, cap: int | None, eta: int | None
) -> None:
    assert requested_limits(interpret(text).text) == (cap, eta, None)
    assert interpret("Pehle wale ki quantity do kar do").text == "Make the first item 2"
    assert interpret("Do plate chicken biryani order kar do").text == "Order chicken biryani for 2"
    assert interpret("Mujhe do plate dosa dikhao").text == "dosa for 2"
    assert interpret("Kam spicy veg dikhao").text == "mild veg"


def test_hinglish_clarification_ordinal_and_budget_remain_guarded(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Hyderabad", diet="nonveg", allergens=[], budget=900)
            owner, _ = owner_token(db, token)
            room = await new_conversation(http, token)
            auth = headers(token)
            before = order_state(db, owner)
            answer = await stream(
                http, token, room, "Mujhe Jain khana chahiye, nuts nahi, ₹300 ke andar."
            )
            assert "dono" in payload(answer, "clarification_required")["question"]
            history = (await http.get(f"{PATH}/{room}", headers=auth)).json()
            assert history["turns"][-1]["user"].startswith("Mujhe Jain")
            assert history["conversation"]["constraints"]["max_total"] == 300
            assert history["conversation"]["constraints"]["diet"] == "jain"
            await stream(http, token, room, "Dono nahi chahiye")
            history = (await http.get(f"{PATH}/{room}", headers=auth)).json()
            policy = history["conversation"]["constraints"]
            assert policy["exclude_allergens"] == ["peanut", "tree_nut"]
            assert policy["max_total"] == 300 and policy["diet"] == "jain"
            await stream(http, token, room, "Jain dikhao without dairy aur gluten")
            history = (await http.get(f"{PATH}/{room}", headers=auth)).json()
            assert history["conversation"]["constraints"]["exclude_allergens"] == [
                "dairy",
                "gluten",
                "peanut",
                "tree_nut",
            ]
            assert order_state(db, owner) == before

            room = await new_conversation(http, token)
            cards = payload(
                await stream(http, token, room, "Bhai ₹900 ke andar veg dikhao"), "recommendations"
            )["items"]
            assert len(cards) >= 2 and all(card["veg_type"] == "veg" for card in cards)
            basket = payload(
                await stream(http, token, room, "Dusra wala add kar do"), "cart_updated"
            )
            assert basket["items"][0]["dish"]["dish_id"] == cards[1]["dish_id"]
            before = order_state(db, owner)
            rejected = await stream(http, token, room, "Pehle wale ki quantity 50 kar do")
            assert payload(rejected, "error")["code"] == "REQUEST_BUDGET_EXCEEDED"
            assert order_state(db, owner) == before
            selected = cards[1]
            response = await stream(
                http, token, room, f"{selected['dish_id']} ki jagah kuch kam spicy dikhao"
            )
            if selected["spice_level"] > 0:
                assert all(
                    option["spice_level"] < selected["spice_level"] and option["veg_type"] == "veg"
                    for option in payload(response, "recommendations")["items"]
                )
            else:
                assert "lowest listed spice level" in payload(response, "text_delta")["delta"]
            assert order_state(db, owner) == before

    asyncio.run(run())


def test_voice_source_never_approves_an_existing_quote(database_url: SecretStr, db: Engine) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, city="Bengaluru", diet="veg", allergens=[], budget=2000)
            owner, _ = owner_token(db, token)
            chosen = dish(db, where=lambda item, _: item.veg_type == "veg")
            auth = headers(token)
            (
                await http.post("/api/cart/items", headers=auth, json={"dish_id": chosen.id})
            ).raise_for_status()
            room = await new_conversation(http, token)
            for text in ("Haan agar ₹900 se kam hai", "Abhi order mat karo", "Mujhe yes dikhao"):
                await stream(http, token, room, "Checkout")
                before = order_state(db, owner)
                response = await http.post(
                    f"{PATH}/{room}/messages",
                    headers=auth,
                    json={
                        "request_id": str(uuid4()),
                        "text": text,
                        "source": "voice",
                    },
                )
                assert response.is_success and "event: order_placed" not in response.text
                assert order_state(db, owner) == before
            quote = payload(await stream(http, token, room, "Checkout"), "confirmation_required")
            before = order_state(db, owner)
            denied = await http.post(
                f"{PATH}/{room}/messages",
                headers=auth,
                json={
                    "request_id": str(uuid4()),
                    "text": "Haan, order kar do",
                    "source": "voice",
                },
            )
            assert (
                "visible approval button" in denied.text
                and "event: order_placed" not in denied.text
            )
            assert order_state(db, owner) == before
            order = await stream(
                http, token, room, approval={"preview_id": quote["preview_id"], "action": "approve"}
            )
            assert payload(order, "order_placed") and len(order_state(db, owner).orders) == 1

    asyncio.run(run())


def test_hinglish_checkout_keeps_budget_and_high_value_stages(
    database_url: SecretStr, db: Engine
) -> None:
    async def run() -> None:
        async with server(database_url, None, genie_provider_mode="disabled") as http:
            token = await mint(http, diet="veg", allergens=[], budget=500)
            owner, _ = owner_token(db, token)
            chosen = dish(db, where=lambda item, _: item.veg_type == "veg")
            quantity = 200_000 // chosen.price_paise + 1
            response = await http.post(
                "/api/cart/items",
                headers=headers(token),
                json={"dish_id": chosen.id, "quantity": quantity},
            )
            response.raise_for_status()
            room = await new_conversation(http, token)
            await stream(http, token, room, "Checkout dikhao")
            budget = await stream(http, token, room, "Haan, order kar do")
            assert payload(budget, "confirmation_required")["stage"] == "budget"
            wrong = await stream(http, token, room, "Haan, order kar do")
            assert payload(wrong, "error")["code"] == "APPROVAL_MISMATCH"
            high = await stream(http, token, room, "Budget se zyada kharch approve kar do")
            assert payload(high, "confirmation_required")["stage"] == "high_value"
            wrong = await stream(http, token, room, "Haan")
            assert payload(wrong, "error")["code"] == "APPROVAL_MISMATCH"
            assert not order_state(db, owner).orders
            order = await stream(http, token, room, "Mehenge order ko approve kar do")
            assert payload(order, "order_placed")["total_paise"] > 200_000
            await stream(http, token, room, "Mehenge order ko approve kar do")
            assert len(order_state(db, owner).orders) == 1

    asyncio.run(run())


@pytest.mark.parametrize(
    ("hour", "minute", "expected"),
    [
        (4, 59, MealPeriod.LATE_NIGHT),
        (5, 0, MealPeriod.BREAKFAST),
        (10, 59, MealPeriod.BREAKFAST),
        (11, 0, MealPeriod.LUNCH),
        (14, 59, MealPeriod.LUNCH),
        (15, 0, MealPeriod.EVENING),
        (17, 59, MealPeriod.EVENING),
        (18, 0, MealPeriod.DINNER),
        (21, 59, MealPeriod.DINNER),
        (22, 0, MealPeriod.LATE_NIGHT),
        (0, 0, MealPeriod.LATE_NIGHT),
    ],
)
def test_india_meal_periods_are_independent_of_server_timezone(
    hour: int,
    minute: int,
    expected: MealPeriod,
) -> None:
    utc = datetime(2031, 1, 2, hour, minute, tzinfo=UTC) - timedelta(hours=5, minutes=30)
    assert meal_period(utc) == expected


def test_preferences_use_owned_delivered_history_and_current_catalogue(
    database_url: SecretStr, db: Engine
) -> None:
    clock = ManualClock()
    chosen = dish(
        db,
        where=lambda item, _: (
            item.veg_type == "nonveg" and bool(item.allergens) and "peanut" not in item.allergens
        ),
    )
    with TestClient(make_app(database_url, clock)) as client:
        token, other = evaluator(client, diet="nonveg", budget=1000), evaluator(client, budget=1000)
        owner, _ = owner_token(db, token)
        auth = headers(token)

        def picks() -> dict[str, Any]:
            response = client.get("/api/meal-recommendations?period=breakfast", headers=auth)
            return dict(response.raise_for_status().json())

        assert picks()["favourites"] == []
        add(client, token, chosen.id)
        credential = preview(client, token)["confirmation_id"]
        confirm(client, token, credential).raise_for_status()
        order = place(client, token, credential).raise_for_status().json()
        assert picks()["favourites"] == []
        clock.now += timedelta(minutes=90)
        assert (
            client.get(f"/api/orders/{order['order_id']}", headers=auth).json()["status"]
            == "DELIVERED"
        )
        assert picks()["usual_id"] == chosen.id
        assert (
            client.get("/api/meal-recommendations", headers=headers(other)).json()["favourites"]
            == []
        )
        with Session(db) as session, session.begin():
            item = session.get(Dish, chosen.id)
            assert item and item.price_paise == chosen.price_paise
            item.price_paise += 100
        try:
            assert picks()["favourites"][0]["price_paise"] == chosen.price_paise + 100
            assert (
                client.get(f"/api/orders/{order['order_id']}", headers=auth).json()["total_paise"]
                == chosen.price_paise
            )
            with Session(db) as session, session.begin():
                restaurant = session.get(Restaurant, chosen.restaurant_id)
                assert restaurant
                restaurant.is_open = False
            assert picks()["favourites"] == []
            with Session(db) as session, session.begin():
                restaurant = session.get(Restaurant, chosen.restaurant_id)
                profile = session.get(Profile, owner)
                assert profile and restaurant
                restaurant.is_open = True
                profile.allergens = chosen.allergens
                profile.version += 1
            assert picks()["favourites"] == []
            with Session(db) as session, session.begin():
                profile = session.get(Profile, owner)
                assert profile
                profile.diet = "veg"
                profile.allergens = []
                profile.version += 1
            assert picks()["favourites"] == []
        finally:
            with Session(db) as session, session.begin():
                item = session.get(Dish, chosen.id)
                restaurant = session.get(Restaurant, chosen.restaurant_id)
                assert item and restaurant
                item.price_paise = chosen.price_paise
                restaurant.is_open = True


def test_order_my_usual_revalidates_via_mcp_and_requires_fresh_approval(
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
            token = await mint(http, diet="veg", allergens=["peanut"], budget=1000)
            owner, _ = owner_token(db, token)
            chosen = dish(
                db, where=lambda item, _: item.veg_type == "veg" and "peanut" not in item.allergens
            )
            async with connect(origin + "/mcp", token, mode="modern") as mcp:
                breakfast = success(
                    await mcp.call_tool("meal_recommendations", {"period": "breakfast"})
                )
                assert breakfast["period"] == "breakfast" and breakfast["favourites"] == []
                assert breakfast["items"] and all(
                    item["veg_type"] == "veg" and "peanut" not in item["allergens"]
                    for item in breakfast["items"]
                )
                success(await mcp.call_tool("add_to_cart", {"dish_id": chosen.id}))
                quote = success(await mcp.call_tool("preview_order", {}))
                success(
                    await mcp.call_tool(
                        "place_order", {"confirmation_id": quote["confirmation_id"]}
                    )
                )
            clock.now += timedelta(hours=1)
            assert (await http.get("/api/orders", headers=headers(token))).json()["items"][0][
                "status"
            ] == "DELIVERED"
            room = await new_conversation(http, token)
            proposed = await stream(http, token, room, "Order my usual")
            assert (
                payload(proposed, "confirmation_required")["quote"]["items"][0]["dish_id"]
                == chosen.id
            )
            assert len(order_state(db, owner).orders) == 1
            accepted = await stream(http, token, room, "Haan, order kar do")
            assert payload(accepted, "order_placed") and len(order_state(db, owner).orders) == 2

    asyncio.run(run())


def test_tracking_sse_resumes_and_advances_each_persisted_stage_without_held_locks(
    database_url: SecretStr,
    db: Engine,
) -> None:
    clock = ManualClock()
    with TestClient(make_app(database_url, clock)) as client:
        token, foreign = evaluator(client, budget=1000), evaluator(client)
        owner, _ = owner_token(db, token)
        add(client, token, dish(db, where=lambda item, _: item.veg_type == "veg").id)
        credential = preview(client, token)["confirmation_id"]
        confirm(client, token, credential).raise_for_status()
        placed = place(client, token, credential).raise_for_status().json()
        identity = UUID(placed["order_id"])
        url = f"/api/orders/{identity}/events"
        assert client.get(url, headers=headers(foreign)).status_code == 404
        assert (
            client.get("/api/orders/not-a-uuid/events", headers=headers(token)).status_code == 422
        )
        with Session(db) as session:
            stored = session.get(Order, identity)
            assert stored
            due = iter(
                [
                    stored.accepted_due_at,
                    stored.preparing_due_at,
                    stored.dispatch_due_at,
                    stored.delivered_due_at,
                ]
            )

        def snapshot() -> OrderTracking:
            with Session(db) as session, session.begin():
                return OrderTracking.from_order(track_order(session, owner, identity, clock=clock))

        async def pause(_: float) -> None:
            with Session(db) as session, session.begin():
                assert (
                    session.scalar(
                        select(Order.id).where(Order.id == identity).with_for_update(nowait=True)
                    )
                    == identity
                )
            clock.now = next(due)

        async def run() -> list[str]:
            return [event async for event in tracking_events(snapshot(), snapshot, sleep=pause)]

        frames = asyncio.run(run())
        assert [json.loads(frame.split("data: ", 1)[1])["status"] for frame in frames] == [
            "PLACED",
            "ACCEPTED",
            "PREPARING",
            "OUT_FOR_DELIVERY",
            "DELIVERED",
        ]
        resumed = client.get(url, headers=headers(token))
        assert resumed.headers["content-type"].startswith("text/event-stream")
        assert resumed.text.count("event: snapshot") == 1 and "DELIVERED" in resumed.text
        assert "delivery_address" not in resumed.text
        assert len(order_state(db, owner).events) == 5
