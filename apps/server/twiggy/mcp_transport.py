from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecurityMiddleware, TransportSecuritySettings
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from twiggy.api import error_response
from twiggy.commerce_mcp import make_commerce_server, request_principal
from twiggy.config import Settings
from twiggy.errors import DomainError
from twiggy.identity import Principal, SupabaseVerifier, resolve_principal, unauthenticated
from twiggy.order_clock import Clock

MCP_PATH = "/mcp"


class BearerTransport:
    def __init__(
        self,
        app: ASGIApp,
        engine: Engine | None,
        verifier: SupabaseVerifier | None,
        security: TransportSecuritySettings,
    ) -> None:
        self.app = app
        self.engine = engine
        self.verifier = verifier
        self.security = TransportSecurityMiddleware(security)

    def authenticate(self, authorization: list[str]) -> Principal:
        if len(authorization) != 1 or not authorization[0].lower().startswith("bearer "):
            raise unauthenticated()
        if self.engine is None:
            raise DomainError(503, "SERVICE_UNAVAILABLE", "Database unavailable.")
        with Session(self.engine) as session, session.begin():
            return resolve_principal(session, authorization, self.verifier, allow_external_mcp=True)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_private(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                if headers.get("content-type", "").startswith("text/event-stream"):
                    headers["X-Accel-Buffering"] = "no"
            await send(message)

        rejection = await self.security.validate_request(Request(scope, receive))
        if rejection is not None:
            await rejection(scope, receive, send_private)
            return

        headers = Headers(scope=scope)
        try:
            principal = await run_in_threadpool(self.authenticate, headers.getlist("authorization"))
        except DomainError as error:
            challenge = {"WWW-Authenticate": "Bearer"} if error.status == 401 else None
            response = error_response(error.status, error.code, error.message, challenge)
        except OperationalError:
            response = error_response(503, "SERVICE_UNAVAILABLE", "Database unavailable.")
        except SQLAlchemyError:
            response = error_response(500, "INTERNAL_ERROR", "Authentication could not finish.")
        else:
            if "mcp-session-id" in headers:
                response = error_response(
                    400, "SESSION_UNSUPPORTED", "Connect without a session ID."
                )
            else:
                context = request_principal.set(principal)
                try:
                    await self.app(scope, receive, send_private)
                finally:
                    request_principal.reset(context)
                return
        await response(scope, receive, send_private)


def make_mcp_route(
    settings: Settings, engine: Engine | None, verifier: SupabaseVerifier | None, clock: Clock
) -> tuple[Server[None], Route]:
    server = make_commerce_server(settings, engine, clock)
    security = TransportSecuritySettings(
        allowed_hosts=list(settings.mcp_allowed_hosts),
        allowed_origins=list(settings.mcp_allowed_origins),
    )
    sdk_app = server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        json_response=False,
        transport_security=security,
        max_request_body_size=64 * 1024,
    )
    return server, Route(MCP_PATH, BearerTransport(sdk_app, engine, verifier, security))
