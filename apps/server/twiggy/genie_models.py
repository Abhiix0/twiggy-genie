from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from twiggy.models import SCHEMA, Base


class Conversation(Base):
    __tablename__ = "genie_conversations"
    __table_args__ = (
        UniqueConstraint("id", "user_id"),
        CheckConstraint("version >= 0", name="version"),
        Index("ix_genie_conversations_owner_updated", "user_id", "updated_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(BigInteger, default=0)
    state: Mapped[dict[str, object]] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Turn(Base):
    __tablename__ = "genie_turns"
    __table_args__ = (
        ForeignKeyConstraint(
            ["conversation_id", "user_id"],
            [f"{SCHEMA}.genie_conversations.id", f"{SCHEMA}.genie_conversations.user_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("conversation_id", "request_id"),
        UniqueConstraint("conversation_id", "sequence", name="uq_genie_turn_sequence"),
        CheckConstraint(
            "status IN ('running', 'completed', 'failed', 'cancelled', 'interrupted')",
            name="status",
        ),
        CheckConstraint("sequence > 0 AND lease_expires_at > created_at", name="lease"),
        Index(
            "uq_genie_turn_active_owner",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID]
    user_id: Mapped[UUID]
    request_id: Mapped[UUID]
    sequence: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    metrics: Mapped[dict[str, object]] = mapped_column(JSONB, default=dict)


class Message(Base):
    __tablename__ = "genie_messages"
    __table_args__ = (CheckConstraint("role IN ('user', 'assistant')", name="role"),)

    turn_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.genie_turns.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(9), primary_key=True)
    content: Mapped[str] = mapped_column(Text)


class ToolRun(Base):
    __tablename__ = "genie_tool_runs"
    __table_args__ = (CheckConstraint("sequence > 0 AND duration_ms >= 0", name="metrics"),)

    turn_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.genie_turns.id", ondelete="CASCADE"), primary_key=True
    )
    sequence: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    duration_ms: Mapped[int]
    outcome: Mapped[str] = mapped_column(String(64))
