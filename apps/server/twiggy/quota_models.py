from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index
from sqlalchemy.orm import Mapped, mapped_column

from twiggy.models import Base


class QuotaWindow(Base):
    __tablename__ = "quota_windows"
    __table_args__ = (
        CheckConstraint("requests >= 0 AND tokens >= 0 AND cost_nanos >= 0", name="nonnegative"),
        Index("ix_quota_windows_window_start", "window_start"),
    )

    bucket: Mapped[str] = mapped_column(primary_key=True)
    window_start: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    requests: Mapped[int] = mapped_column(BigInteger)
    tokens: Mapped[int] = mapped_column(BigInteger)
    cost_nanos: Mapped[int] = mapped_column(BigInteger)


class ProviderLease(Base):
    __tablename__ = "provider_leases"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
