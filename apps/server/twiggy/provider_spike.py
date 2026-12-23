import argparse
import asyncio
import json
from time import monotonic
from typing import Literal

from httpx2 import AsyncClient, HTTPError
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from twiggy.config import Settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
TOOL_NAME = "record_sample"


class Sample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    label: Literal["sample"]
    count: Literal[2]


class Usage(BaseModel):
    model_config = ConfigDict(strict=True)
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class Function(BaseModel):
    name: Literal["record_sample"]
    arguments: str


class ToolCall(BaseModel):
    type: Literal["function"]
    function: Function


class Message(BaseModel):
    tool_calls: list[ToolCall] = Field(min_length=1, max_length=1)


class Choice(BaseModel):
    message: Message


class Completion(BaseModel):
    choices: list[Choice] = Field(min_length=1, max_length=1)
    usage: Usage


class SpikeError(RuntimeError):
    pass


async def probe(
    http: AsyncClient, key: SecretStr, model: str, *, timeout: float = 15
) -> dict[str, object]:
    body = {
        "model": model,
        "messages": [
            {"role": "user", "content": "Call record_sample with label sample and count 2."}
        ],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": TOOL_NAME,
                    "description": "Record a synthetic P00 transport sample.",
                    "parameters": Sample.model_json_schema(),
                },
            }
        ],
        "tool_choice": {"type": "function", "function": {"name": TOOL_NAME}},
        "max_completion_tokens": 256,
    }
    start = monotonic()
    try:
        async with asyncio.timeout(timeout):
            response = await http.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {key.get_secret_value()}"},
                json=body,
                follow_redirects=False,
                timeout=timeout,
            )
    except (HTTPError, TimeoutError) as error:
        raise SpikeError(f"Provider request failed ({type(error).__name__}).") from None
    if response.status_code != 200:
        raise SpikeError(f"Provider returned HTTP {response.status_code}.")
    try:
        completion = Completion.model_validate_json(response.content)
        call = completion.choices[0].message.tool_calls[0]
        sample = Sample.model_validate_json(call.function.arguments)
    except ValidationError:
        raise SpikeError(
            "Provider response did not contain the expected typed tool call and usage."
        ) from None
    return {
        "model": model,
        "tool": call.function.name,
        "arguments": sample.model_dump(),
        "usage": completion.usage.model_dump(),
        "elapsed_ms": round((monotonic() - start) * 1000),
    }


async def run_live(key: SecretStr, model: str) -> dict[str, object]:
    async with AsyncClient(trust_env=False) as http:
        return await probe(http, key, model)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one synthetic Groq tool-call probe.")
    parser.add_argument(
        "--confirmed-free", action="store_true", help="Confirm the account has billing disabled"
    )
    args = parser.parse_args()
    settings = Settings()
    if settings.groq_api_key is None:
        parser.exit(2, "Groq live probe skipped: GROQ_API_KEY is missing.\n")
    if not args.confirmed_free:
        parser.error("Verify billing is disabled before using --confirmed-free")
    try:
        result = asyncio.run(run_live(settings.groq_api_key, settings.groq_model))
    except SpikeError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
