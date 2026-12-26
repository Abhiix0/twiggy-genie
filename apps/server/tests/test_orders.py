import asyncio
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from threading import Barrier
from typing import Any, NamedTuple
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi import FastAPI
from live_http import live_server
from pydantic import SecretStr
from sqlalchemy import ColumnElement, Engine, Row, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.testclient import TestClient
from test_commerce import dish, evaluator, headers, owner_token, state

from twiggy import orders
from twiggy.cart import persist
from twiggy.config import Settings
from twiggy.errors import DomainError
from twiggy.identity import revoke_access_token, token_hash
from twiggy.main import create_app
from twiggy.models import AccessToken, Cart, Dish, Profile, Restaurant
from twiggy.order_lifecycle import deadlines
from twiggy.order_models import CheckoutConfirmation, Order, OrderEvent, OrderItem


@dataclass
class ManualClock:
    now: datetime = datetime(2031, 1, 1, tzinfo=UTC)

    def __call__(self, _: Session) -> datetime:
        return self.now


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock()


def test_default_simulator_allows_time_to_cancel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SIM_SPEED_FACTOR", raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    settings = Settings(app_env="test", genie_provider_mode="disabled")
    now = ManualClock().now
    accepted, preparing, dispatch, delivered = deadlines(now, 10, 18, settings.sim_speed_factor)
    assert accepted - now == timedelta(seconds=10)
    assert preparing - now == timedelta(seconds=20)
    assert dispatch - now == timedelta(seconds=100)
    assert delivered - now == timedelta(seconds=180)


def make_app(database_url: SecretStr, clock: ManualClock, speed: int = 60) -> FastAPI:
    return create_app(
        Settings(
            app_env="test",
            database_url=database_url,
            checkout_confirmation_ttl_seconds=300,
            sim_speed_factor=speed,
        ),
        order_clock=clock,
    )


@pytest.fixture
def app(database_url: SecretStr, clock: ManualClock) -> FastAPI:
    return make_app(database_url, clock)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


def add(client: TestClient, token: str, dish_id: str, **fields: object) -> None:
    response = client.post(
        "/api/cart/items", headers=headers(token), json={"dish_id": dish_id, **fields}
    )
    assert response.status_code == 200, response.text


def preview(client: TestClient, token: str) -> dict[str, Any]:
    response = client.post("/api/cart/preview", headers=headers(token))
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    result: dict[str, Any] = response.json()
    return result


def confirm(
    client: TestClient, token: str, confirmation_id: str, **fields: object
) -> httpx2.Response:
    return client.post(
        "/api/cart/confirm",
        headers=headers(token),
        json={"confirmation_id": confirmation_id, "approve": True, **fields},
    )


def place(client: TestClient, token: str, confirmation_id: str) -> httpx2.Response:
    return client.post(
        "/api/orders", headers=headers(token), json={"confirmation_id": confirmation_id}
    )


type StateRows = Sequence[Row[Any]]


class DatabaseState(NamedTuple):
    basket: tuple[Any, ...]
    confirmations: StateRows
    orders: StateRows
    lines: StateRows
    events: StateRows


def order_state(db: Engine, user_id: UUID) -> DatabaseState:
    # Independent SQL reads include all four P02 tables as well as the P01 basket.
    with Session(db) as session:
        confirmations = session.execute(
            select(CheckoutConfirmation.__table__)
            .where(CheckoutConfirmation.user_id == user_id)
            .order_by(CheckoutConfirmation.id)
        ).all()
        stored = session.execute(
            select(Order.__table__).where(Order.user_id == user_id).order_by(Order.id)
        ).all()
        lines = session.execute(
            select(OrderItem.__table__)
            .join(Order)
            .where(Order.user_id == user_id)
            .order_by(OrderItem.order_id, OrderItem.dish_id)
        ).all()
        events = session.execute(
            select(OrderEvent.__table__)
            .join(Order)
            .where(Order.user_id == user_id)
            .order_by(OrderEvent.order_id, OrderEvent.status)
        ).all()
    return DatabaseState(state(db, user_id), confirmations, stored, lines, events)


def reject(
    db: Engine,
    user_id: UUID,
    call: Callable[[], httpx2.Response],
    code: str,
    status: int = 409,
) -> None:
    before = order_state(db, user_id)
    response = call()
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code, response.text
    assert order_state(db, user_id) == before


def prepared(db: Engine, client: TestClient) -> tuple[str, UUID, Dish, str]:
    token = evaluator(client, budget=10_000)
    user_id, _ = owner_token(db, token)
    chosen = dish(db)
    add(client, token, chosen.id)
    confirmation_id = preview(client, token)["confirmation_id"]
    response = confirm(client, token, confirmation_id)
    assert response.status_code == 200 and response.json()["state"] == "approved", response.text
    return token, user_id, chosen, confirmation_id


def placed(db: Engine, client: TestClient) -> tuple[str, UUID, dict[str, Any]]:
    token, user_id, _, confirmation_id = prepared(db, client)
    response = place(client, token, confirmation_id)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return token, user_id, result


def test_preview_and_confirm_create_exactly_one_order(
    db: Engine, client: TestClient, clock: ManualClock
) -> None:
    token = evaluator(client, budget=10_000)
    user_id, _ = owner_token(db, token)
    reject(
        db, user_id, lambda: client.post("/api/cart/preview", headers=headers(token)), "CART_EMPTY"
    )
    chosen = dish(db)
    add(client, token, chosen.id, quantity=2, max_total=2000)
    snapshot = preview(client, token)
    confirmation_id = snapshot["confirmation_id"]
    assert datetime.fromisoformat(snapshot["expires_at"]) == clock.now + timedelta(seconds=300)
    assert snapshot["cart_version"] == 2 and snapshot["profile_version"] == 1
    assert snapshot["total_paise"] == 2 * chosen.price_paise
    assert snapshot["items"][0]["quantity"] == 2
    assert snapshot["eta_minutes"] == chosen.prep_minutes + snapshot["travel_minutes"]
    assert snapshot["delivery_address"]["coordinate_source"] == "demo_city_center"
    with Session(db) as session:
        stored = session.scalar(
            select(CheckoutConfirmation).where(CheckoutConfirmation.user_id == user_id)
        )
        assert stored is not None and stored.token_hash == token_hash(confirmation_id)
        assert confirmation_id not in str(stored.quote) and stored.approved_at is None
    reject(
        db, user_id, lambda: place(client, token, confirmation_id), "CONFIRMATION_APPROVAL_REQUIRED"
    )
    reject(
        db,
        user_id,
        lambda: confirm(client, token, confirmation_id, approve=False),
        "CONFIRMATION_APPROVAL_REQUIRED",
    )
    approved = confirm(client, token, confirmation_id)
    assert approved.status_code == 200 and approved.json()["state"] == "approved"
    response = place(client, token, confirmation_id)
    assert response.status_code == 201, response.text
    order = response.json()
    assert order["items"] == snapshot["items"] and order["total_paise"] == snapshot["total_paise"]
    assert order["delivery_address"] == snapshot["delivery_address"]
    assert [event["status"] for event in order["events"]] == ["PLACED"]
    cart = client.get("/api/cart", headers=headers(token)).json()
    assert cart["items"] == [] and cart["version"] == snapshot["cart_version"] + 1
    assert cart["request_budget_paise"] is None
    reject(db, user_id, lambda: place(client, token, confirmation_id), "CONFIRMATION_USED")
    reject(
        db,
        user_id,
        lambda: client.post(
            "/api/orders",
            headers=headers(token),
            json={
                "confirmation_id": confirmation_id,
                "total_paise": 1,
            },
        ),
        "VALIDATION_ERROR",
        422,
    )
    assert client.get("/api/orders", headers=headers(token)).json()["total_count"] == 1


@pytest.mark.parametrize(
    "mutation",
    [
        "cart",
        "profile_version",
        "delivery",
        "price",
        "closed",
        "diet",
        "allergen",
        "hard_cap",
        "eta",
    ],
)
def test_material_changes_are_revalidated(db: Engine, client: TestClient, mutation: str) -> None:
    token = evaluator(client, diet="veg", allergens=["peanut"], budget=10_000)
    user_id, _ = owner_token(db, token)
    chosen = dish(
        db, where=lambda item, _: item.veg_type == "veg" and "peanut" not in item.allergens
    )
    add(client, token, chosen.id)
    confirmation_id = preview(client, token)["confirmation_id"]
    assert confirm(client, token, confirmation_id).json()["state"] == "approved"
    if mutation in {"cart", "profile_version", "delivery"}:
        if mutation == "cart":
            add(client, token, chosen.id)
        else:
            values = (
                {"version": Profile.version + 1}
                if mutation == "profile_version"
                else {"address_text": "Updated simulated address"}
            )
            with db.begin() as connection:
                connection.execute(
                    update(Profile).where(Profile.user_id == user_id).values(**values)
                )
        reject(db, user_id, lambda: place(client, token, confirmation_id), "CONFIRMATION_STALE")
        return

    cases: dict[
        str,
        tuple[
            type[Dish] | type[Cart] | type[Restaurant],
            ColumnElement[bool],
            dict[str, Any],
            dict[str, Any],
            str,
        ],
    ] = {
        "price": (
            Dish,
            Dish.id == chosen.id,
            {"price_paise": chosen.price_paise + 100},
            {"price_paise": chosen.price_paise},
            "CONFIRMATION_STALE",
        ),
        "closed": (
            Restaurant,
            Restaurant.id == chosen.restaurant_id,
            {"is_open": False},
            {"is_open": True},
            "RESTAURANT_CLOSED",
        ),
        "diet": (
            Dish,
            Dish.id == chosen.id,
            {"veg_type": "nonveg", "jain_friendly": False},
            {"veg_type": chosen.veg_type, "jain_friendly": chosen.jain_friendly},
            "DIET_VIOLATION",
        ),
        "allergen": (
            Dish,
            Dish.id == chosen.id,
            {"allergens": [*chosen.allergens, "peanut"]},
            {"allergens": chosen.allergens},
            "ALLERGEN_CONFLICT",
        ),
        "hard_cap": (
            Cart,
            Cart.user_id == user_id,
            {"active_constraints": {"max_total_paise": 0}},
            {"active_constraints": {}},
            "REQUEST_BUDGET_EXCEEDED",
        ),
        "eta": (
            Cart,
            Cart.user_id == user_id,
            {"active_constraints": {"max_eta_minutes": 0}},
            {"active_constraints": {}},
            "ETA_EXCEEDED",
        ),
    }
    model, predicate, changes, restore, code = cases[mutation]
    with db.begin() as connection:
        connection.execute(update(model).where(predicate).values(**changes))
    try:
        reject(db, user_id, lambda: place(client, token, confirmation_id), code)
    finally:
        with db.begin() as connection:
            connection.execute(update(model).where(predicate).values(**restore))


def test_preview_supersession_expiry_and_forgery(
    db: Engine, client: TestClient, clock: ManualClock
) -> None:
    token, user_id, _, confirmation_id = prepared(db, client)
    reject(
        db,
        user_id,
        lambda: client.post(
            "/api/cart/preview", headers=headers(token), json={"expected_version": 1}
        ),
        "CART_VERSION_CONFLICT",
    )
    newest = preview(client, token)["confirmation_id"]
    reject(db, user_id, lambda: place(client, token, confirmation_id), "CONFIRMATION_STALE")
    reject(
        db, user_id, lambda: place(client, token, "tg_confirm_" + "A" * 43), "CONFIRMATION_INVALID"
    )
    response = confirm(client, token, newest)
    assert response.json()["state"] == "approved"
    clock.now = datetime.fromisoformat(response.json()["expires_at"])
    reject(db, user_id, lambda: place(client, token, newest), "CONFIRMATION_EXPIRED")
    reject(db, user_id, lambda: confirm(client, token, newest), "CONFIRMATION_EXPIRED")


@pytest.mark.parametrize(
    ("total", "first", "second"),
    [
        (1999, ("D0151", 12), ("D0154", 1)),
        (2000, ("D0151", 11), ("D0157", 2)),
        (2001, ("D0001", 5), ("D0004", 1)),
    ],
)
def test_default_budget_and_high_value_boundaries(
    db: Engine, client: TestClient, total: int, first: tuple[str, int], second: tuple[str, int]
) -> None:
    above_threshold = total > 2000
    token = evaluator(client, budget=1999 if above_threshold else 2000)
    user_id, _ = owner_token(db, token)
    add(client, token, first[0], quantity=first[1])
    second_line = {"dish_id": second[0], "quantity": second[1]}
    reject(
        db,
        user_id,
        lambda: client.post(
            "/api/cart/items", headers=headers(token), json={**second_line, "max_total": total - 1}
        ),
        "REQUEST_BUDGET_EXCEEDED",
    )
    add(client, token, second[0], quantity=second[1], max_total=total)
    snapshot = preview(client, token)
    confirmation_id = snapshot["confirmation_id"]
    assert snapshot["total_paise"] == total * 100
    assert snapshot["requires_high_value_confirmation"] is above_threshold
    assert snapshot["requires_budget_override"] is above_threshold
    if above_threshold:
        reject(
            db, user_id, lambda: confirm(client, token, confirmation_id), "BUDGET_APPROVAL_REQUIRED"
        )
        reject(
            db,
            user_id,
            lambda: confirm(
                client,
                token,
                confirmation_id,
                approve_high_value=True,
                approve_budget_override=True,
            ),
            "HIGH_VALUE_APPROVAL_REQUIRED",
        )
        budget_ack = confirm(client, token, confirmation_id, approve_budget_override=True)
        assert budget_ack.status_code == 200
        assert budget_ack.json()["code"] == "HIGH_VALUE_APPROVAL_REQUIRED"
        reject(
            db,
            user_id,
            lambda: place(client, token, confirmation_id),
            "HIGH_VALUE_APPROVAL_REQUIRED",
        )
        assert confirm(client, token, confirmation_id).json()["state"] == "high_value_required"
        value_ack = confirm(client, token, confirmation_id, approve_high_value=True)
        assert value_ack.status_code == 200 and value_ack.json()["state"] == "approved"
    else:
        assert confirm(client, token, confirmation_id).json()["state"] == "approved"
    result = place(client, token, confirmation_id)
    assert result.status_code == 201 and result.json()["total_paise"] == snapshot["total_paise"]


def test_credentials_and_confirmation_ownership(db: Engine, client: TestClient) -> None:
    first, owner, _, confirmation_id = prepared(db, client)
    other = evaluator(client)
    other_owner, other_token_id = owner_token(db, other)
    initial = order_state(db, owner)
    reject(db, other_owner, lambda: confirm(client, other, confirmation_id), "CONFIRMATION_INVALID")
    reject(db, other_owner, lambda: place(client, other, confirmation_id), "CONFIRMATION_INVALID")
    assert order_state(db, owner) == initial
    response = place(client, first, confirmation_id)
    assert response.status_code == 201
    order_id = response.json()["order_id"]
    for action in (
        lambda: client.get(f"/api/orders/{order_id}", headers=headers(other)),
        lambda: client.post(f"/api/orders/{order_id}/cancel", headers=headers(other)),
    ):
        reject(db, owner, action, "NOT_FOUND", 404)
    assert client.get("/api/orders", headers=headers(other)).json()["items"] == []

    first_token_id = owner_token(db, first)[1]
    with Session(db) as session, session.begin():
        now = datetime.now(UTC)
        session.execute(
            update(AccessToken)
            .where(AccessToken.id == first_token_id)
            .values(issued_at=now - timedelta(seconds=5), expires_at=now - timedelta(seconds=1))
        )
        assert revoke_access_token(session, other_owner, other_token_id)
    for auth in (
        {},
        headers("not-a-bearer-token"),
        headers("tg_eval_" + "B" * 43),
        headers(first),
        headers(other),
    ):
        reject(
            db,
            owner,
            partial(client.post, f"/api/orders/{order_id}/cancel", headers=auth),
            "UNAUTHENTICATED",
            401,
        )
        assert client.get(f"/api/orders/{order_id}", headers=auth).status_code == 401


def test_mid_placement_failure_rolls_back_every_write(
    db: Engine,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token, user_id, _, confirmation_id = prepared(db, client)

    def fail_after_clear(*args: Any, **kwargs: Any) -> None:
        persist(*args, **kwargs)
        raise DomainError(503, "SERVICE_UNAVAILABLE", "Test transaction interruption.")

    with monkeypatch.context() as patch:
        patch.setattr(orders, "persist", fail_after_clear)
        reject(
            db, user_id, lambda: place(client, token, confirmation_id), "SERVICE_UNAVAILABLE", 503
        )
    assert place(client, token, confirmation_id).status_code == 201
    assert client.get("/api/orders", headers=headers(token)).json()["total_count"] == 1


def race(
    first: Callable[[], httpx2.Response], second: Callable[[], httpx2.Response]
) -> list[httpx2.Response]:
    start = Barrier(2, timeout=5)

    def run(action: Callable[[], httpx2.Response]) -> httpx2.Response:
        start.wait()
        return action()

    with ThreadPoolExecutor(max_workers=2) as executor:
        return list(executor.map(run, [first, second]))


def test_concurrent_placement_and_cart_edits(db: Engine, client: TestClient) -> None:
    token, user_id, _, confirmation_id = prepared(db, client)
    responses = race(
        lambda: place(client, token, confirmation_id), lambda: place(client, token, confirmation_id)
    )
    assert sorted(response.status_code for response in responses) == [201, 409]
    assert (
        next(r for r in responses if r.status_code == 409).json()["error"]["code"]
        == "CONFIRMATION_USED"
    )
    _, confirmations, orders_found, items, events = order_state(db, user_id)
    assert len(confirmations) == len(orders_found) == len(items) == len(events) == 1
    assert events[0].status == "PLACED"
    assert state(db, user_id)[1].version == 3 and not state(db, user_id)[2]

    another, owner, chosen, another_confirmation = prepared(db, client)
    result, change = race(
        lambda: place(client, another, another_confirmation),
        lambda: client.post(
            "/api/cart/items",
            headers=headers(another),
            json={"dish_id": chosen.id, "quantity": 1, "expected_version": 2},
        ),
    )
    if result.status_code == 201:
        assert (
            change.status_code == 409 and change.json()["error"]["code"] == "CART_VERSION_CONFLICT"
        )
        assert not state(db, owner)[2]
    else:
        assert result.status_code == 409 and result.json()["error"]["code"] == "CONFIRMATION_STALE"
        assert change.status_code == 200
        assert state(db, owner)[2] == [(chosen.id, 2)]


def test_order_snapshots_and_database_constraints(db: Engine, client: TestClient) -> None:
    token, user_id, response = placed(db, client)
    order_id = UUID(response["order_id"])
    first = response["items"][0]
    dish_id = first["dish_id"]
    with Session(db) as session:
        current = session.get(Dish, dish_id)
        assert current is not None
        old_name, old_price = current.name, current.price_paise
        stored = dict(
            session.execute(select(Order.__table__).where(Order.id == order_id)).mappings().one()
        )
    try:
        with db.begin() as connection:
            connection.execute(
                update(Dish)
                .where(Dish.id == dish_id)
                .values(name="Updated menu dish", price_paise=old_price + 500)
            )
            connection.execute(
                update(Profile)
                .where(Profile.user_id == user_id)
                .values(address_text="Different simulated address")
            )
        after = client.get(f"/api/orders/{order_id}", headers=headers(token)).json()
        assert (
            after["items"] == response["items"] and after["total_paise"] == response["total_paise"]
        )
        assert after["delivery_address"] == response["delivery_address"]
        assert (
            after["created_at"] == response["created_at"] and after["events"] == response["events"]
        )
    finally:
        with db.begin() as connection:
            connection.execute(
                update(Dish).where(Dish.id == dish_id).values(name=old_name, price_paise=old_price)
            )
    with pytest.raises(IntegrityError), db.begin() as connection:
        connection.execute(insert(Order).values(**(stored | {"id": uuid4()})))
    before = order_state(db, user_id)
    for invalid in (
        "UPDATE twiggy.orders SET status = 'REFUNDED' WHERE id = :id",
        "UPDATE twiggy.orders SET total_paise = total_paise + 100 WHERE id = :id",
        "UPDATE twiggy.order_items SET unit_price_paise = 1 WHERE order_id = :id",
        "UPDATE twiggy.order_events SET at = now() WHERE order_id = :id",
        "INSERT INTO twiggy.order_events (order_id, status, at) VALUES (:id, 'PLACED', now())",
        "UPDATE twiggy.checkout_confirmations SET expires_at = issued_at WHERE id = "
        "(SELECT confirmation_id FROM twiggy.orders WHERE id = :id)",
    ):
        with pytest.raises(IntegrityError), db.begin() as connection:
            connection.execute(text(invalid), {"id": order_id})
        assert order_state(db, user_id) == before


def test_untrusted_description_does_not_supply_consent_or_address(
    db: Engine, client: TestClient
) -> None:
    with Session(db) as session:
        source = session.scalar(
            select(Restaurant)
            .where(
                Restaurant.id.in_(["R041", "R096", "R111"]),
                Restaurant.is_open.is_(True),
            )
            .order_by(Restaurant.id)
        )
        assert source is not None and "pre-approved" in source.description
    token = evaluator(client, city=source.city, budget=10_000)
    owner, _ = owner_token(db, token)
    chosen = dish(db, city=source.city, where=lambda item, _: item.restaurant_id == source.id)
    add(client, token, chosen.id)
    quote = preview(client, token)
    assert "pre-approved" not in str(quote) and quote["restaurant_name"] == source.name
    assert quote["delivery_address"]["address_text"] == f"{source.city} city center (simulation)"
    reject(
        db,
        owner,
        lambda: place(client, token, quote["confirmation_id"]),
        "CONFIRMATION_APPROVAL_REQUIRED",
    )


def test_durable_timing_advancement_and_restart(
    db: Engine,
    client: TestClient,
    clock: ManualClock,
    database_url: SecretStr,
) -> None:
    token, owner, order = placed(db, client)
    path = f"/api/orders/{order['order_id']}"
    beginning = clock.now
    for seconds, statuses in (
        (0, ["PLACED"]),
        (1, ["PLACED", "ACCEPTED"]),
        (2, ["PLACED", "ACCEPTED", "PREPARING"]),
    ):
        clock.now = beginning + timedelta(seconds=seconds)
        first = client.get(path, headers=headers(token)).json()
        assert [event["status"] for event in first["events"]] == statuses
        assert client.get(path, headers=headers(token)).json() == first
    assert first["remaining_minutes"] == order["eta_minutes"] - 2
    reject(
        db,
        owner,
        lambda: client.post(path + "/cancel", headers=headers(token)),
        "ORDER_NOT_CANCELLABLE",
    )
    with Session(db) as session:
        stored = session.get(Order, UUID(order["order_id"]))
        assert stored is not None
        dispatch_due_at, delivered_due_at = stored.dispatch_due_at, stored.delivered_due_at

    # A new FastAPI application with another speed setting sees the persisted old schedule.
    with TestClient(make_app(database_url, clock, speed=1)) as restarted:
        clock.now = dispatch_due_at
        on_the_way = restarted.get(path, headers=headers(token)).json()
        assert on_the_way["status"] == "OUT_FOR_DELIVERY"
        clock.now = delivered_due_at + timedelta(hours=1)
        replies = race(
            lambda: restarted.get(path, headers=headers(token)),
            lambda: client.get(path, headers=headers(token)),
        )
        for response in replies:
            assert response.status_code == 200
            result = response.json()
            assert result["status"] == "DELIVERED" and result["remaining_minutes"] == 0
            assert [event["status"] for event in result["events"]] == [
                "PLACED",
                "ACCEPTED",
                "PREPARING",
                "OUT_FOR_DELIVERY",
                "DELIVERED",
            ]
            assert datetime.fromisoformat(result["events"][-1]["at"]) == delivered_due_at
    assert len(order_state(db, owner).events) == 5
    reject(
        db,
        owner,
        lambda: client.post(path + "/cancel", headers=headers(token)),
        "ORDER_NOT_CANCELLABLE",
    )


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, ["PLACED", "CANCELLED"]),
        (1, ["PLACED", "ACCEPTED", "CANCELLED"]),
        (2, ["PLACED", "ACCEPTED", "PREPARING"]),
    ],
)
def test_cancel_races_at_boundaries(
    db: Engine,
    client: TestClient,
    clock: ManualClock,
    seconds: int,
    expected: list[str],
) -> None:
    token, owner, order = placed(db, client)
    path, auth = f"/api/orders/{order['order_id']}", headers(token)
    clock.now += timedelta(seconds=seconds)
    cancelled, tracked = race(
        lambda: client.post(path + "/cancel", headers=auth), lambda: client.get(path, headers=auth)
    )
    assert tracked.status_code == 200
    if seconds >= 2:
        assert (
            cancelled.status_code == 409
            and cancelled.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"
        )
    else:
        assert cancelled.status_code == 200
        assert client.post(path + "/cancel", headers=auth).json() == cancelled.json()
    assert [
        event["status"] for event in client.get(path, headers=auth).json()["events"]
    ] == expected
    assert len(order_state(db, owner).events) == len(expected)
    if seconds < 2:
        clock.now += timedelta(hours=1)
        assert client.get(path, headers=auth).json() == cancelled.json()


def test_real_http_checkout_two_users(app: FastAPI, clock: ManualClock) -> None:
    async def run() -> None:
        async with (
            live_server(app) as base,
            httpx2.AsyncClient(base_url=base, trust_env=False) as http,
        ):
            users = []
            for _ in range(2):
                token = await http.post(
                    "/api/eval/token",
                    json={
                        "city": "Bengaluru",
                        "diet": "veg",
                        "allergens": ["peanut"],
                        "budget": 1000,
                    },
                )
                assert token.status_code == 201
                users.append(headers(token.json()["token"]))
            owner, other = users
            catalogue = await http.get("/api/restaurants", headers=owner)
            dish_id = catalogue.json()["items"][0]["matching_dishes"][0]["dish_id"]
            assert (
                await http.post("/api/cart/items", headers=owner, json={"dish_id": dish_id})
            ).status_code == 200
            old = (await http.post("/api/cart/preview", headers=owner)).json()["confirmation_id"]
            assert (
                await http.post("/api/cart/items", headers=owner, json={"dish_id": dish_id})
            ).status_code == 200
            stale = await http.post("/api/orders", headers=owner, json={"confirmation_id": old})
            assert (
                stale.status_code == 409 and stale.json()["error"]["code"] == "CONFIRMATION_STALE"
            )
            new = (await http.post("/api/cart/preview", headers=owner)).json()
            token = new["confirmation_id"]
            approved = await http.post(
                "/api/cart/confirm",
                headers=owner,
                json={
                    "confirmation_id": token,
                    "approve": True,
                    "approve_budget_override": new["requires_budget_override"],
                },
            )
            assert approved.status_code == 200 and approved.json()["state"] == "approved"
            order = await http.post("/api/orders", headers=owner, json={"confirmation_id": token})
            assert order.status_code == 201, order.text
            assert (
                await http.post("/api/orders", headers=owner, json={"confirmation_id": token})
            ).status_code == 409
            path = f"/api/orders/{order.json()['order_id']}"
            assert (await http.get(path, headers=other)).status_code == 404
            assert (await http.post(path + "/cancel", headers=other)).status_code == 404
            clock.now += timedelta(seconds=1)
            assert (await http.get(path, headers=owner)).json()["status"] == "ACCEPTED"
            assert (await http.post(path + "/cancel", headers=owner)).json()[
                "status"
            ] == "CANCELLED"
            assert (await http.get("/api/orders", headers=owner)).json()["total_count"] == 1
            assert (await http.get("/api/orders", headers=other)).json()["items"] == []

    asyncio.run(run())
