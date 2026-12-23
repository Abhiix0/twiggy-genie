import argparse
import asyncio
import json
from time import monotonic
from urllib.parse import urlsplit

from httpx2 import AsyncClient, Response
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from twiggy.config import Settings


async def smoke(url: str, token: str, delay: int = 0) -> dict[str, object]:
    parsed = urlsplit(url)
    if (
        parsed.path != "/mcp"
        or parsed.query
        or parsed.fragment
        or not parsed.hostname
        or parsed.username is not None
        or (
            parsed.scheme != "https"
            and not (parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"})
        )
    ):
        raise ValueError("Use exact /mcp on a loopback HTTP or HTTPS origin")

    wire: list[tuple[int, str]] = []
    methods: list[str] = []
    start = monotonic()
    progress_seconds: list[float] = []

    async def record_response(response: Response) -> None:
        if response.is_redirect or response.request.url.path != "/mcp":
            raise RuntimeError("Unexpected redirect or path in MCP transport")
        if response.headers.get("mcp-session-id"):
            raise RuntimeError("The server advertised state for the stateless spike")
        if response.request.method == "POST":
            message = json.loads(response.request.content)
            methods.append(message["method"])
        wire.append((response.status_code, response.headers.get("content-type", "")))

    async def record_progress(progress: float, total: float | None, message: str | None) -> None:
        progress_seconds.append(round(monotonic() - start, 3))

    async with AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        event_hooks={"response": [record_response]},
        timeout=90,
        trust_env=False,
    ) as http:
        transport = streamable_http_client(url, http_client=http)
        async with Client(transport, mode="legacy") as client:
            initialized = client.protocol_version
            tools = await client.list_tools()
            if [tool.name for tool in tools.tools] != ["hello"] or tools.next_cursor is not None:
                raise RuntimeError("Unexpected P00 MCP tool list")
            start = monotonic()
            result = await client.call_tool(
                "hello", {"name": "Abhi", "delay_seconds": delay}, progress_callback=record_progress
            )
    if result.is_error or result.structured_content != {"greeting": "Hello, Abhi!"}:
        raise RuntimeError("Unexpected P00 hello result")
    expected = {"initialize", "tools/list", "tools/call"}
    if not expected.issubset(methods):
        raise RuntimeError("The expected MCP methods were not sent")
    if not any(status == 200 and mime.startswith("text/event-stream") for status, mime in wire):
        raise RuntimeError("No SSE response was received")
    elapsed = round(monotonic() - start, 3)
    if delay and (not progress_seconds or progress_seconds[0] >= elapsed - delay / 2):
        raise RuntimeError("No early progress was received before the delayed tool result")
    return {
        "protocol": initialized,
        "methods": [method for method in methods if method in expected],
        "tools": ["hello"],
        "result": result.structured_content,
        "sse": True,
        "progress_seconds": progress_seconds,
        "elapsed_seconds": elapsed,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the official SDK against P00 /mcp.")
    parser.add_argument("--url", default="http://127.0.0.1:8000/mcp")
    parser.add_argument("--delay", type=int, choices=range(11), default=0)
    args = parser.parse_args()
    token = Settings().dev_mcp_token
    if token is None:
        parser.error("Set DEV_MCP_TOKEN before running this smoke check")
    try:
        result = asyncio.run(smoke(args.url, token.get_secret_value(), args.delay))
    except (Exception, KeyboardInterrupt) as error:
        parser.exit(
            1,
            f"MCP smoke failed ({type(error).__name__}). Check endpoint, token and server logs.\n",
        )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
