from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import DateTime, func, select
from sqlalchemy.orm import Session

type Clock = Callable[[Session], datetime]


def database_now(session: Session) -> datetime:
    # now() is fixed at transaction start, so it can be stale after waiting for a row lock.
    instant: datetime | None = session.scalar(
        select(func.clock_timestamp(type_=DateTime(timezone=True)))
    )
    assert instant is not None
    return instant.astimezone(UTC)
