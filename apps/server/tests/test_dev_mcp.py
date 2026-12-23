import asyncio
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
import uvicorn
from fastapi import FastAPI
from pydantic import SecretStr

from twiggy.config import Settings
from twiggy.main import create_app
from twiggy.mcp_smoke import smoke


@asynccontextmanager
async def live_server(app: FastAPI) -> AsyncIterator[str]:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on"))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Uvicorn exited before startup")
                    await asyncio.sleep(0.01)
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, 5)


def test_real_mcp_initialize_list_call_and_bearer() -> None:
    async def run() -> None:
        token = "p00-local-test-" + ("a" * 32)
        settings = Settings(
            app_env="test",
            database_url=None,
            enable_dev_mcp=True,
            dev_mcp_token=SecretStr(token),
            dev_mcp_allowed_origins=("http://127.0.0.1:3000",),
        )
        async with live_server(create_app(settings)) as origin:
            async with httpx2.AsyncClient(base_url=origin, trust_env=False) as http:
                for method in ("POST", "GET", "DELETE"):
                    for headers in ({}, {"Authorization": "Bearer invalid"}):
                        response = await http.request(method, "/mcp", headers=headers)
                        assert response.status_code == 401
                        assert response.headers["www-authenticate"] == "Bearer"
                for path in ("/mcp/", "/mcp/mcp"):
                    response = await http.post(path)
                    assert response.status_code == 404
                    assert "location" not in response.headers
                headers = {
                    "Authorization": f"Bearer {token}",
                    "Origin": "https://untrusted.example",
                    "Accept": "application/json, text/event-stream",
                }
                response = await http.post("/mcp", json={}, headers=headers)
                assert response.status_code == 403
                headers.pop("Origin")
                response = await http.post(
                    "/mcp", json={}, headers={**headers, "Host": "unknown.example"}
                )
                assert response.status_code == 421

            result = await smoke(f"{origin}/mcp", token, delay=1)
            assert result["protocol"] == "2025-11-25"
            assert result["result"] == {"greeting": "Hello, Abhi!"}
            assert result["sse"] is True
            progress = result["progress_seconds"]
            elapsed = result["elapsed_seconds"]
            assert isinstance(progress, list) and isinstance(elapsed, float)
            assert progress and progress[0] < elapsed - 0.5

    asyncio.run(run())
