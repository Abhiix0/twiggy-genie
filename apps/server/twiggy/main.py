from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from twiggy.api import ErrorEnvelope, Health, error_response
from twiggy.api_routes import router
from twiggy.config import Settings
from twiggy.db import create_database_engine, database_is_ready
from twiggy.dev_mcp import make_dev_mcp_route
from twiggy.errors import DomainError
from twiggy.identity import EvalRateLimit, SupabaseVerifier
from twiggy.order_clock import Clock, database_now


def create_app(settings: Settings | None = None, *, order_clock: Clock = database_now) -> FastAPI:
    settings = settings if settings is not None else Settings()
    engine = create_database_engine(settings)
    dev_mcp = make_dev_mcp_route(settings) if settings.enable_dev_mcp else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            if engine is not None:
                stack.callback(engine.dispose)
            if dev_mcp is not None:
                await stack.enter_async_context(dev_mcp[0].session_manager.run())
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
    app.state.supabase_verifier = (
        SupabaseVerifier(settings.supabase_url, settings.supabase_audience)
        if settings.supabase_url
        else None
    )
    app.state.eval_token_ttl = settings.eval_token_ttl
    app.state.eval_rate_limit = EvalRateLimit(settings.eval_tokens_per_minute)
    app.state.checkout_confirmation_ttl = settings.checkout_confirmation_ttl_seconds
    app.state.sim_speed_factor = settings.sim_speed_factor
    app.state.order_clock = order_clock

    @app.exception_handler(DomainError)
    async def handle_domain_error(_: Request, error: DomainError) -> JSONResponse:
        headers = (
            {"WWW-Authenticate": "Bearer"}
            if error.status == 401
            else {"Retry-After": "60"}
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
    if dev_mcp is not None:
        app.router.routes.append(dev_mcp[1])
    return app
