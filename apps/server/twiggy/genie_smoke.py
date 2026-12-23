import argparse
import asyncio
import json
from getpass import getpass
from urllib.parse import urlsplit
from uuid import uuid4

from httpx2 import AsyncClient

from twiggy.mcp_smoke import mint

ACTIONS = {
    "/approve": "approve",
    "/approve-budget": "approve_budget",
    "/approve-high-value": "approve_high_value",
    "/reject": "reject",
}
PATH = "/api/genie/conversations"


async def run(origin: str, bearer: str | None, messages: list[str], budget: int) -> None:
    parts = urlsplit(origin)
    if (
        not parts.hostname
        or parts.username is not None
        or parts.path
        or parts.query
        or parts.fragment
        or (
            parts.scheme != "https"
            and not (parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1"})
        )
    ):
        raise ValueError("Use a bare loopback HTTP or HTTPS backend origin.")
    async with AsyncClient(base_url=origin, timeout=90, trust_env=False) as http:
        token = bearer if bearer else await mint(http, budget=budget)
        headers = {"Authorization": f"Bearer {token}"}
        response = await http.post(PATH, headers=headers, json={"title": "Genie smoke"})
        response.raise_for_status()
        identity = response.json()["id"]
        path = f"{PATH}/{identity}"
        print(json.dumps({"conversation_id": identity}))
        preview_id: str | None = None
        scripted = iter(messages)
        while True:
            if messages:
                request = next(scripted, "")
            else:
                request = input("Genie > ").strip()
            if request in {"", "/exit"}:
                break
            body = {"request_id": str(uuid4()), "text": request}
            endpoint = f"{path}/messages"
            if request in ACTIONS:
                if preview_id is None:
                    print("No displayed preview.")
                    continue
                body = {
                    "request_id": str(uuid4()),
                    "preview_id": preview_id,
                    "action": ACTIONS[request],
                }
                endpoint = f"{path}/approve"
            async with http.stream("POST", endpoint, headers=headers, json=body) as stream:
                stream.raise_for_status()
                async for line in stream.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[6:])
                    if event["type"] == "confirmation_required":
                        preview_id = event["payload"]["preview_id"]
                    elif event["type"] == "order_placed":
                        preview_id = None
                    print(json.dumps(event, ensure_ascii=False), flush=True)
        history = await http.get(path, headers=headers)
        history.raise_for_status()
        print(json.dumps({"turn_metrics": [t["metrics"] for t in history.json()["turns"]]}))


def main() -> None:
    parser = argparse.ArgumentParser(description="Exercise the real Genie HTTP and SSE interface.")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--existing-token", action="store_true")
    parser.add_argument("--allow-provider-use", action="store_true")
    parser.add_argument("--budget", type=int, default=500)
    parser.add_argument("--message", action="append", default=[])
    args = parser.parse_args()
    if not args.allow_provider_use:
        parser.error("Confirm that your configured model may process and bill for the test turns.")
    if any(item in ACTIONS for item in args.message):
        parser.error("Use the interactive session for explicit approval actions.")
    token = getpass("Bearer: ") if args.existing_token else None
    try:
        asyncio.run(run(args.url, token, args.message, args.budget))
    except (Exception, KeyboardInterrupt) as error:
        parser.exit(
            1, f"Genie smoke stopped ({type(error).__name__}). Check history before retrying.\n"
        )


if __name__ == "__main__":
    main()
