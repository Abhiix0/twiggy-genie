import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from httpx2 import AsyncClient
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from twiggy.api import ErrorEnvelope, Health, error_response
from twiggy.api_routes import router
from twiggy.config import Settings
from twiggy.db import create_database_engine, database_is_ready
from twiggy.errors import DomainError
from twiggy.genie_api import Runtime
from twiggy.genie_api import router as genie_router
from twiggy.genie_provider import GroqProvider, Provider
from twiggy.identity import SupabaseVerifier
from twiggy.mcp_smoke import validate_endpoint
from twiggy.mcp_transport import make_mcp_route
from twiggy.order_clock import Clock, database_now
from twiggy.quotas import LimitedProvider, ProviderQuota


def create_app(
    settings: Settings | None = None,
    *,
    order_clock: Clock = database_now,
    genie_provider: Provider | None = None,
) -> FastAPI:
    settings = settings if settings is not None else Settings()
    if settings.app_env == "production" and genie_provider is not None:
        raise ValueError("An injected provider requires a development or test application")
    validate_endpoint(settings.genie_mcp_url)
    engine = create_database_engine(settings)
    verifier = (
        SupabaseVerifier(settings.supabase_url, settings.supabase_audience)
        if settings.supabase_url
        else None
    )
    mcp, mcp_route = make_mcp_route(settings, engine, verifier, order_clock)

    @asynccontextmanager
    async def lifespan(running_app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            if engine is not None:
                stack.callback(engine.dispose)
            await stack.enter_async_context(mcp.session_manager.run())
            provider = genie_provider
            live = provider is None and settings.live_provider_enabled
            if live and settings.groq_api_key is not None:
                http = await stack.enter_async_context(AsyncClient(trust_env=False))
                provider = GroqProvider(http, settings.groq_api_key, settings)
            if live and provider is not None and engine is not None:
                provider = LimitedProvider(provider, ProviderQuota(engine, settings))
            running_app.state.genie = Runtime(
                settings,
                provider,
                asyncio.Semaphore(settings.genie_concurrency),
                live,
            )
            yield

    app = FastAPI(
        title="Twiggy Genie",
        version="0.0.1",
        lifespan=lifespan,
        redirect_slashes=False,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.engine = engine
    app.state.supabase_verifier = verifier
    app.state.settings = settings
    app.state.checkout_confirmation_ttl = settings.checkout_confirmation_ttl_seconds
    app.state.sim_speed_factor = settings.sim_speed_factor
    app.state.order_clock = order_clock

    @app.exception_handler(DomainError)
    async def handle_domain_error(_: Request, error: DomainError) -> JSONResponse:
        headers = (
            {"WWW-Authenticate": "Bearer"}
            if error.status == 401
            else {"Retry-After": str(error.retry_after or 1)}
            if error.status == 429
            else None
        )
        return error_response(
            error.status, error.code, error.message, headers, details=error.details
        )

    @app.exception_handler(SQLAlchemyError)
    async def handle_storage_error(_: Request, error: SQLAlchemyError) -> JSONResponse:
        if isinstance(error, OperationalError):
            return error_response(
                503, "SERVICE_UNAVAILABLE", "Database is temporarily unavailable."
            )
        return error_response(500, "INTERNAL_ERROR", "The request could not be completed.")

    @app.exception_handler(HTTPException)
    async def handle_http_error(_: Request, error: HTTPException) -> JSONResponse:
        code, message = {
            404: ("NOT_FOUND", "Route not found."),
            405: ("METHOD_NOT_ALLOWED", "Method not allowed."),
        }.get(error.status_code, ("HTTP_ERROR", "Request failed."))
        return error_response(error.status_code, code, message, error.headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
        return error_response(422, "VALIDATION_ERROR", "Request validation failed.")

    @app.get("/healthz")
    async def health() -> Health:
        return Health(status="ok")

    @app.get("/api/ready", response_model=Health, responses={503: {"model": ErrorEnvelope}})
    def ready() -> Health | JSONResponse:
        if not database_is_ready(engine):
            return error_response(503, "SERVICE_UNAVAILABLE", "Database is not ready.")
        return Health(status="ready")

    app.include_router(router)
    app.include_router(genie_router)
    app.router.routes.append(mcp_route)
    return app
