import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

import jwt
from jwt import PyJWKClient, PyJWTError
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from twiggy.errors import DomainError
from twiggy.models import AccessToken, Cart, Profile, User
from twiggy.schemas import EvalInput
from twiggy.values import CITY_CENTERS, PAISE_PER_RUPEE, City

EVAL_SCOPE = "eval:commerce"
EVAL_BEARER = re.compile(r"tg_eval_[A-Za-z0-9_-]{43}")
MCP_SCOPE = "mcp:commerce"
MCP_BEARER = re.compile(r"tg_mcp_[A-Za-z0-9_-]{43}")
MCP_ACCESS_TOKEN_TTL = timedelta(days=30)
ALGORITHMS = ("ES256", "RS256")


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    kind: Literal["human", "eval"]


def unauthenticated() -> DomainError:
    return DomainError(401, "UNAUTHENTICATED", "A valid bearer token is required.")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class SupabaseVerifier:
    def __init__(self, project_url: str, audience: str) -> None:
        self.issuer = f"{project_url}/auth/v1"
        self.audience = audience
        self.jwks = PyJWKClient(f"{self.issuer}/.well-known/jwks.json", lifespan=60, timeout=3)
        self.jwks_lock = Lock()

    def subject(self, token: str) -> UUID:
        try:
            header = jwt.get_unverified_header(token)
            key_id = header.get("kid")
            if not isinstance(key_id, str) or not key_id or header.get("alg") not in ALGORITHMS:
                raise unauthenticated()
            with self.jwks_lock:
                key = next(
                    (key for key in self.jwks.get_signing_keys() if key.key_id == key_id), None
                )
            if key is None or key.algorithm_name != header["alg"]:
                raise unauthenticated()
            claims = jwt.decode(
                token,
                key,
                algorithms=ALGORITHMS,
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
            if (
                claims.get("role") != "authenticated"
                or claims.get("is_anonymous", False) is not False
            ):
                raise unauthenticated()
            return UUID(claims["sub"])
        except PyJWTError, ValueError, TypeError, OSError:
            raise unauthenticated() from None


def resolve_principal(
    session: Session,
    authorization: list[str],
    verifier: SupabaseVerifier | None,
    *,
    allow_external_mcp: bool = False,
) -> Principal:
    if len(authorization) != 1:
        raise unauthenticated()
    scheme, _, token = authorization[0].partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 8192:
        raise unauthenticated()
    kind: Literal["eval", "human"]
    if token.startswith(("tg_eval_", "tg_mcp_")):
        if EVAL_BEARER.fullmatch(token):
            kind, purpose, scope = "eval", "eval", EVAL_SCOPE
        elif allow_external_mcp and MCP_BEARER.fullmatch(token):
            kind, purpose, scope = "human", "external_mcp", MCP_SCOPE
        else:
            raise unauthenticated()
        user_id = session.scalar(
            select(User.id)
            .join(AccessToken, AccessToken.user_id == User.id)
            .where(
                AccessToken.token_hash == token_hash(token),
                AccessToken.purpose == purpose,
                AccessToken.scope == scope,
                AccessToken.expires_at > datetime.now(UTC),
                AccessToken.revoked_at.is_(None),
                User.kind == kind,
                User.disabled_at.is_(None),
            )
        )
        if user_id is None:
            raise unauthenticated()
        return Principal(user_id, kind)
    if verifier is None:
        raise unauthenticated()
    subject = verifier.subject(token)
    user = session.scalar(select(User).where(User.auth_subject == subject))
    if user is None:
        session.execute(
            insert(User)
            .values(id=uuid4(), auth_subject=subject, kind="human")
            .on_conflict_do_nothing(index_elements=[User.auth_subject])
        )
        user = session.scalar(select(User).where(User.auth_subject == subject))
    if user is None or user.kind != "human" or user.disabled_at is not None:
        raise unauthenticated()
    return Principal(user.id, "human")


def demo_location(city: City) -> tuple[str, float, float]:
    latitude, longitude = CITY_CENTERS[city]
    return f"{city} city center (simulation)", latitude, longitude


def create_profile_and_cart(session: Session, profile: Profile) -> None:
    session.add(profile)
    session.flush()
    session.add(Cart(user_id=profile.user_id))
    session.flush()


def issue_eval_token(session: Session, profile: EvalInput, ttl: int) -> str:
    user = User(kind="eval")
    session.add(user)
    session.flush()
    address, lat, lng = demo_location(profile.city)
    create_profile_and_cart(
        session,
        Profile(
            user_id=user.id,
            city=profile.city,
            address_text=address,
            lat=lat,
            lng=lng,
            coordinate_source="demo_city_center",
            diet=profile.diet,
            allergens=profile.allergens,
            default_budget_paise=profile.budget * PAISE_PER_RUPEE,
        ),
    )
    token = "tg_eval_" + secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    session.add(
        AccessToken(
            user_id=user.id,
            token_hash=token_hash(token),
            scope=EVAL_SCOPE,
            purpose="eval",
            issued_at=now,
            expires_at=now + timedelta(seconds=ttl),
        )
    )
    return token


def issue_mcp_token(session: Session, principal: Principal) -> tuple[UUID, str, datetime]:
    require_human(principal)
    token = "tg_mcp_" + secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    record = AccessToken(
        user_id=principal.user_id,
        token_hash=token_hash(token),
        scope=MCP_SCOPE,
        purpose="external_mcp",
        issued_at=now,
        expires_at=now + MCP_ACCESS_TOKEN_TTL,
    )
    session.add(record)
    session.flush()
    return record.id, token, record.expires_at


def require_human(principal: Principal) -> None:
    if principal.kind != "human":
        raise DomainError(403, "FORBIDDEN", "Sign in to manage integration tokens.")


def revoke_access_token(
    session: Session, user_id: UUID, token_id: UUID, *, purpose: str | None = None
) -> bool:
    statement = update(AccessToken).where(
        AccessToken.user_id == user_id,
        AccessToken.id == token_id,
        AccessToken.revoked_at.is_(None),
    )
    if purpose is not None:
        statement = statement.where(AccessToken.purpose == purpose)
    revoked = session.scalar(
        statement.values(revoked_at=datetime.now(UTC)).returning(AccessToken.id)
    )
    return revoked is not None


class EvalRateLimit:
    """Bounded per-worker admission limit for the public evaluator endpoint."""

    def __init__(self, per_minute: int) -> None:
        self.per_minute = per_minute
        self.window = -1
        self.counters: dict[str, int] = {}
        self.lock = Lock()

    def admit(self, peer: str) -> None:
        with self.lock:
            window = int(monotonic()) // 60
            if window != self.window:
                self.counters.clear()
                self.window = window
            if (
                peer not in self.counters
                and len(self.counters) >= 4096
                or self.counters.get(peer, 0) >= self.per_minute
            ):
                raise DomainError(
                    429, "RATE_LIMITED", "Try obtaining an evaluator token again shortly."
                )
            self.counters[peer] = self.counters.get(peer, 0) + 1
