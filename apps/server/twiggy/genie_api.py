import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from twiggy.api_routes import private_response
from twiggy.config import Settings
from twiggy.errors import DomainError
from twiggy.genie_agent import Event, Runner
from twiggy.genie_provider import Provider
from twiggy.genie_state import (
    Approval,
    ConversationView,
    CreateConversation,
    History,
    Store,
    UserMessage,
    redact,
)
from twiggy.identity import Principal, SupabaseVerifier, resolve_principal
from twiggy.quotas import admit_turn

router = APIRouter(prefix="/api/genie/conversations", dependencies=[Depends(private_response)])


@dataclass(frozen=True)
class Runtime:
    settings: Settings
    provider: Provider | None
    capacity: asyncio.Semaphore
    live: bool


def store_from_request(request: Request) -> Store:
    engine: Engine | None = request.app.state.engine
    if engine is None:
        raise DomainError(503, "SERVICE_UNAVAILABLE", "Database unavailable.")
    return Store(engine)


DatabaseStore = Annotated[Store, Depends(store_from_request)]


def authenticate(request: Request, store: DatabaseStore) -> Principal:
    verifier: SupabaseVerifier | None = request.app.state.supabase_verifier
    with Session(store.engine) as session, session.begin():
        return resolve_principal(session, request.headers.getlist("authorization"), verifier)


Owner = Annotated[Principal, Depends(authenticate)]
Limit = Annotated[int, Query(ge=1, le=50)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


@router.post("", status_code=201)
def create(
    store: DatabaseStore, owner: Owner, data: CreateConversation | None = None
) -> ConversationView:
    return store.create(owner.user_id, data.title if data else "New conversation")


@router.get("")
def list_conversations(
    store: DatabaseStore,
    owner: Owner,
    limit: Limit = 20,
    offset: Offset = 0,
) -> list[ConversationView]:
    return store.list(owner.user_id, limit, offset)


@router.get("/{id}")
def history(
    id: UUID,
    store: DatabaseStore,
    owner: Owner,
    limit: Limit = 20,
    offset: Offset = 0,
) -> History:
    return store.history(owner.user_id, id, limit, offset)


async def start(
    request: Request,
    identity: UUID,
    store: Store,
    owner: Principal,
    request_id: UUID,
    text: str,
    approval: Approval | None,
    *,
    voice: bool = False,
    expected_version: int | None = None,
) -> StreamingResponse:
    runtime: Runtime = request.app.state.genie
    if runtime.capacity.locked():
        raise DomainError(
            429, "GENIE_BUSY", "Genie is at capacity. Try again shortly.", retry_after=1
        )
    await runtime.capacity.acquire()
    try:
        await run_in_threadpool(
            admit_turn,
            store.engine,
            runtime.settings,
            owner.user_id,
            request.client.host if request.client else None,
        )
        turn = await run_in_threadpool(
            store.begin,
            owner.user_id,
            identity,
            request_id,
            text,
            runtime.settings.genie_turn_seconds,
            expected_version=expected_version,
        )
        bearer = request.headers["authorization"].partition(" ")[2]
    except BaseException:
        runtime.capacity.release()
        raise

    async def events() -> AsyncIterator[str]:
        queue: asyncio.Queue[Event | None] = asyncio.Queue()
        runner = Runner(
            runtime.settings,
            runtime.provider,
            store,
            turn,
            bearer,
            run_in_threadpool,
            queue,
            live_blocked=runtime.live
            and owner.kind == "eval"
            and not runtime.settings.genie_eval_live_enabled,
        )
        task = asyncio.create_task(runner.run(text, approval, voice=voice))
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=2)
                except TimeoutError:
                    if task.done():
                        break
                    try:
                        cancelled = await run_in_threadpool(store.cancelled, turn)
                    except SQLAlchemyError:
                        if not task.done():
                            runner.fail(
                                "HISTORY_UNAVAILABLE",
                                "Genie could not check this turn. Refresh history and the cart.",
                            )
                            task.cancel()
                    else:
                        if cancelled and not task.done():
                            task.cancel()
                    yield ": heartbeat\n\n"
                    continue
                if event is None:
                    break
                yield f"id: {event.seq}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"
                if event.type == "confirmation_required":
                    runner.preview_sent.set()
        finally:
            if not task.done():
                task.cancel()
            try:
                with CancelScope(shield=True):
                    await asyncio.gather(task, return_exceptions=True)
            finally:
                runtime.capacity.release()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "X-Turn-Id": str(turn.id)},
    )


@router.post("/{id}/messages")
async def message(
    id: UUID,
    data: UserMessage,
    request: Request,
    store: DatabaseStore,
    owner: Owner,
) -> StreamingResponse:
    return await start(
        request,
        id,
        store,
        owner,
        data.request_id,
        redact(data.text),
        None,
        voice=data.source == "voice",
        expected_version=data.expected_version,
    )


@router.post("/{id}/approve")
async def approve(
    id: UUID,
    data: Approval,
    request: Request,
    store: DatabaseStore,
    owner: Owner,
) -> StreamingResponse:
    return await start(request, id, store, owner, data.request_id, data.action, data)


@router.post("/{id}/turns/{turn_id}/cancel", status_code=202)
def cancel(id: UUID, turn_id: UUID, store: DatabaseStore, owner: Owner) -> Response:
    store.cancel(owner.user_id, id, turn_id)
    return Response(status_code=202, headers={"Cache-Control": "no-store"})
