import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr, model_validator
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from twiggy.errors import DomainError
from twiggy.genie_models import Conversation, Message, ToolRun, Turn
from twiggy.identity import token_hash
from twiggy.models import Cart, Profile, User
from twiggy.order_models import CheckoutConfirmation, Order
from twiggy.order_schemas import Quote
from twiggy.schemas import CartConstraints, Input
from twiggy.values import Allergen, Cuisine

type Stage = Literal["ordinary", "budget", "high_value", "placing", "uncertain"]
type Action = Literal["approve", "approve_budget", "approve_high_value", "reject"]

SECRET = re.compile(
    r"(?i)\b(?:tg_(?:eval_|mcp_(?:confirm_)?|confirm_)|gsk_|sk-)[a-z0-9_-]{8,}"
    r"|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"
    r"|\bbearer\s+[\w.~-]{8,}|\bpostgres(?:ql)?(?:\+psycopg)?://[^\s]+"
)


def redact(text: str) -> str:
    return SECRET.sub("[redacted]", text)


class PublicPreview(BaseModel):
    preview_id: UUID
    stage: Stage
    expires_at: datetime
    quote: Quote


class Pending(BaseModel):
    display: PublicPreview
    credential: SecretStr
    budget_approved: bool = False
    presented: bool = False


class ConversationState(BaseModel):
    constraints: CartConstraints = Field(default_factory=CartConstraints)
    clarification: str | None = None
    allergen_clarification: Literal["nuts", "label"] | None = None
    allergen_request: str | None = None
    localized_browse_request: str | None = None
    unverified_ingredients: list[str] = Field(default_factory=list)
    budget_clarification: str | None = None
    budget_request: str | None = None
    quota_request: str | None = None
    unresolved_condition: bool = False
    mild_checkout: bool = False
    pending: Pending | None = None
    approval_outcome: str | None = None
    last_order_id: UUID | None = None
    cart_uncertain: bool = False
    order_uncertain: UUID | None = None
    recommendations: list[dict[str, object]] = Field(default_factory=list)
    recommendation_portions: int = 1
    recommendation_profile_version: int | None = None
    recommendation_cart_version: int | None = None
    selected_dish_id: str | None = None
    cuisine: Cuisine | None = None
    min_spice: int | None = None
    max_spice: int | None = None

    @model_validator(mode="before")
    @classmethod
    def migrate_ingredient_exclusion(cls, value: object) -> object:
        if isinstance(value, dict) and isinstance(
            legacy := value.get("unverified_ingredient"), str
        ):
            return {"unverified_ingredients": [legacy], **value}
        return value

    def clear_selection(self) -> None:
        self.recommendations = []
        self.recommendation_portions = 1
        self.recommendation_profile_version = None
        self.recommendation_cart_version = None
        self.selected_dish_id = None


class CreateConversation(Input):
    title: str = Field(default="New conversation", min_length=1, max_length=80)


class UserMessage(Input):
    request_id: UUID
    text: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    source: Literal["text", "voice"] = "text"
    expected_version: int | None = Field(default=None, strict=True, ge=0)


class Approval(Input):
    request_id: UUID
    preview_id: UUID
    action: Action


class ConversationView(BaseModel):
    id: UUID
    title: str
    version: int
    updated_at: datetime
    pending: PublicPreview | None
    clarification: str | None
    approval_outcome: str | None
    last_order_id: UUID | None
    constraints: CartConstraints


class TraceView(BaseModel):
    sequence: int
    name: str
    duration_ms: int
    outcome: str


class TurnView(BaseModel):
    id: UUID
    request_id: UUID
    sequence: int
    status: str
    user: str | None
    assistant: str | None
    metrics: dict[str, object]
    tools: list[TraceView]


class History(BaseModel):
    conversation: ConversationView
    turns: list[TurnView]
    recommendations: list[dict[str, object]]
    recommendation_portions: int


@dataclass(frozen=True)
class ActiveTurn:
    id: UUID
    conversation_id: UUID
    owner: UUID
    state: ConversationState
    history: list[tuple[str, str]]
    delivery_city: str | None
    profile_allergens: frozenset[Allergen] = frozenset()
    profile_version: int | None = None


def state_for(row: Conversation) -> ConversationState:
    return ConversationState.model_validate(row.state)


def public_view(row: Conversation) -> ConversationView:
    state = state_for(row)
    return ConversationView(
        id=row.id,
        title=row.title,
        version=row.version,
        updated_at=row.updated_at,
        pending=state.pending.display if state.pending else None,
        clarification=state.clarification,
        approval_outcome=state.approval_outcome,
        last_order_id=state.last_order_id,
        constraints=state.constraints,
    )


class Store:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @staticmethod
    def owned(session: Session, owner: UUID, identity: UUID) -> Conversation:
        row = session.scalar(
            select(Conversation).where(
                Conversation.id == identity,
                Conversation.user_id == owner,
            )
        )
        if row is None:
            raise DomainError(404, "NOT_FOUND", "Conversation not found.")
        return row

    def create(self, owner: UUID, title: str) -> ConversationView:
        with Session(self.engine) as session, session.begin():
            row = Conversation(user_id=owner, title=redact(title))
            session.add(row)
            session.flush()
            return public_view(row)

    def list(self, owner: UUID, limit: int, offset: int) -> list[ConversationView]:
        with Session(self.engine) as session:
            rows = session.scalars(
                select(Conversation)
                .where(Conversation.user_id == owner)
                .order_by(Conversation.updated_at.desc(), Conversation.id)
                .limit(limit)
                .offset(offset)
            )
            return [public_view(row) for row in rows]

    def history(self, owner: UUID, identity: UUID, limit: int, offset: int) -> History:
        with Session(self.engine) as session:
            conversation = self.owned(session, owner, identity)
            turns = list(
                session.scalars(
                    select(Turn)
                    .where(Turn.conversation_id == identity)
                    .order_by(Turn.sequence.desc())
                    .limit(limit)
                    .offset(offset)
                )
            )
            ids = [turn.id for turn in turns]
            messages = {
                (m.turn_id, m.role): m.content
                for m in session.scalars(select(Message).where(Message.turn_id.in_(ids)))
            }
            traces: dict[UUID, list[TraceView]] = {}
            for run in session.scalars(
                select(ToolRun).where(ToolRun.turn_id.in_(ids)).order_by(ToolRun.sequence)
            ):
                traces.setdefault(run.turn_id, []).append(
                    TraceView(
                        sequence=run.sequence,
                        name=run.name,
                        duration_ms=run.duration_ms,
                        outcome=run.outcome,
                    )
                )
            state = state_for(conversation)
            if state.recommendations:
                versions = session.execute(
                    select(Profile.version, Cart.version)
                    .join(Cart, Cart.user_id == Profile.user_id)
                    .where(Profile.user_id == owner)
                ).one_or_none()
                if versions != (
                    state.recommendation_profile_version,
                    state.recommendation_cart_version,
                ):
                    state.recommendations = []
            return History(
                conversation=public_view(conversation),
                recommendations=state.recommendations,
                recommendation_portions=state.recommendation_portions,
                turns=[
                    TurnView(
                        id=t.id,
                        request_id=t.request_id,
                        sequence=t.sequence,
                        status=t.status,
                        user=messages.get((t.id, "user")),
                        assistant=messages.get((t.id, "assistant")),
                        metrics=t.metrics,
                        tools=traces.get(t.id, []),
                    )
                    for t in reversed(turns)
                ],
            )

    def begin(
        self,
        owner: UUID,
        identity: UUID,
        request_id: UUID,
        content: str,
        seconds: int,
        *,
        expected_version: int | None = None,
    ) -> ActiveTurn:
        with Session(self.engine) as session, session.begin():
            session.scalar(select(User.id).where(User.id == owner).with_for_update())
            conversation = self.owned(session, owner, identity)
            prior = session.scalar(
                select(Turn.id).where(
                    Turn.conversation_id == identity,
                    Turn.request_id == request_id,
                )
            )
            if prior is not None:
                raise DomainError(
                    409, "TURN_REPLAY", "This request already has a turn. Read history."
                )
            if expected_version is not None and conversation.version != expected_version:
                raise DomainError(
                    409,
                    "CONVERSATION_VERSION_CONFLICT",
                    "The choices changed. Review the latest conversation.",
                )
            now = datetime.now(UTC)
            session.execute(
                update(Turn)
                .where(
                    Turn.user_id == owner,
                    Turn.status == "running",
                    Turn.lease_expires_at <= now,
                )
                .values(status="interrupted", metrics={"outcome": "interrupted"})
            )
            if session.scalar(
                select(Turn.id).where(Turn.user_id == owner, Turn.status == "running")
            ):
                raise DomainError(
                    409, "TURN_IN_PROGRESS", "An existing Genie turn is still running."
                )
            previous = list(
                session.execute(
                    select(Message.role, Message.content)
                    .join(Turn, Message.turn_id == Turn.id)
                    .where(Turn.conversation_id == identity, Turn.status == "completed")
                    .order_by(Turn.sequence.desc(), Message.role)
                    .limit(12)
                )
            )
            conversation.version += 1
            conversation.updated_at = now
            turn = Turn(
                conversation_id=identity,
                user_id=owner,
                request_id=request_id,
                sequence=conversation.version,
                status="running",
                created_at=now,
                lease_expires_at=now + timedelta(seconds=seconds + 30),
            )
            session.add(turn)
            session.flush()
            session.add(Message(turn_id=turn.id, role="user", content=content))
            profile = session.get(Profile, owner)
            return ActiveTurn(
                turn.id,
                identity,
                owner,
                state_for(conversation),
                [(role, text) for role, text in reversed(previous)],
                profile.city if profile else None,
                frozenset(Allergen(label) for label in profile.allergens)
                if profile
                else frozenset(),
                profile.version if profile else None,
            )

    @staticmethod
    def active(session: Session, turn: ActiveTurn) -> Turn | None:
        return session.scalar(
            select(Turn)
            .where(
                Turn.id == turn.id,
                Turn.user_id == turn.owner,
                Turn.status == "running",
            )
            .with_for_update()
        )

    @staticmethod
    def save_state(row: Conversation, state: ConversationState) -> None:
        value = state.model_dump(mode="json")
        if state.pending is not None:
            value["pending"]["credential"] = state.pending.credential.get_secret_value()
        row.state = value

    def checkpoint(self, turn: ActiveTurn, revoke: Pending | None = None) -> None:
        with Session(self.engine) as session, session.begin():
            active = self.active(session, turn)
            if active is None:
                raise DomainError(409, "TURN_INTERRUPTED", "This turn is no longer active.")
            if revoke is not None:
                session.execute(
                    update(CheckoutConfirmation)
                    .where(
                        CheckoutConfirmation.user_id == turn.owner,
                        CheckoutConfirmation.token_hash
                        == token_hash(revoke.credential.get_secret_value()),
                        CheckoutConfirmation.consumed_at.is_(None),
                        CheckoutConfirmation.invalidated_at.is_(None),
                    )
                    .values(invalidated_at=datetime.now(UTC))
                )
            self.save_state(self.owned(session, turn.owner, turn.conversation_id), turn.state)

    def trace(self, turn: ActiveTurn, trace: TraceView) -> None:
        with Session(self.engine) as session, session.begin():
            if self.active(session, turn) is not None:
                session.add(ToolRun(turn_id=turn.id, **trace.model_dump()))

    def finish(self, turn: ActiveTurn, status: str, text: str, metrics: dict[str, object]) -> None:
        with Session(self.engine) as session, session.begin():
            row = self.active(session, turn)
            if row is None:
                return
            row.status = status
            row.metrics = metrics
            self.save_state(self.owned(session, turn.owner, turn.conversation_id), turn.state)
            session.add(Message(turn_id=turn.id, role="assistant", content=redact(text)))

    def cancel(self, owner: UUID, identity: UUID, turn_id: UUID) -> None:
        with Session(self.engine) as session, session.begin():
            self.owned(session, owner, identity)
            row = session.scalar(
                select(Turn)
                .where(
                    Turn.id == turn_id,
                    Turn.user_id == owner,
                    Turn.conversation_id == identity,
                )
                .with_for_update()
            )
            if row is None:
                raise DomainError(404, "NOT_FOUND", "Turn not found.")
            if row.status == "running":
                row.cancel_requested = True

    def cancelled(self, turn: ActiveTurn) -> bool:
        with Session(self.engine) as session:
            return bool(session.scalar(select(Turn.cancel_requested).where(Turn.id == turn.id)))

    def placement_receipt(self, turn: ActiveTurn, pending: Pending) -> UUID | None:
        # Bind recovery to the exact quote. Only MCP can place or track it.
        with Session(self.engine) as session:
            return session.scalar(
                select(Order.id)
                .join(
                    CheckoutConfirmation,
                    CheckoutConfirmation.id == Order.confirmation_id,
                )
                .where(
                    Order.user_id == turn.owner,
                    CheckoutConfirmation.user_id == turn.owner,
                    CheckoutConfirmation.token_hash
                    == token_hash(pending.credential.get_secret_value()),
                )
            )
