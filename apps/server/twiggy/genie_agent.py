import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, SecretStr

from twiggy.catalogue.recommendations import MealPeriod
from twiggy.config import Settings
from twiggy.errors import DomainError
from twiggy.genie_language import (
    MEAT,
    QUESTION_MARKS,
    LanguageTurn,
    interpret,
    is_question,
    local_reply,
)
from twiggy.genie_mcp import CATALOGUE_TOOLS, EDITS, McpBridge, connect, validated_arguments
from twiggy.genie_policy import (
    ALLERGY_DECLARATION,
    COMMERCE_FEEDBACK,
    CONDITIONAL_MILD,
    FOOD_BUDGET,
    FOOD_QUOTA,
    LAST_ORDER,
    MODEL_QUOTA,
    NAMED_ORDER,
    ORDER_HISTORY,
    ORDINAL_ACTION,
    ORDINAL_PORTIONS,
    ORDINALS,
    SIMILAR_ORDER,
    SWAP_TARGET,
    SYSTEM,
    TOOL_RECOVERY,
    CatalogueRequest,
    allergen_feedback,
    apply_text_constraints,
    apply_tool_constraints,
    catalogue_request,
    check_quote,
    grounded_clarification,
    intent_for,
    limits_only,
    localized_catalogue,
    mentioned_order,
    normalize,
    outside_delivery_city,
    parse_limits,
    portion_count,
    quantity_edit,
    read_allergen_exclusions,
    read_only_catalogue,
    text_approval,
    unknown_condition,
)
from twiggy.genie_provider import Payload, Provider, ProviderReply
from twiggy.genie_state import (
    Action,
    ActiveTurn,
    Approval,
    Pending,
    PublicPreview,
    Store,
    TraceView,
    redact,
)
from twiggy.order_schemas import Preview
from twiggy.quotas import LimitedProvider
from twiggy.values import MAX_LINE_QUANTITY, PAISE_PER_RUPEE, Allergen

logger = logging.getLogger(__name__)
type EventName = Literal[
    "text_delta",
    "tool_started",
    "tool_completed",
    "recommendations",
    "cart_updated",
    "clarification_required",
    "confirmation_required",
    "order_placed",
    "order_status",
    "error",
    "done",
]
type Write = Callable[..., Awaitable[object]]


class Event(BaseModel):
    type: EventName
    seq: int
    trace_id: UUID
    conversation_id: UUID
    turn_id: UUID
    payload: Payload


@dataclass
class Metrics:
    start: float = field(default_factory=monotonic)
    first_ms: int | None = None
    provider_requests: int = 0
    tool_calls: int = 0
    usage_responses: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    safety: list[str] = field(default_factory=list)

    def usage(self, reply: ProviderReply) -> None:
        if reply.usage:
            self.usage_responses += 1
            self.input_tokens += reply.usage.prompt_tokens
            self.output_tokens += reply.usage.completion_tokens

    def finish(
        self,
        model: str | None,
        provider_name: str | None,
        outcome: str,
        trace_id: UUID,
    ) -> Payload:
        complete = 0 < self.provider_requests == self.usage_responses
        cost = None
        if complete and model == "openai/gpt-oss-20b":
            # The list price estimates the uncached cost when cache detail is unavailable.
            cost = round((self.input_tokens * 0.17 + self.output_tokens * 0.36) / 1_000_000, 8)
        return {
            "trace_id": str(trace_id),
            "model": model,
            "provider": provider_name,
            "provider_requests": self.provider_requests,
            "tool_calls": self.tool_calls,
            "first_event_ms": self.first_ms,
            "duration_ms": round((monotonic() - self.start) * 1000),
            "prompt_tokens": self.input_tokens if self.usage_responses else None,
            "completion_tokens": self.output_tokens if self.usage_responses else None,
            "usage_responses": self.usage_responses,
            "usage_complete": complete,
            "estimated_uncached_usd": cost,
            "outcome": outcome,
            "safety": self.safety,
        }


def dish_projection(dish: Payload) -> Payload:
    fields = (
        "dish_id",
        "restaurant_id",
        "name",
        "price_paise",
        "allergens",
        "veg_type",
        "jain_friendly",
        "spice_level",
        "eta_minutes",
        "rating",
        "available",
    )
    return {
        key: redact(dish[key]) if isinstance(dish[key], str) else dish[key]
        for key in fields
        if key in dish
    }


def model_dish(dish: Payload) -> Payload:
    return {
        key: dish[key]
        for key in ("dish_id", "restaurant_id", "name", "price_paise", "eta_minutes", "spice_level")
    }


def recommendations(name: str, data: Payload) -> list[Payload]:
    if name == "get_menu":
        restaurant = data["restaurant"]
        restaurants = [(restaurant, data["menu"]["items"][:5])]
    else:
        restaurants = [
            (restaurant, restaurant["matching_dishes"][:2]) for restaurant in data["items"][:3]
        ]
    return [
        {**dish_projection(dish), "restaurant_name": redact(restaurant["name"])}
        for restaurant, dishes in restaurants
        if restaurant["is_open"]
        for dish in dishes
        if dish["available"]
    ]


def requested_meal(text: str, *, localized: bool) -> MealPeriod | None:
    period = r"(breakfast|lunch|evening(?: snacks)?|dinner|late[ -]night)"
    if localized:
        match = re.search(rf"\b{period}\b", text)
    else:
        match = re.fullmatch(
            rf"(?:what(?:'s| is) good for|suggest something for|suggest|find me|show me) "
            rf"{period}(?: options)?\??",
            text,
        )
    if match is None:
        return None
    return MealPeriod("late_night" if match[1].startswith("late") else match[1].split()[0])


@dataclass(frozen=True)
class Replacement:
    line: Payload
    cheaper: bool
    less_spicy: bool
    more_spicy: bool

    def verify(self, candidate: Payload | None) -> None:
        old = self.line["dish"]
        if (
            candidate is None
            or (self.cheaper and candidate["price_paise"] >= old["price_paise"])
            or (self.less_spicy and candidate["spice_level"] >= old["spice_level"])
            or (self.more_spicy and candidate["spice_level"] <= old["spice_level"])
        ):
            raise DomainError(
                409, "REPLACEMENT_MISMATCH", COMMERCE_FEEDBACK["REPLACEMENT_MISMATCH"]
            )


def private_order_projection(order: Payload) -> Payload:
    # This projection is suitable for user-visible status and drops delivery coordinates/address.
    return {key: value for key, value in order.items() if key != "delivery_address"}


class Runner:
    def __init__(
        self,
        settings: Settings,
        provider: Provider | None,
        store: Store,
        turn: ActiveTurn,
        token: str,
        write: Write,
        queue: asyncio.Queue[Event | None],
        *,
        live_blocked: bool = False,
    ) -> None:
        self.settings, self.provider, self.store, self.turn = settings, provider, store, turn
        self.token, self.write, self.queue = token, write, queue
        self.live_blocked = live_blocked
        self.trace_id, self.seq = uuid4(), 0
        self.metrics = Metrics()
        self.summary = ""
        self.final_dishes: list[Payload] = []
        self.cart: Payload = {}
        self.preview_sent = asyncio.Event()
        self.hinglish = False
        self.voice = False

    def emit(self, name: EventName, payload: Payload) -> None:
        self.seq += 1
        if self.metrics.first_ms is None and name not in {"tool_started", "tool_completed", "done"}:
            self.metrics.first_ms = round((monotonic() - self.metrics.start) * 1000)
        self.queue.put_nowait(
            Event(
                type=name,
                seq=self.seq,
                trace_id=self.trace_id,
                turn_id=self.turn.id,
                conversation_id=self.turn.conversation_id,
                payload=payload,
            )
        )

    def say(self, text: str) -> None:
        self.summary = redact(local_reply(text) if self.hinglish else text)
        self.emit("text_delta", {"delta": self.summary})

    def clarify(self, question: str) -> None:
        localized = local_reply(question) if self.hinglish else question
        self.turn.state.clarification = localized
        self.emit("clarification_required", {"question": localized})
        self.say(question)

    async def checkpoint(self) -> None:
        await self.write(self.store.checkpoint, self.turn)

    async def publish_recommendations(
        self, items: list[Payload], *, portions: int = 1, alternatives: bool = False
    ) -> None:
        state = self.turn.state
        state.recommendations = items
        state.recommendation_portions = portions
        state.recommendation_profile_version = self.turn.profile_version
        state.recommendation_cart_version = self.cart["version"]
        await self.checkpoint()
        self.emit(
            "recommendations", {"items": items, "portions": portions, "alternatives": alternatives}
        )

    async def tool(self, bridge: McpBridge, name: str, args: Payload) -> Payload:
        if self.metrics.tool_calls >= self.settings.genie_tool_calls:
            raise DomainError(409, "TOOL_LIMIT", "This turn reached its commerce call limit.")
        args = validated_arguments(name, args)
        if name in EDITS:
            self.turn.state.cart_uncertain = True
            await self.checkpoint()
        self.metrics.tool_calls += 1
        index, start, outcome = self.metrics.tool_calls, monotonic(), "ok"
        self.emit("tool_started", {"call_id": index, "name": name})
        try:
            data = await bridge.call(name, args)
            if name in EDITS:
                self.turn.state.cart_uncertain = False
                self.cart = data
                if self.turn.state.recommendations:
                    self.turn.state.recommendation_cart_version = data["version"]
                await self.checkpoint()
                self.emit("cart_updated", data)
            return data
        except DomainError as error:
            outcome = error.code
            if name in EDITS and error.code != "WRITE_UNCERTAIN":
                self.turn.state.cart_uncertain = False
                await self.checkpoint()
            raise
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        finally:
            elapsed = round((monotonic() - start) * 1000)
            await self.write(
                self.store.trace,
                self.turn,
                TraceView(
                    sequence=index,
                    name=name,
                    duration_ms=elapsed,
                    outcome=outcome,
                ),
            )
            self.emit(
                "tool_completed",
                {
                    "call_id": index,
                    "name": name,
                    "duration_ms": elapsed,
                    "ok": outcome == "ok",
                    "safe_summary": outcome,
                },
            )

    async def show_preview(self, pending: Pending) -> None:
        pending.presented = False
        self.preview_sent.clear()
        await self.checkpoint()
        self.emit("confirmation_required", pending.display.model_dump(mode="json"))
        self.say(
            {
                "ordinary": "Review this exact quote. Say yes or approve it to place the order.",
                "budget": "Your default budget is exceeded. Say “approve budget” to authorize it.",
                "high_value": "Above ₹2,000 needs a second approval. Say “approve high value”.",
                "placing": "Checking placement.",
                "uncertain": "Checking the outcome of the previous placement.",
            }[pending.display.stage]
        )
        await self.preview_sent.wait()
        pending.presented = True
        await self.checkpoint()

    def check_checkout_spice(self) -> None:
        if self.turn.state.mild_checkout and any(
            line["dish"]["spice_level"] > 2 for line in self.cart["items"]
        ):
            raise DomainError(
                409, "SPICE_LIMIT_EXCEEDED", "Choose dishes listed at 2/5 spice or lower."
            )

    async def preview(self, bridge: McpBridge) -> None:
        self.check_checkout_spice()
        check_quote(
            {**self.cart, "items": [line["dish"] for line in self.cart["items"]]},
            self.turn.state.constraints,
        )
        quote = await self.tool(bridge, "preview_order", {"expected_version": self.cart["version"]})
        check_quote(quote, self.turn.state.constraints)
        preview = Preview.model_validate(quote)
        pending = Pending(
            display=PublicPreview(
                preview_id=uuid4(),
                stage="ordinary",
                expires_at=preview.expires_at,
                quote=preview,
            ),
            credential=SecretStr(preview.confirmation_id),
        )
        self.turn.state.pending = pending
        self.turn.state.approval_outcome = "awaiting_approval"
        await self.show_preview(pending)

    def invalidate(self, outcome: str) -> None:
        self.turn.state.pending = None
        self.turn.state.approval_outcome = outcome
        self.metrics.safety.append(outcome)

    async def process_approval(
        self,
        bridge: McpBridge,
        pending: Pending,
        action: Action,
        approval: Approval | None,
    ) -> None:
        stage = pending.display.stage
        if approval and approval.preview_id != pending.display.preview_id:
            raise DomainError(
                409, "APPROVAL_MISMATCH", "That action refers to a different preview."
            )
        if action == "reject":
            self.invalidate("rejected")
            self.say("I dismissed the preview. Your cart is unchanged.")
            return
        if pending.display.expires_at <= datetime.now(UTC):
            self.invalidate("expired")
            raise DomainError(
                409, "CONFIRMATION_EXPIRED", "This quote expired. Ask for a new preview."
            )
        if stage not in {"ordinary", "budget", "high_value"}:
            raise DomainError(
                409, "APPROVAL_MISMATCH", "This quote is no longer awaiting approval."
            )
        if not pending.presented:
            self.invalidate("invalidated")
            raise DomainError(
                409, "PREVIEW_NOT_PRESENTED", "Ask for a new preview before approving."
            )
        expected = {
            "ordinary": "approve",
            "budget": "approve_budget",
            "high_value": "approve_high_value",
        }
        if action != expected[stage]:
            raise DomainError(
                409, "APPROVAL_MISMATCH", "Use the acknowledgment for the current step."
            )
        if self.cart["version"] != pending.display.quote.cart_version:
            self.invalidate("invalidated")
            raise DomainError(409, "CONFIRMATION_STALE", "The cart changed. Ask for a new preview.")
        self.metrics.safety.append(f"approved_{stage}")
        if stage == "ordinary" and pending.display.quote.requires_budget_override:
            pending.display.stage = "budget"
            await self.show_preview(pending)
            return
        if stage == "budget":
            pending.budget_approved = True
        pending.display.stage = "placing"
        await self.checkpoint()
        try:
            placed = await self.tool(
                bridge,
                "place_order",
                {
                    "confirmation_id": pending.credential.get_secret_value(),
                    "approve_budget_override": pending.budget_approved,
                    "approve_high_value": stage == "high_value",
                },
            )
        except DomainError as error:
            if error.code == "HIGH_VALUE_APPROVAL_REQUIRED" and stage != "high_value":
                pending.display.stage = "high_value"
                await self.show_preview(pending)
                return
            if error.code in {"WRITE_UNCERTAIN", "CONFIRMATION_USED"}:
                pending.display.stage = "uncertain"
            else:
                self.invalidate(
                    "expired" if error.code == "CONFIRMATION_EXPIRED" else "invalidated"
                )
            raise
        await self.record_order(placed)

    async def record_order(self, order: Payload) -> None:
        self.turn.state.last_order_id = UUID(order["order_id"])
        self.turn.state.pending = None
        self.turn.state.approval_outcome = "completed"
        self.turn.state.recommendations = []
        self.turn.state.selected_dish_id = None
        await self.checkpoint()
        self.emit("order_placed", private_order_projection(order))
        self.say(f"Your simulated order was placed. Current status is {order['status']}.")

    async def recover_order(self, bridge: McpBridge, pending: Pending) -> None:
        receipt = await self.write(self.store.placement_receipt, self.turn, pending)
        if receipt is not None:
            result = await self.tool(bridge, "track_order", {"order_id": str(receipt)})
            await self.record_order(result)
        elif pending.display.expires_at <= datetime.now(UTC):
            self.invalidate("expired")
            self.say(
                "The quote expired without a recorded order. Review your cart before continuing."
            )
        else:
            pending.display.stage = "uncertain"
            self.say(
                "I could not verify the earlier placement yet. Check history before trying again."
            )

    def catalogue_arguments(
        self, name: str, args: Payload, replacement: Replacement | None = None
    ) -> Payload:
        state = self.turn.state
        args = apply_tool_constraints(name, args, state.constraints)
        if name == "search_restaurants" and state.cuisine is not None:
            args["cuisine"] = state.cuisine
        min_spice = None if replacement and replacement.less_spicy else state.min_spice
        max_spice = None if replacement and replacement.more_spicy else state.max_spice
        minimum = max(min_spice or 0, args.get("min_spice_level", 0))
        maximum = min(max_spice if max_spice is not None else 5, args.get("max_spice_level", 5))
        if state.mild_checkout:
            maximum = min(maximum, 2)
        if replacement:
            old = replacement.line["dish"]
            if replacement.less_spicy:
                maximum = min(maximum, old["spice_level"] - 1)
            if replacement.more_spicy:
                minimum = max(minimum, old["spice_level"] + 1)
            if replacement.cheaper:
                price = (old["price_paise"] - 1) // PAISE_PER_RUPEE
                args["max_price"] = min(args.get("max_price", price), price)
        if minimum > maximum:
            raise DomainError(
                409, "REPLACEMENT_MISMATCH", "No listed spice level fits those limits."
            )
        return {**args, "min_spice_level": minimum, "max_spice_level": maximum}

    async def catalogue_turn(self, bridge: McpBridge, request: CatalogueRequest) -> None:
        state = self.turn.state
        portions = request.portions if request.quantity is None else request.quantity
        if not 1 <= portions <= MAX_LINE_QUANTITY:
            self.clarify(f"How many portions would you like, from 1 to {MAX_LINE_QUANTITY}?")
            return
        if request.quantity is not None and self.cart["items"]:
            self.clarify("Which dish should I add to your existing cart?")
            return
        args: Payload = {}
        if request.query:
            args["query"] = request.query
        if request.restaurant_name:
            args["query"] = request.restaurant_name
        if request.light:
            args["max_spice_level"] = 2
        args = self.catalogue_arguments("search_restaurants", args)
        if request.cuisine:
            args["cuisine"] = request.cuisine
        cap = state.constraints.max_total
        if cap is not None:
            unit_limit = cap // portions
            args["max_price"] = min(args.get("max_price", unit_limit), unit_limit)
        result = await self.tool(bridge, "search_restaurants", args)
        matches = recommendations("search_restaurants", result)
        if request.query:
            matches = [dish for dish in matches if request.query in normalize(dish["name"])]
        if request.restaurant_name:
            matches = [
                dish
                for dish in matches
                if normalize(dish["restaurant_name"]) == request.restaurant_name
            ]
        state.clarification = None
        if request.quantity and matches:
            chosen = (
                min(matches, key=lambda dish: (dish["spice_level"], dish["price_paise"]))
                if request.light
                else matches[0]
            )
            await self.publish_recommendations([chosen], portions=portions)
            await self.prepare_order(bridge, chosen["dish_id"], request.quantity)
            return
        await self.publish_recommendations(
            matches, portions=portions, alternatives=bool(request.conflict and matches)
        )
        if request.conflict:
            self.say(
                "The requested dish conflicts with your listed "
                f"{request.conflict.value} exclusion. "
                + (
                    "These alternatives match your filters. Choose one if you’d like it instead."
                    if matches
                    else "I found no compatible alternative in your delivery city."
                )
            )
        elif request.restaurant_name and not matches:
            self.say(
                "I could not find an open restaurant with that name "
                "and an eligible menu in your delivery city."
            )
        elif request.restaurants and matches:
            names = list(dict.fromkeys(dish["restaurant_name"] for dish in matches))
            self.say("Matching restaurants: " + ", ".join(names) + ". Here are eligible dishes.")
        elif matches and portions > 1:
            self.say(
                f"These choices fit {portions} portions of one dish. Card prices are per portion."
            )
        elif matches:
            self.say("These dishes match your filters. Check the listed allergens and ETA.")
        else:
            subject = "restaurants" if request.restaurants else "dishes"
            if request.cuisine == "Desserts" and not request.restaurants:
                subject = "desserts"
            quantity = f" for {portions} portions" if portions > 1 else ""
            self.say(
                f"I found no matching {subject}{quantity} in your delivery city "
                "within your constraints."
            )

    async def prepare_order(self, bridge: McpBridge, dish_id: str, quantity: int) -> None:
        await self.add_choice(bridge, dish_id, quantity)
        await self.preview(bridge)

    async def meal_turn(
        self,
        bridge: McpBridge,
        *,
        period: MealPeriod | None = None,
        portions: int = 1,
        dish_query: str | None = None,
        favourites: bool = False,
        order_usual: bool = False,
    ) -> None:
        if not 1 <= portions <= MAX_LINE_QUANTITY:
            self.clarify("How many portions would you like?")
            return
        if order_usual and self.cart["items"]:
            self.clarify(
                "Your cart already has items. Should I keep it or clear it "
                "before preparing your usual?"
            )
            return
        self.turn.state.clarification = None
        args = self.catalogue_arguments("search_restaurants", {"portions": portions})
        if period is not None:
            args["period"] = period.value
        if dish_query is not None:
            if len(dish_query) > 120:
                self.clarify("Which dish name should I look for?")
                return
            args["dish_query"] = dish_query
        if (cap := self.turn.state.constraints.max_total) is not None:
            args["max_total"] = cap
        result = await self.tool(bridge, "meal_recommendations", args)
        eligible = result["favourites"] if favourites else result["items"]
        if order_usual and result["usual_id"]:
            usual = [item for item in eligible if item["dish_id"] == result["usual_id"]]
            if len(usual) == 1:
                await self.publish_recommendations(usual, portions=portions)
                await self.prepare_order(bridge, usual[0]["dish_id"], portions)
                return
        await self.publish_recommendations(eligible, portions=portions)
        if favourites:
            if order_usual and eligible:
                self.clarify("Which of these past favourites should I prepare?")
            elif eligible:
                self.say("These dishes from your delivered orders still match your filters.")
            else:
                self.say(
                    "I found no available favourites from your delivered orders "
                    "that match your filters."
                )
        elif not eligible and dish_query:
            self.clarify(
                "I found no matching dish within your filters. Would you like alternatives?"
            )
        elif not eligible:
            self.say("I found no matching meal options in your delivery city within your filters.")
        elif dish_query:
            self.say("These matching dishes fit your filters. Check the listed allergens and ETA.")
        elif result["matched_period"]:
            label = result["period"].replace("_", "-")
            self.say(
                f"Here are eligible {label} picks. Check the listed allergens and delivery ETA."
            )
        else:
            self.say(
                "I found other eligible dishes. The catalogue has no close match "
                "for that meal time."
            )

    async def add_choice(self, bridge: McpBridge, dish_id: str, quantity: int) -> None:
        await self.tool(
            bridge,
            "add_to_cart",
            apply_tool_constraints(
                "add_to_cart",
                {
                    "dish_id": dish_id,
                    "quantity": quantity,
                    "expected_version": self.cart["version"],
                },
                self.turn.state.constraints,
            ),
        )
        self.turn.state.selected_dish_id = dish_id

    async def related_choices(
        self, bridge: McpBridge, *, cheaper: bool, milder: bool, target: str | None = None
    ) -> None:
        state = self.turn.state
        lines = self.cart["items"]
        candidates: list[tuple[Payload, int]] = (
            [(line["dish"], line["quantity"]) for line in lines]
            if lines
            else [(dish, state.recommendation_portions) for dish in state.recommendations]
        )
        if target is not None:
            candidates = [
                pair
                for pair in candidates
                if target in normalize(pair[0]["name"]) or target == pair[0]["dish_id"].casefold()
            ]
        if len(candidates) != 1:
            self.clarify("Which dish should I look for an alternative to?")
            return
        item, portions = candidates[0]
        price = item["price_paise"]
        if cheaper and (not isinstance(price, int) or price < 1):
            self.say("I couldn’t verify a lower price for this dish.")
            return
        if milder and item["spice_level"] == 0:
            self.say("That dish already has the lowest listed spice level.")
            return
        filters = self.catalogue_arguments(
            "get_menu",
            {"restaurant_id": item["restaurant_id"]},
            Replacement({"dish": item}, cheaper, milder, False),
        )
        if state.constraints.max_total is not None:
            portion_cap = state.constraints.max_total // portions
            filters["max_price"] = min(filters.get("max_price", portion_cap), portion_cap)
        data = await self.tool(bridge, "get_menu", filters)
        matches = [
            dish for dish in recommendations("get_menu", data) if dish["dish_id"] != item["dish_id"]
        ]
        await self.publish_recommendations(matches, portions=portions)
        self.say(
            "These alternatives match your filters at the same restaurant."
            if matches
            else "I found no matching alternative at the same restaurant within your filters."
        )

    async def order_history_turn(self, bridge: McpBridge, text: str) -> None:
        history = await self.tool(bridge, "list_orders", {"limit": 4})
        orders = history["items"]
        if not orders:
            self.say("You haven’t placed an order yet. I can help you find a meal.")
            return
        if ORDER_HISTORY.fullmatch(text):
            rows = [
                f"{order['restaurant_name']} · {order['status'].replace('_', ' ').lower()}"
                for order in orders
            ]
            self.say("Recent orders: " + "; ".join(rows) + ". Open Orders to see the details.")
            return
        if LAST_ORDER.fullmatch(text):
            last = orders[0]
            self.emit("order_status", private_order_projection(last))
            items = ", ".join(f"{item['quantity']} × {item['name']}" for item in last["items"])
            self.say(f"Your last order from {last['restaurant_name']} included {items}.")
            return
        previous = next((order for order in orders if order["status"] == "DELIVERED"), None)
        if previous is None:
            self.say(
                "I found no delivered orders to use for a suggestion. I can look for a fresh match."
            )
            return
        try:
            filters = self.catalogue_arguments(
                "get_menu", {"restaurant_id": previous["restaurant_id"], "limit": 25}
            )
            data = await self.tool(bridge, "get_menu", filters)
            previous_ids = {item["dish_id"] for item in previous["items"]}
            data["menu"]["items"].sort(key=lambda dish: dish["dish_id"] not in previous_ids)
            matches = recommendations("get_menu", data)
        except DomainError as error:
            if error.code != "NOT_FOUND":
                raise
            matches = []
        await self.publish_recommendations(matches)
        if not matches:
            self.say(
                "I couldn’t find eligible dishes from your recent restaurant in this delivery city."
            )
        else:
            self.say(
                "These dishes from your recent restaurant match your current filters. "
                "Choose a dish, or open Orders to review the original basket."
            )

    async def choose_ordinal(
        self, bridge: McpBridge, verb: str, index: int, *, quantity: int | None = None
    ) -> None:
        state = self.turn.state
        if verb == "remove":
            lines = self.cart["items"]
            if index >= len(lines):
                self.clarify("Which item in your current cart should I remove?")
                return
            await self.tool(
                bridge,
                "remove_from_cart",
                {
                    "dish_id": lines[index]["dish"]["dish_id"],
                    "expected_version": self.cart["version"],
                },
            )
            self.say("I removed that item from your cart.")
            return
        if index >= len(state.recommendations):
            self.clarify("Which recommendation do you mean? I can look up fresh options.")
            return
        portions = state.recommendation_portions if quantity is None else quantity
        if not 1 <= portions <= MAX_LINE_QUANTITY:
            self.clarify(f"How many portions would you like, from 1 to {MAX_LINE_QUANTITY}?")
            return
        choice = str(state.recommendations[index]["dish_id"])
        if verb == "order":
            if self.cart["items"]:
                self.clarify("Should I preview your current cart or add that recommendation first?")
                return
            await self.prepare_order(bridge, choice, portions)
        else:
            await self.add_choice(bridge, choice, portions)
            self.say("I added the selected recommendation to your cart.")

    async def plan(
        self,
        bridge: McpBridge,
        text: str,
        allowed: set[str],
        reference: str | None,
        *,
        preview_after_add: bool,
        replacement: Replacement | None,
    ) -> None:
        provider = self.provider
        if self.live_blocked:
            raise DomainError(
                403,
                "EVAL_LIVE_DISABLED",
                "Live Genie is disabled for evaluators. You can still use MCP and the menu.",
            )
        if provider is None:
            disabled = self.settings.genie_provider_mode == "disabled" or (
                self.settings.genie_provider_mode == "auto"
                and self.settings.app_env == "production"
            )
            raise DomainError(
                503,
                "PROVIDER_DISABLED" if disabled else "PROVIDER_NOT_CONFIGURED",
                "Genie’s model is unavailable for this request. Try a specific cuisine, "
                "your recent orders, or your cart.",
            )
        allowed = allowed - {"view_cart"}
        definitions = await bridge.definitions(allowed)
        state = self.turn.state
        context = json.dumps(
            {
                "delivery_city": self.turn.delivery_city,
                "request_constraints": state.constraints.model_dump(mode="json", exclude_none=True),
                "cart_constraints": self.cart.get("active_constraints"),
                "profile_exclusions": sorted(self.turn.profile_allergens),
                "cart": [
                    {
                        "dish_id": item["dish"]["dish_id"],
                        "name": redact(item["dish"]["name"]),
                        "quantity": item["quantity"],
                    }
                    for item in self.cart.get("items", [])[:6]
                ],
                "clarification": state.clarification,
                "recent_recommendations": [model_dish(dish) for dish in state.recommendations[:3]],
                "cuisine": state.cuisine,
                "min_spice_level": state.min_spice,
                "max_spice_level": state.max_spice,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        messages: list[Payload] = [{"role": "system", "content": SYSTEM}]
        messages.extend(
            {"role": role, "content": content[:180]} for role, content in self.turn.history[-2:]
        )
        messages.append(
            {"role": "user", "content": f"Current application data: {context}\nRequest: {text}"}
        )
        self.turn.state.clarification = None
        changed: str | None = None
        feedback: str | None = None
        read = False
        missed_query = False
        seen: set[str] = set()
        named = NAMED_ORDER.fullmatch(normalize(text)) if preview_after_add else None
        ordered_units = portion_count(named["units"]) if named and named["units"] else None
        if ordered_units is not None and not 1 <= ordered_units <= MAX_LINE_QUANTITY:
            self.clarify(f"How many portions would you like, from 1 to {MAX_LINE_QUANTITY}?")
            return
        for _ in range(self.settings.genie_provider_requests):
            if (
                len(json.dumps({"messages": messages, "tools": definitions}))
                > self.settings.genie_context_chars
            ):
                raise DomainError(409, "CONTEXT_LIMIT", "The turn reached its context limit.")
            self.metrics.provider_requests += 1
            try:
                async with asyncio.timeout(self.settings.genie_provider_seconds):
                    reply = await provider.complete(messages, definitions)
            except DomainError as error:
                if error.code in {
                    "PROVIDER_BUSY",
                    "PROVIDER_RATE_LIMITED",
                    "PROVIDER_DAILY_LIMIT",
                    "PROVIDER_REQUEST_TOO_LARGE",
                }:
                    self.metrics.provider_requests -= 1
                raise
            except TimeoutError:
                raise DomainError(
                    504, "PROVIDER_TIMEOUT", "The model timed out. Try again."
                ) from None
            self.metrics.usage(reply)
            calls = reply.message.tool_calls or []
            call_ids = {call.id for call in calls}
            if (
                len(call_ids) != len(calls)
                or seen & call_ids
                or any(
                    redact(call.id) != call.id or redact(call.function.name) != call.function.name
                    for call in calls
                )
            ):
                raise DomainError(422, "INVALID_TOOL_ARGUMENTS", "Tool metadata was invalid.")
            seen.update(call_ids)
            if not calls:
                if named and not changed and not self.cart["items"] and not missed_query:
                    selected = next(
                        (
                            dish
                            for dish in self.final_dishes
                            if named["dish"]
                            in {normalize(dish["name"]), dish["dish_id"].casefold()}
                        ),
                        None,
                    )
                    if selected is not None:
                        await self.prepare_order(bridge, selected["dish_id"], ordered_units or 1)
                        return
                if changed:
                    self.say(
                        {
                            "add_to_cart": "I added the dish to your cart.",
                            "replace_cart_item": "I replaced the dish in your cart.",
                            "remove_from_cart": "I removed the dish from your cart.",
                        }.get(changed, "I updated the quantity in your cart.")
                        + " Review the items, total, and delivery estimate."
                    )
                elif self.final_dishes:
                    if feedback or missed_query:
                        self.say(
                            (feedback or "No exact match was found.")
                            + " These alternatives fit your filters."
                        )
                    else:
                        self.say(
                            "These dishes match your filters. Check the listed allergens and ETA."
                        )
                elif feedback:
                    self.say(feedback)
                elif read and self.turn.state.constraints.max_eta_minutes is not None:
                    eta = self.turn.state.constraints.max_eta_minutes
                    unit = "minute" if eta == 1 else "minutes"
                    self.say(
                        f"The catalogue returned no matching dishes within {eta} {unit}. "
                        "Would you like to change the delivery-time limit?"
                    )
                elif read and self.turn.state.constraints.max_total is not None:
                    cap = self.turn.state.constraints.max_total
                    self.say(
                        f"The catalogue returned no matching dishes within ₹{cap}. "
                        "Try another cuisine."
                    )
                elif read:
                    self.say(
                        "The catalogue returned no matching dishes. Try another cuisine or dish."
                    )
                else:
                    self.clarify(grounded_clarification(reply.message.content))
                return
            messages.append(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            **c.model_dump(),
                            "function": {
                                "name": c.function.name,
                                "arguments": redact(c.function.arguments),
                            },
                        }
                        for c in calls
                    ],
                }
            )
            for call in calls:
                name = call.function.name
                try:
                    if name not in allowed or name == "place_order":
                        raise DomainError(
                            422, "TOOL_NOT_ALLOWED", "That action is not authorized in this turn."
                        )
                    try:
                        raw = json.loads(redact(call.function.arguments))
                    except ValueError:
                        raise DomainError(
                            422, "INVALID_TOOL_ARGUMENTS", "Tool arguments were invalid."
                        ) from None
                    if not isinstance(raw, dict):
                        raise DomainError(
                            422, "INVALID_TOOL_ARGUMENTS", "Tool arguments were invalid."
                        )
                    if name in CATALOGUE_TOOLS:
                        raw.pop("city", None)
                    args = validated_arguments(name, raw)
                    if name in EDITS:
                        args["expected_version"] = self.cart["version"]
                        if name == "add_to_cart" and ordered_units is not None:
                            args["quantity"] = ordered_units
                        target = "old_dish_id" if name == "replace_cart_item" else "dish_id"
                        if reference and args.get(target) != reference:
                            raise DomainError(
                                422, "ITEM_REFERENCE_MISMATCH", "Choose the referenced cart item."
                            )
                        if changed:
                            raise DomainError(
                                422, "EDIT_LIMIT", "Only one cart edit is allowed per turn."
                            )
                        if name in {"add_to_cart", "replace_cart_item"}:
                            candidate = args.get(
                                "new_dish_id" if name == "replace_cart_item" else target
                            )
                            known = {
                                item["dish_id"]: item
                                for item in [*self.turn.state.recommendations, *self.final_dishes]
                            } | {
                                item["dish"]["dish_id"]: item["dish"] for item in self.cart["items"]
                            }
                            explicit = set(re.findall(r"\bD\d{4}\b", text))
                            if candidate not in known and candidate not in explicit:
                                raise DomainError(
                                    422,
                                    "DISH_NOT_DISCOVERED",
                                    "Look up the dish before editing the cart.",
                                )
                            if replacement and name == "replace_cart_item":
                                replacement.verify(known.get(candidate))
                                args["quantity"] = replacement.line["quantity"]
                    args = (
                        self.catalogue_arguments(name, args, replacement)
                        if name in CATALOGUE_TOOLS
                        else apply_tool_constraints(name, args, self.turn.state.constraints)
                    )
                    result = await self.tool(bridge, name, args)
                    if name in EDITS:
                        changed = name
                        if name == "add_to_cart" and preview_after_add:
                            await self.preview(bridge)
                            return
                        data = {"version": result["version"], "total_paise": result["total_paise"]}
                    elif name in {"search_restaurants", "get_menu"}:
                        read = True
                        if name == "get_menu" and not result["restaurant"]["is_open"]:
                            feedback = COMMERCE_FEEDBACK["RESTAURANT_CLOSED"]
                        matches = recommendations(name, result)
                        missed_query |= bool(args.get("query") and not matches)
                        self.final_dishes = matches
                        await self.publish_recommendations(
                            matches, alternatives=bool(missed_query and matches)
                        )
                        data = {"items": [model_dish(dish) for dish in matches[:3]]}
                    else:
                        data = {
                            "version": result["version"],
                            "total_paise": result["total_paise"],
                            "dish_ids": [item["dish"]["dish_id"] for item in result["items"]],
                        }
                except DomainError as error:
                    if error.code in {"WRITE_UNCERTAIN", "TOOL_LIMIT", "MCP_UNAVAILABLE"}:
                        raise
                    self.metrics.safety.append(error.code)
                    current_feedback = COMMERCE_FEEDBACK.get(error.code)
                    if error.code == "ALLERGEN_CONFLICT":
                        current_feedback = allergen_feedback(
                            set(error.details.get("allergens", "").split(","))
                        )
                    feedback = current_feedback or feedback
                    self.emit(
                        "error",
                        {
                            "code": error.code,
                            "message": current_feedback or error.message,
                            "retryable": False,
                        },
                    )
                    data = {"error": error.code}
                    if hint := TOOL_RECOVERY.get(error.code):
                        data["next_step"] = hint
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": json.dumps(data, ensure_ascii=False, separators=(",", ":")),
                    }
                )
        raise DomainError(409, "PROVIDER_LIMIT", "This turn reached its model request limit.")

    async def dispatch(self, bridge: McpBridge, text: str, approval: Approval | None) -> None:
        state = self.turn.state
        question_form = is_question(text)
        interpretation = LanguageTurn(text) if approval else interpret(text)
        self.hinglish = interpretation.hinglish
        text = interpretation.text
        self.cart = await self.tool(bridge, "view_cart", {})
        had_recommendations = bool(state.recommendations)
        if state.recommendations and (
            state.recommendation_cart_version != self.cart["version"]
            or state.recommendation_profile_version != self.turn.profile_version
        ):
            state.clear_selection()
            await self.checkpoint()
        pending = state.pending
        recovering_placement = pending and pending.display.stage in {"placing", "uncertain"}
        recovering = (
            recovering_placement or state.cart_uncertain or state.order_uncertain is not None
        )
        consent_question = None
        if approval is None and question_form:
            candidate = text.rstrip(" .!！。" + QUESTION_MARKS)
            approval_question = text_approval(candidate) or re.search(
                r"\b(?:approve|confirm|place)\b.*\b(?:order|quote|budget|high value)\b",
                text,
                re.I,
            )
            cancellation_question = re.search(
                r"\b(?:cancel\b.*\border|order\b.*\bcancel)\b", text, re.I
            )
            if approval_question:
                consent_question = (
                    "Use the displayed checkout action when you are ready to approve."
                )
            elif cancellation_question and not self.voice:
                consent_question = (
                    "Would you like to cancel? Open that order and choose Cancel order."
                )
        action = (
            None
            if question_form or interpretation.clarify or interpretation.browse
            else text_approval(text)
        )
        if approval:
            action = approval.action
        if action and not recovering:
            if pending is None:
                if action == "reject":
                    self.say("Okay. No order was submitted for this request.")
                    return
                raise DomainError(
                    409, "APPROVAL_REQUIRED", "Ask for a checkout preview before approving."
                )
            if self.voice and action != "reject":
                self.say(
                    "For a spoken request, use the visible approval button to place the order."
                )
                return
            if action != "reject":
                if state.unresolved_condition or state.unverified_ingredients:
                    self.clarify("What restriction should apply before checkout?")
                    return
                self.check_checkout_spice()
                check_quote(pending.display.quote.model_dump(mode="json"), state.constraints)
            await self.process_approval(bridge, pending, action, approval)
            return
        normalized = normalize(text)
        if not recovering and normalized in {"show my cart", "view my cart", "what's in my cart"}:
            self.emit("cart_updated", self.cart)
            self.say("Here is the current cart.")
            return
        if not recovering and (
            ORDER_HISTORY.fullmatch(normalized) or LAST_ORDER.fullmatch(normalized)
        ):
            await self.order_history_turn(bridge, normalized)
            return
        address_request = r"\b(?:delivery address|(?:change|set|update) (?:my |the )?address)\b"
        ai_quota = False
        resumed_quota = False
        if state.quota_request is not None:
            original, state.quota_request = state.quota_request, None
            if normalized in {"food", "budget", "food budget", "my food budget"}:
                text = FOOD_QUOTA.sub("within my food budget", original)
                normalized = normalize(text)
                resumed_quota = True
            elif normalized in {"ai", "ai quota", "ai usage", "ai usage allowance"}:
                ai_quota = True
        address = re.search(address_request, normalized)
        ai_quota = ai_quota or bool(MODEL_QUOTA.search(normalized))
        needs_quota = FOOD_QUOTA.search(normalized) or re.fullmatch(
            r"(?:show(?: me)? |what(?: is|'s) )?(?:my |the )?quota\??", normalized
        )
        asks_budget = re.fullmatch(
            r"(?:show(?: me)? |what(?: is|'s) )(?:my |the )?(?:default |food )?budget\??",
            normalized,
        )
        # A delivery instruction may precede dietary or price limits. A bare street
        # number has no monetary cue and must not be interpreted as a budget.
        policy_text = MODEL_QUOTA.sub("", FOOD_QUOTA.sub("", normalized))
        uses_budget = bool(FOOD_BUDGET.search(policy_text))
        policy_text = FOOD_BUDGET.sub("", policy_text)
        prior_constraints = state.constraints.model_copy(deep=True)
        if consent_question:
            policy_text = re.sub(r"\bbudget\b(?!\s+(?:is |of |to )?\d)", "", policy_text)
        question = None if asks_budget else apply_text_constraints(state, policy_text.strip())
        condition = re.match(
            r"^(?:yes|haan|han|approve|confirm)\b.*?\b(agar|only if|if|unless)\b\s*(.*)",
            normalized,
        )
        mild_condition = False
        if condition:
            terms = condition[2]
            limits = parse_limits(MODEL_QUOTA.sub("", terms))
            exclusions, clarification = read_allergen_exclusions(terms, None)
            mild_condition = condition[1] != "unless" and bool(CONDITIONAL_MILD.search(terms))
            if mild_condition:
                state.mild_checkout = True
                state.min_spice, state.max_spice = None, 2
            # A budget question already blocks edits until the user supplies a total.
            # Do not require an unrelated reset after the requested answer arrives.
            budget_prompt = state.budget_clarification is not None and bool(
                re.fullmatch(
                    r"(?:(?:you can )?(?:meet|respect) |(?:it is |it's )?(?:within|under) )?"
                    r"(?:my |the )?(?:food )?budget",
                    terms,
                )
            )
            supported = (
                mild_condition
                or limits.total is not None
                or limits.unit is not None
                or limits.minutes is not None
                or exclusions
                or clarification
            )
            state.unresolved_condition = condition[1] == "unless" or (
                not budget_prompt and (not supported or unknown_condition(terms))
            )
        state.unverified_ingredients = list(
            dict.fromkeys((*state.unverified_ingredients, *interpretation.unverified_ingredients))
        )
        if not interpretation.clarify and re.search(
            r"(?<!non[- ])\b(?:veg|vegetarian|jain)\b", normalized
        ):
            state.unverified_ingredients = [
                ingredient
                for ingredient in state.unverified_ingredients
                if not re.fullmatch(MEAT, ingredient)
            ]
        if state.unverified_ingredients and question is None:
            question = (
                "The catalogue cannot verify individual ingredients. "
                "Would you like vegetarian options instead?"
                if all(
                    re.fullmatch(MEAT, ingredient) for ingredient in state.unverified_ingredients
                )
                else "The catalogue cannot verify this ingredient exclusion. "
                "Would you like to clear the request and choose a listed restriction?"
            )
        if uses_budget:
            default = self.cart["default_budget_paise"] // PAISE_PER_RUPEE
            previous = state.constraints.max_total
            state.constraints.max_total = default if previous is None else min(previous, default)
            state.clear_selection()
        changed = prior_constraints != state.constraints
        if (
            pending is not None
            and not recovering_placement
            and (not consent_question or changed or question)
        ):
            self.invalidate("invalidated")
        if question or condition or interpretation.clarify or changed or address or needs_quota:
            state.clear_selection()
            revoke = bool(question or state.unresolved_condition or mild_condition)
            if pending and changed:
                try:
                    check_quote(pending.display.quote.model_dump(mode="json"), state.constraints)
                except DomainError:
                    revoke = True
            await self.write(
                self.store.checkpoint,
                self.turn,
                pending if revoke and not recovering_placement else None,
            )
        if (
            had_recommendations
            and not state.recommendations
            and (
                recovering
                or question
                or address
                or needs_quota
                or consent_question
                or condition
                or state.unresolved_condition
                or interpretation.clarify
            )
        ):
            self.emit("recommendations", {"items": [], "portions": 1, "alternatives": False})
        if recovering_placement and pending is not None:
            await self.recover_order(bridge, pending)
            return
        if state.cart_uncertain:
            state.cart_uncertain = False
            await self.checkpoint()
            self.emit("cart_updated", self.cart)
            self.say(
                "I refreshed the cart after the connection issue. Review it before the next edit."
            )
            return
        if state.order_uncertain is not None:
            order = await self.tool(bridge, "track_order", {"order_id": str(state.order_uncertain)})
            state.order_uncertain = None
            await self.checkpoint()
            self.emit("order_status", private_order_projection(order))
            self.say(
                f"I checked the earlier request. The current order status is {order['status']}."
            )
            return
        if outside_delivery_city(text, self.turn.delivery_city):
            raise DomainError(409, "CITY_MISMATCH", "Search within your profile’s delivery city.")
        if question:
            if interpretation.browse and state.localized_browse_request is None:
                state.localized_browse_request = redact(text)
            if state.allergen_clarification is not None and state.allergen_request is None:
                state.allergen_request = redact(text)
            if state.budget_clarification is not None and state.budget_request is None:
                state.budget_request = redact(text)
            await self.checkpoint()
            self.clarify(question)
            return
        if consent_question:
            self.clarify(consent_question)
            return
        if address:
            self.say("Update your delivery address through your profile.")
            return
        if ai_quota:
            self.say("Genie has a shared model usage limit. Menu and cart tools remain available.")
            return
        if needs_quota:
            state.quota_request = (
                redact(normalized) if FOOD_QUOTA.search(normalized) else "show my budget"
            )
            self.clarify("Do you mean your food budget or your AI usage allowance?")
            await self.checkpoint()
            return
        if asks_budget:
            default = self.cart["default_budget_paise"] / PAISE_PER_RUPEE
            self.say(f"Your default food budget is ₹{default:,.2f} per order.")
            return
        if resumed_quota:
            request = read_only_catalogue(normalized)
            query = re.search(r"\b(?:show|find|list)\b.*", normalized)
            if request is None and query:
                request = read_only_catalogue(query[0])
            if request is not None:
                await self.catalogue_turn(bridge, request)
            else:
                self.clarify("Which meal should I look for within your food budget?")
            return
        if condition or state.unresolved_condition:
            if mild_condition and not state.unresolved_condition:
                self.clarify(
                    "Which dish should I replace if the cart contains anything above 2/5 spice? "
                    "Request a fresh checkout preview after reviewing the cart."
                )
                return
            self.clarify(
                "What restriction should apply before checkout?"
                if state.unresolved_condition
                else "Review the updated restrictions and request a fresh checkout preview."
            )
            return
        if resume_request := state.allergen_request or state.budget_request:
            state.allergen_request = state.budget_request = None
            saved_browse, state.localized_browse_request = state.localized_browse_request, None
            state.clarification = None
            await self.checkpoint()
            if interpretation.clarify:
                self.clarify("Please clarify what you’d like me to do.")
            elif saved_browse is not None:
                period = requested_meal(saved_browse, localized=True)
                localized_request = localized_catalogue(saved_browse, dish_context=bool(period))
                if period:
                    await self.meal_turn(
                        bridge,
                        period=period,
                        portions=localized_request.portions,
                        dish_query=localized_request.query,
                    )
                else:
                    await self.catalogue_turn(bridge, localized_request)
            elif request := read_only_catalogue(normalize(resume_request)):
                await self.catalogue_turn(bridge, request)
            else:
                self.clarify("I saved those restrictions. Which meal should I look for?")
            return
        if interpretation.clarify:
            self.clarify("Please clarify what you’d like me to do.")
            return
        if limits_only(normalized) or ALLERGY_DECLARATION.fullmatch(normalized):
            self.say("I saved these limits for your next request.")
            return
        if interpretation.alternative:
            dish_name, cheaper = interpretation.alternative
            await self.related_choices(
                bridge, cheaper=cheaper, milder=not cheaper, target=dish_name
            )
            return
        if re.fullmatch(
            r"(?:what(?:'s| is) my usual|my usual dinner|suggest my favou?rites|order my usual)\??",
            normalized,
        ):
            await self.meal_turn(
                bridge, favourites=True, order_usual=normalized.startswith("order")
            )
            return
        period = requested_meal(normalized, localized=interpretation.browse)
        if period or re.fullmatch(r"what should i eat right now\??", normalized):
            meal = localized_catalogue(normalized, dish_context=True)
            await self.meal_turn(
                bridge,
                period=period,
                portions=meal.portions,
                dish_query=meal.query if interpretation.browse else None,
            )
            return
        if SIMILAR_ORDER.fullmatch(normalized):
            await self.order_history_turn(bridge, normalized)
            return
        if interpretation.browse:
            if not normalized:
                self.clarify("Which dish would you like?")
                return
            exclusions = set(state.constraints.exclude_allergens) | self.turn.profile_allergens
            exclusions.update(
                Allergen(label) for label in self.cart["active_constraints"]["exclude_allergens"]
            )
            requested = catalogue_request(normalized, exclusions)
            await self.catalogue_turn(
                bridge,
                requested
                if requested is not None and requested.quantity is None
                else localized_catalogue(normalized),
            )
            return
        if re.fullmatch(
            r"(?:(?:can you )?find (?:me )?a cheaper alternative|something cheaper)\??", normalized
        ):
            await self.related_choices(bridge, cheaper=True, milder=False)
            return
        if normalized in {"show me alternatives", "something different", "less spicy"}:
            await self.related_choices(bridge, cheaper=False, milder=normalized == "less spicy")
            return
        if normalized == "actually, the other one":
            self.clarify("Which recommendation do you mean?")
            return
        if not question_form and (ordinal := ORDINAL_PORTIONS.fullmatch(normalized)):
            await self.choose_ordinal(
                bridge, "add", ORDINALS[ordinal[2]], quantity=portion_count(ordinal[1])
            )
            return
        intent = intent_for(text)
        if intent.clarification:
            self.clarify(intent.clarification)
            return
        if intent.tools == {"preview_order"}:
            await self.preview(bridge)
            return
        if intent.tools == {"view_cart"}:
            self.emit("cart_updated", self.cart)
            self.say("Here is the current cart.")
            return
        for name in ("track_order", "cancel_order"):
            if intent.tools == {name}:
                if name == "cancel_order" and question_form and not self.voice:
                    self.clarify(
                        "Would you like to cancel? Open that order and choose Cancel order."
                    )
                    return
                try:
                    identity = mentioned_order(
                        text, state.last_order_id if name == "track_order" else None
                    )
                except DomainError as error:
                    self.clarify(error.message)
                    return
                if identity is None:
                    page = await self.tool(bridge, "list_orders", {"limit": 50})
                    owned = page["items"]
                    options = [
                        order
                        for order in owned
                        if order["status"] not in {"DELIVERED", "CANCELLED"}
                    ]
                    if name == "track_order" and not options and len(owned) == 1:
                        options = owned
                    if len(options) == 1 and not page["has_more"]:
                        identity = UUID(options[0]["order_id"])
                if identity is None:
                    self.clarify("Which order ID should I use?")
                    return
                tool = "track_order" if name == "cancel_order" and self.voice else name
                if tool == "cancel_order":
                    state.order_uncertain = identity
                    await self.checkpoint()
                try:
                    result = await self.tool(bridge, tool, {"order_id": str(identity)})
                except DomainError as error:
                    if tool == "cancel_order" and error.code != "WRITE_UNCERTAIN":
                        state.order_uncertain = None
                    raise
                state.order_uncertain = None
                state.last_order_id = UUID(result["order_id"])
                self.emit("order_status", private_order_projection(result))
                if name == "cancel_order" and self.voice:
                    self.say(
                        "Use Cancel order on this order’s tracking card to review and confirm."
                        if result["cancellable"]
                        else "This order is past the cancellation window."
                    )
                else:
                    self.say(f"The current order status is {result['status']}.")
                return
        if intent.tools == {"clear_cart"}:
            await self.tool(bridge, "clear_cart", {"expected_version": self.cart["version"]})
            self.say("Your cart is empty.")
            return
        items = self.cart["items"]
        if normalized == "remove that" and interpretation.hinglish:
            if len(items) != 1:
                self.clarify("Which dish should I change?")
                return
            await self.choose_ordinal(bridge, "remove", 0)
            return
        if ordinal := ORDINAL_ACTION.fullmatch(normalized):
            await self.choose_ordinal(bridge, ordinal[1], ORDINALS[ordinal[2]])
            return
        if normalized in {"order this", "order it", "order that"}:
            if items and (
                not state.recommendations
                or (len(items) == 1 and items[0]["dish"]["dish_id"] == state.selected_dish_id)
            ):
                await self.preview(bridge)
            elif not items and len(state.recommendations) == 1:
                await self.choose_ordinal(bridge, "order", 0)
            else:
                self.clarify("Which dish or cart should I prepare for checkout?")
            return
        quantity_lines = items
        quantity = quantity_edit(normalized)
        if interpretation.hinglish and (
            edit := re.fullmatch(r"make the (\w+) item ([0-9]+)", normalized)
        ):
            if (index := ORDINALS.get(edit[1])) is not None:
                quantity_lines = items[index : index + 1]
                quantity = int(edit[2])
        if quantity is not None:
            if len(quantity_lines) != 1:
                self.clarify(
                    "Which dish should I change?" if items else "Which dish would you like?"
                )
                return
            line = quantity_lines[0]
            units = line["quantity"] + 1 if quantity == "increment" else quantity
            if not 1 <= units <= MAX_LINE_QUANTITY:
                self.clarify(f"How many portions would you like, from 1 to {MAX_LINE_QUANTITY}?")
                return
            await self.tool(
                bridge,
                "update_cart_item",
                apply_tool_constraints(
                    "update_cart_item",
                    {
                        "dish_id": line["dish"]["dish_id"],
                        "quantity": units,
                        "expected_version": self.cart["version"],
                    },
                    state.constraints,
                ),
            )
            state.clarification = None
            self.say("I updated the quantity. Review the cart total and delivery estimate.")
            return
        excludes = set(state.constraints.exclude_allergens) | self.turn.profile_allergens
        excludes.update(
            Allergen(label) for label in self.cart["active_constraints"]["exclude_allergens"]
        )
        if request := catalogue_request(normalized, excludes):
            await self.catalogue_turn(bridge, request)
            return
        if request := read_only_catalogue(normalized):
            await self.catalogue_turn(bridge, request)
            return
        reference = None
        replacement = None
        if "replace_cart_item" in intent.tools:
            target = SWAP_TARGET.search(normalized)
            if target and (index := ORDINALS.get(target[1].partition(" ")[0])) is not None:
                options = items[index : index + 1]
            elif target and target[1] not in {"it", "that", "that dish", "this", "this dish"}:
                options = [
                    line
                    for line in items
                    if target[1] in normalize(line["dish"]["name"])
                    or target[1] == line["dish"]["dish_id"].casefold()
                ]
            else:
                options = items
            if len(options) != 1:
                self.clarify(
                    "Which dish should I change?" if items else "Which dish would you like?"
                )
                return
            reference = options[0]["dish"]["dish_id"]
            if any(term in normalized for term in ("less spicy", "more spicy", "cheaper")):
                replacement = Replacement(
                    options[0],
                    "cheaper" in normalized,
                    "less spicy" in normalized,
                    "more spicy" in normalized,
                )
        if intent.referential:
            if intent.tools & EDITS == {"add_to_cart"} and re.search(r"\bfirst\b", text, re.I):
                if state.recommendations:
                    reference = str(state.recommendations[0]["dish_id"])
                else:
                    self.clarify("Which dish would you like? I can look up fresh recommendations.")
                    return
            if len(items) != 1:
                if reference is None:
                    self.clarify(
                        "Which dish should I change?" if items else "Which dish would you like?"
                    )
                    return
            elif reference is None:
                reference = items[0]["dish"]["dish_id"]
        await self.plan(
            bridge,
            text,
            intent.tools,
            reference,
            preview_after_add=intent.preview_after_add,
            replacement=replacement,
        )

    async def run(self, text: str, approval: Approval | None, *, voice: bool = False) -> None:
        status = "completed"
        self.voice = voice
        try:
            async with asyncio.timeout(self.settings.genie_turn_seconds):
                async with connect(self.settings.genie_mcp_url, self.token) as client:
                    await self.dispatch(
                        McpBridge(client, self.settings.genie_tool_seconds), text, approval
                    )
        except asyncio.CancelledError:
            status = "cancelled"
            self.summary = (
                "This turn was cancelled. Refresh the conversation to check the latest state."
            )
        except BaseExceptionGroup as group:
            matched, rest = group.split(DomainError)
            if rest or matched is None:
                self.fail("TURN_FAILED", "Genie could not finish this turn.")
            else:
                error = matched.exceptions[0]
                while isinstance(error, BaseExceptionGroup):
                    error = error.exceptions[0]
                assert isinstance(error, DomainError)
                self.fail(error.code, error.message, error.retry_after)
            status = "failed"
        except DomainError as error:
            self.fail(error.code, error.message, error.retry_after)
            status = "failed"
        except TimeoutError:
            self.fail(
                "TURN_TIMEOUT",
                "Genie reached the turn timeout. Check the latest cart or order state.",
            )
            status = "failed"
        except Exception:
            self.fail("TURN_FAILED", "Genie could not finish this turn.")
            status = "failed"
        try:
            await self.write(
                self.store.finish,
                self.turn,
                status,
                self.summary,
                self.metrics.finish(
                    self.provider.model if self.provider else None,
                    (
                        self.provider.provider_name
                        if isinstance(self.provider, LimitedProvider)
                        else type(self.provider).__name__
                        if self.provider
                        else None
                    ),
                    status,
                    self.trace_id,
                ),
            )
        except Exception:
            logger.warning("Genie turn outcome could not be stored, trace_id=%s", self.trace_id)
            self.fail("HISTORY_UNAVAILABLE", "Refresh history or the latest cart and order state.")
            status = "failed"
        finally:
            self.emit("done", {"outcome": status, "final_message_id": f"{self.turn.id}:assistant"})
            self.queue.put_nowait(None)

    def fail(self, code: str, message: str, retry_after: int | None = None) -> None:
        if message == "Commerce could not apply that request." and code in {
            "REQUEST_BUDGET_EXCEEDED",
            "UNIT_PRICE_EXCEEDED",
        }:
            message = COMMERCE_FEEDBACK[code]
        if self.hinglish:
            message = local_reply(message)
        self.metrics.safety.append(code)
        self.emit(
            "error",
            {
                "code": code,
                "message": message,
                "retryable": retry_after is not None
                or code in {"MCP_UNAVAILABLE", "PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE"},
                **({"retry_after_seconds": retry_after} if retry_after is not None else {}),
            },
        )
        self.summary = message
