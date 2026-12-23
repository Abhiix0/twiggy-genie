import asyncio
from secrets import compare_digest
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field, SecretStr
from starlette.datastructures import Headers
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from twiggy.api import error_response
from twiggy.config import Settings

MCP_PATH = "/mcp"


class HelloResult(BaseModel):
    greeting: str


class DevelopmentBearer:
    def __init__(self, app: ASGIApp, token: SecretStr) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        values = Headers(scope=scope).getlist("authorization")
        if len(values) == 1:
            scheme, _, token = values[0].partition(" ")
            if scheme.lower() == "bearer" and compare_digest(
                token.encode("latin-1"), self.token.get_secret_value().encode("ascii")
            ):
                await self.app(scope, receive, send)
                return
        response = error_response(
            401,
            "UNAUTHENTICATED",
            "A valid development bearer is required.",
            {"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
        )
        await response(scope, receive, send)


def make_dev_mcp_route(settings: Settings) -> tuple[MCPServer, Route]:
    if not settings.enable_dev_mcp or settings.dev_mcp_token is None:
        raise RuntimeError("Development MCP must be enabled with a token")
    mcp = MCPServer("Twiggy Genie P00")

    @mcp.tool()
    async def hello(
        name: Annotated[str, Field(min_length=1, max_length=48)],
        ctx: Context,
        delay_seconds: Annotated[int, Field(ge=0, le=10)] = 0,
    ) -> HelloResult:
        """Return a synthetic greeting and optionally space out streamed progress."""
        await ctx.report_progress(0, 1, "started")
        await asyncio.sleep(delay_seconds)
        return HelloResult(greeting=f"Hello, {name}!")

    sdk_app = mcp.streamable_http_app(
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        json_response=False,
        transport_security=TransportSecuritySettings(
            allowed_hosts=list(settings.dev_mcp_allowed_hosts),
            allowed_origins=list(settings.dev_mcp_allowed_origins),
        ),
    )
    return mcp, Route(MCP_PATH, DevelopmentBearer(sdk_app, settings.dev_mcp_token))
