import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from ipaddress import IPv6Address, ip_address, ip_network
from uuid import UUID, uuid4

from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from twiggy.config import Settings
from twiggy.errors import DomainError
from twiggy.genie_provider import DefinitiveProviderError, Payload, Provider, ProviderReply
from twiggy.quota_models import ProviderLease, QuotaWindow

MINUTE = 60
DAY = 86_400
PROVIDER_LOCK = 506_605


def database_time(session: Session) -> datetime:
    result: datetime = session.execute(select(func.clock_timestamp())).scalar_one()
    return result


def peer_bucket(host: str | None, window: int) -> str:
    try:
        address = ip_address(host or "")
        if isinstance(address, IPv6Address):
            address = (
                address.ipv4_mapped or ip_network(f"{address}/64", strict=False).network_address
            )
        peer = str(address)
    except ValueError:
        peer = "unknown"
    return hashlib.sha256(f"{window}:{peer}".encode()).hexdigest()


def blocked(code: str, message: str, seconds: int) -> DomainError:
    return DomainError(429, code, message, retry_after=max(1, seconds))


def charge_requests(
    session: Session, rules: list[tuple[str, int, int]], current: int, code: str, message: str
) -> None:
    for bucket, duration, limit in rules:
        window = current - current % duration
        statement = insert(QuotaWindow).values(
            bucket=bucket, window_start=window, requests=1, tokens=0, cost_nanos=0
        )
        accepted = session.scalar(
            statement.on_conflict_do_update(
                index_elements=[QuotaWindow.bucket, QuotaWindow.window_start],
                set_={"requests": QuotaWindow.requests + 1},
                where=QuotaWindow.requests < limit,
            ).returning(QuotaWindow.requests)
        )
        if accepted is None:
            raise blocked(code, message, duration - current % duration)


def admit_eval(session: Session, settings: Settings, host: str | None) -> None:
    now = int(database_time(session).timestamp())
    charge_requests(
        session,
        [
            ("eval-day", DAY, settings.eval_global_tokens_per_day),
            ("eval-global", MINUTE, settings.eval_global_tokens_per_minute),
            (
                f"eval-ip:{peer_bucket(host, now // MINUTE)}",
                MINUTE,
                settings.eval_tokens_per_minute,
            ),
        ],
        now,
        "RATE_LIMITED",
        "Evaluator token issuance is temporarily limited. Try again after the indicated wait.",
    )


def admit_turn(engine: Engine, settings: Settings, user: UUID, host: str | None) -> None:
    with Session(engine) as session, session.begin():
        now = int(database_time(session).timestamp())
        charge_requests(
            session,
            [
                ("genie-global", MINUTE, settings.genie_global_requests_per_minute),
                (f"genie-user:{user}", MINUTE, settings.genie_user_requests_per_minute),
                (
                    f"genie-ip:{peer_bucket(host, now // MINUTE)}",
                    MINUTE,
                    settings.genie_ip_requests_per_minute,
                ),
            ],
            now,
            "GENIE_RATE_LIMITED",
            "Genie received too many requests. Try again shortly or use the menu and cart.",
        )


@dataclass(frozen=True)
class Reservation:
    lease: UUID
    day: int
    minute: int
    tokens: int
    cost_nanos: int


class ProviderQuota:
    def __init__(self, engine: Engine, settings: Settings) -> None:
        self.engine = engine
        self.settings = settings

    def cost(self, prompt: int, completion: int) -> int:
        return prompt * (self.settings.genie_input_price_nanos or 0) + completion * (
            self.settings.genie_output_price_nanos or 0
        )

    def reserve(self, prompt: int, completion: int) -> Reservation:
        settings = self.settings
        total, cost = prompt + completion, self.cost(prompt, completion)
        with Session(self.engine) as session, session.begin():
            session.execute(select(func.pg_advisory_xact_lock(PROVIDER_LOCK)))
            now = database_time(session)
            current = int(now.timestamp())
            day = current - current % DAY
            minute = current - current % MINUTE
            session.execute(delete(ProviderLease).where(ProviderLease.expires_at <= now))
            leases = session.scalars(
                select(ProviderLease.expires_at).order_by(ProviderLease.expires_at)
            ).all()
            if len(leases) >= settings.genie_provider_concurrency:
                raise blocked(
                    "PROVIDER_BUSY",
                    "Genie's model is busy. Try again shortly.",
                    int((leases[0] - now).total_seconds()) + 1,
                )
            charge_requests(
                session,
                [("provider-minute", MINUTE, settings.genie_provider_calls_per_minute)],
                current,
                "PROVIDER_RATE_LIMITED",
                "Genie's model is at its request limit. Try again shortly.",
            )
            if settings.genie_provider_tokens_per_minute is not None:
                current_minute = session.get(QuotaWindow, ("provider-minute", minute))
                previous_minute = session.get(QuotaWindow, ("provider-minute", minute - MINUTE))
                assert current_minute is not None
                # Include the full previous bucket so crossing a minute boundary cannot burst.
                previous_tokens = previous_minute.tokens if previous_minute is not None else 0
                if (
                    previous_tokens + current_minute.tokens + total
                    > settings.genie_provider_tokens_per_minute
                ):
                    raise blocked(
                        "PROVIDER_RATE_LIMITED",
                        "Genie's model is at its token limit. Try again shortly.",
                        MINUTE - current % MINUTE,
                    )
                current_minute.tokens += total
            window = session.get(QuotaWindow, ("provider-day", day))
            if window is None:
                window = QuotaWindow(
                    bucket="provider-day", window_start=day, requests=0, tokens=0, cost_nanos=0
                )
                session.add(window)
            if (
                window.requests >= settings.genie_provider_calls_per_day
                or window.tokens + total > settings.genie_provider_tokens_per_day
                or (
                    settings.genie_provider_budget_nanos is not None
                    and window.cost_nanos + cost > settings.genie_provider_budget_nanos
                )
            ):
                raise blocked(
                    "PROVIDER_DAILY_LIMIT",
                    "Genie's daily model limit is reached. You can still use the menu and cart.",
                    DAY - current % DAY,
                )
            window.requests += 1
            window.tokens += total
            window.cost_nanos += cost
            lease = uuid4()
            session.add(
                ProviderLease(
                    id=lease,
                    expires_at=now + timedelta(seconds=settings.genie_provider_seconds + 15),
                )
            )
        return Reservation(lease, day, minute, total, cost)

    def finish(self, reservation: Reservation, reply: ProviderReply | None) -> None:
        with Session(self.engine) as session, session.begin():
            session.execute(select(func.pg_advisory_xact_lock(PROVIDER_LOCK)))
            released = session.scalar(
                delete(ProviderLease)
                .where(ProviderLease.id == reservation.lease)
                .returning(ProviderLease.id)
            )
            if released and reply is not None and reply.usage is not None:
                usage = reply.usage
                cost = self.cost(usage.prompt_tokens, usage.completion_tokens)
                actual = max(usage.total_tokens, usage.prompt_tokens + usage.completion_tokens)
                if self.settings.genie_provider_tokens_per_minute is not None:
                    session.execute(
                        update(QuotaWindow)
                        .where(
                            QuotaWindow.bucket == "provider-minute",
                            QuotaWindow.window_start == reservation.minute,
                        )
                        .values(tokens=QuotaWindow.tokens + actual - reservation.tokens)
                    )
                session.execute(
                    update(QuotaWindow)
                    .where(
                        QuotaWindow.bucket == "provider-day",
                        QuotaWindow.window_start == reservation.day,
                    )
                    .values(
                        tokens=QuotaWindow.tokens + actual - reservation.tokens,
                        cost_nanos=QuotaWindow.cost_nanos + cost - reservation.cost_nanos,
                    )
                )


class LimitedProvider:
    def __init__(self, inner: Provider, quota: ProviderQuota) -> None:
        self.inner = inner
        self.quota = quota
        self.model = inner.model
        self.provider_name = type(inner).__name__

    async def complete(self, messages: list[Payload], tools: list[Payload]) -> ProviderReply:
        # Byte-level tokenization can use at most one token per input byte. Reserve
        # additional space for the provider's private message and tool framing.
        prompt = (
            len(
                json.dumps(
                    {"messages": messages, "tools": tools},
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            )
            + 2048
        )
        settings = self.quota.settings
        request_ceiling = min(
            settings.genie_provider_tokens_per_minute or settings.genie_provider_tokens_per_day,
            settings.genie_provider_tokens_per_day,
        )
        if prompt + settings.genie_output_tokens > request_ceiling:
            raise DomainError(
                422, "PROVIDER_REQUEST_TOO_LARGE", "Try a shorter request or a new conversation."
            )
        reservation = await run_in_threadpool(
            self.quota.reserve, prompt, settings.genie_output_tokens
        )
        try:
            async with asyncio.timeout(settings.genie_provider_seconds):
                reply = await self.inner.complete(messages, tools)
        except DefinitiveProviderError:
            await run_in_threadpool(self.quota.finish, reservation, None)
            raise
        # When completion is uncertain, leave both its reservation and a bounded lease in place.
        await run_in_threadpool(self.quota.finish, reservation, reply)
        return reply
