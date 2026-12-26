import argparse
import asyncio
import json
import logging
from time import monotonic
from typing import Any, Literal, Protocol

from httpx2 import AsyncClient, HTTPError
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from twiggy.config import Settings
from twiggy.errors import DomainError
from twiggy.provider_spike import GROQ_URL, Sample, Usage

type Payload = dict[str, Any]
logger = logging.getLogger(__name__)
REJECTION_CODES = {"tool_use_failed", "invalid_request_error", "context_length_exceeded"}


def rejection_category(body: bytes) -> str:
    if len(body) > 32_768:
        return "unclassified"
    try:
        data = json.loads(body)
    except ValueError, RecursionError:
        return "unclassified"
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict):
        for field in ("code", "type"):
            value = error.get(field)
            if isinstance(value, str) and value in REJECTION_CODES:
                return value
    return "unclassified"


class FunctionCall(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    name: str = Field(min_length=1, max_length=64)
    arguments: str = Field(max_length=8000)


class ProviderCall(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    type: Literal["function"] = "function"
    function: FunctionCall


class ProviderMessage(BaseModel):
    content: str | None = Field(None, max_length=16000)
    tool_calls: list[ProviderCall] | None = Field(None, max_length=20)


class Choice(BaseModel):
    message: ProviderMessage


class ProviderReply(BaseModel):
    choices: list[Choice] = Field(min_length=1, max_length=1)
    usage: Usage | None = None

    @property
    def message(self) -> ProviderMessage:
        return self.choices[0].message


class Provider(Protocol):
    @property
    def model(self) -> str: ...

    async def complete(self, messages: list[Payload], tools: list[Payload]) -> ProviderReply: ...


class DefinitiveProviderError(DomainError):
    """The provider returned a terminal response without usable completion usage."""


class GroqProvider:
    def __init__(self, http: AsyncClient, key: SecretStr, settings: Settings) -> None:
        self.http = http
        self.key = key
        self.model = settings.groq_model
        self.timeout = settings.genie_provider_seconds
        self.output_tokens = settings.genie_output_tokens

    async def complete(self, messages: list[Payload], tools: list[Payload]) -> ProviderReply:
        body: Payload = {
            "model": self.model,
            "messages": messages,
            "max_completion_tokens": self.output_tokens,
            "reasoning_format": "hidden",
            "reasoning_effort": "low",
            "temperature": 0,
        }
        if tools:
            body.update(tools=tools, tool_choice="auto", parallel_tool_calls=False)
        try:
            async with asyncio.timeout(self.timeout):
                response = await self.http.post(
                    GROQ_URL,
                    json=body,
                    headers={"Authorization": f"Bearer {self.key.get_secret_value()}"},
                    follow_redirects=False,
                    timeout=self.timeout,
                )
        except TimeoutError:
            raise DomainError(504, "PROVIDER_TIMEOUT", "The model timed out. Try again.") from None
        except HTTPError:
            raise DomainError(503, "PROVIDER_UNAVAILABLE", "The model connection failed.") from None
        if response.status_code != 200:
            if response.status_code in {401, 403}:
                logger.warning("Groq authentication rejected status=%s", response.status_code)
                raise DefinitiveProviderError(
                    503, "PROVIDER_AUTH_FAILED", "Genie's model authentication is unavailable."
                )
            if response.status_code == 429:
                retry = response.headers.get("retry-after", "")
                seconds = (
                    min(86_400, max(1, int(retry)))
                    if retry.isascii() and retry.isdigit() and len(retry) < 7
                    else 60
                )
                raise DefinitiveProviderError(
                    429,
                    "PROVIDER_UPSTREAM_RATE_LIMITED",
                    "The model provider is at its limit. Try a specific cuisine or your cart.",
                    retry_after=seconds,
                )
            if response.status_code == 400:
                logger.warning(
                    "Groq request rejected status=%s category=%s messages=%s tools=%s",
                    response.status_code,
                    rejection_category(response.content),
                    len(messages),
                    len(tools),
                )
            error = DefinitiveProviderError if 400 <= response.status_code < 500 else DomainError
            raise error(
                503, "PROVIDER_UNAVAILABLE", f"The model returned HTTP {response.status_code}."
            )
        try:
            return ProviderReply.model_validate_json(response.content)
        except ValidationError:
            raise DefinitiveProviderError(
                502, "PROVIDER_RESPONSE_INVALID", "The model response was invalid."
            ) from None


def tool_definition(name: str, description: str, parameters: Payload) -> Payload:
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": parameters},
    }


async def synthetic_probe(provider: Provider) -> Payload:
    start = monotonic()
    tools = [
        tool_definition("record_sample", "Record a synthetic sample.", Sample.model_json_schema())
    ]
    messages: list[Payload] = [
        {
            "role": "user",
            "content": "Call record_sample with label sample and count 2. "
            "After the tool responds, give the exact receipt string from the tool.",
        }
    ]
    first = await provider.complete(messages, tools)
    try:
        calls = first.message.tool_calls or []
        if len(calls) != 1 or calls[0].function.name != "record_sample":
            raise ValueError
        call = calls[0]
        Sample.model_validate_json(call.function.arguments)
    except ValueError:
        raise DomainError(
            502, "PROBE_TOOL_INVALID", "The model did not select the expected typed tool."
        ) from None
    messages.extend(
        [
            {"role": "assistant", "content": None, "tool_calls": [call.model_dump()]},
            {
                "role": "tool",
                "tool_call_id": call.id,
                "content": '{"receipt":"sample-completed-42"}',
            },
        ]
    )
    final = await provider.complete(messages, [])
    if final.message.tool_calls or "sample-completed-42" not in (final.message.content or ""):
        raise DomainError(
            502, "PROBE_CONTINUATION_INVALID", "The model did not use the tool receipt."
        )
    return {
        "model": provider.model,
        "requests": 2,
        "tool": "record_sample",
        "usage": [r.usage.model_dump() if r.usage else None for r in (first, final)],
        "elapsed_ms": round((monotonic() - start) * 1000),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the synthetic two-request Groq probe.")
    authorization = parser.add_mutually_exclusive_group()
    authorization.add_argument("--confirmed-free", action="store_true")
    authorization.add_argument("--authorize-request-charge", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    key = settings.groq_api_key
    if key is None:
        parser.exit(2, "Groq continuation probe skipped: GROQ_API_KEY is missing.\n")
    if not (args.confirmed_free or args.authorize_request_charge):
        parser.error("Confirm free billing or authorize the two synthetic requests.")

    async def run() -> Payload:
        async with AsyncClient(trust_env=False) as http:
            return await synthetic_probe(GroqProvider(http, key, settings))

    try:
        print(json.dumps(asyncio.run(run())))
    except DomainError as error:
        parser.exit(1, f"{error.code}: {error.message}\n")


if __name__ == "__main__":
    main()
