import asyncio
import json

import httpx2
import pytest
from pydantic import SecretStr

from twiggy.provider_spike import SpikeError, probe

KEY = SecretStr("test-only-placeholder")
MODEL = "openai/gpt-oss-20b"


def completion(count: object) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "type": "function",
                                "function": {
                                    "name": "record_sample",
                                    "arguments": json.dumps({"label": "sample", "count": count}),
                                },
                            }
                        ]
                    }
                }
            ],
            "usage": {"prompt_tokens": 30, "completion_tokens": 11, "total_tokens": 41},
        },
    )


def test_mock_provider_typed_call_and_usage_capture() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == "api.groq.com"
        body = json.loads(request.content)
        assert body["tools"][0]["function"]["parameters"]["type"] == "object"
        assert body["tool_choice"]["function"]["name"] == "record_sample"
        return completion(2)

    async def run() -> None:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            result = await probe(http, KEY, MODEL)
        assert result["usage"] == {"prompt_tokens": 30, "completion_tokens": 11, "total_tokens": 41}
        assert result["arguments"] == {"label": "sample", "count": 2}

    asyncio.run(run())


def test_mock_provider_rejects_mistyped_arguments() -> None:
    async def run() -> None:
        async with httpx2.AsyncClient(
            transport=httpx2.MockTransport(lambda _: completion("2"))
        ) as http:
            with pytest.raises(SpikeError, match="expected typed tool call"):
                await probe(http, KEY, MODEL)

    asyncio.run(run())


def test_mock_provider_timeout_is_bounded() -> None:
    async def stalled(_: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(30)
        return completion(2)

    async def run() -> None:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(stalled)) as http:
            with pytest.raises(SpikeError, match="TimeoutError"):
                await probe(http, KEY, MODEL, timeout=0.01)

    asyncio.run(run())
