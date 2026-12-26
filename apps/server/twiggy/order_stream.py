import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from time import monotonic

from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from twiggy.errors import DomainError
from twiggy.order_lifecycle import TERMINAL
from twiggy.order_schemas import OrderTracking


async def tracking_events(
    first: OrderTracking,
    snapshot: Callable[[], OrderTracking],
    *,
    elapsed: Callable[[], float] = monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> AsyncIterator[str]:
    deadline = elapsed() + 55
    heartbeat = elapsed() + 12
    current, previous = first, None
    while True:
        if current != previous:
            yield f"event: snapshot\ndata: {current.model_dump_json()}\n\n"
            previous = current
        if current.status in TERMINAL:
            return
        await sleep(3)
        if elapsed() >= deadline:
            return
        try:
            current = await run_in_threadpool(snapshot)
        except DomainError, SQLAlchemyError:
            yield 'event: unavailable\ndata: {"code":"TRACKING_INTERRUPTED"}\n\n'
            return
        if elapsed() >= heartbeat:
            yield ": heartbeat\n\n"
            heartbeat = elapsed() + 12
