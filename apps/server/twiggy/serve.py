"""Run the persistent API and MCP on the host-provided port."""

import uvicorn

from twiggy.config import Settings
from twiggy.main import create_app


def main() -> None:
    settings = Settings()
    if settings.app_env == "test":
        raise SystemExit("Use the local test entry points for fixtures.")
    if settings.app_env == "production" and settings.database_url is None:
        raise SystemExit("Set DATABASE_URL before starting production.")
    uvicorn.run(
        create_app(settings),
        host="0.0.0.0" if settings.app_env == "production" else "127.0.0.1",
        port=settings.port,
        proxy_headers=bool(settings.trusted_proxy_ips),
        forwarded_allow_ips=list(settings.trusted_proxy_ips),
        timeout_graceful_shutdown=settings.genie_turn_seconds + 5,
        access_log=False,
    )


if __name__ == "__main__":
    main()
