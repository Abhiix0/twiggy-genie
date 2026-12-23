"""Loopback-only browser fixture. Application routes still verify signed access tokens."""

import asyncio
import hashlib
import json
import os
import secrets
from datetime import UTC, datetime
from hmac import compare_digest
from typing import Annotated
from uuid import UUID, uuid4

import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Body, Request
from fastapi.responses import JSONResponse

from twiggy.config import Settings
from twiggy.genie_provider import Payload, ProviderReply
from twiggy.main import create_app

PROJECT = "https://p05-fixture.invalid"


class BrowserProvider:
    model = "browser-fixture"

    async def complete(self, messages: list[Payload], tools: list[Payload]) -> ProviderReply:
        names = {item["function"]["name"] for item in tools}
        recent = messages[-1]
        name = ""
        args: Payload = {}
        if recent["role"] == "user":
            raw, _, text = recent["content"].partition("\nRequest: ")
            context = json.loads(raw.removeprefix("Current application data: "))
            if "stop this discovery" in text.casefold():
                await asyncio.sleep(3)
            if "update_cart_item" in names and "two" in text.casefold() and context["cart"]:
                name = "update_cart_item"
                args = {"dish_id": context["cart"][0]["dish_id"], "quantity": 2}
            elif "search_restaurants" in names:
                name = "search_restaurants"
                args = {"limit": 2, "max_price": 350}
        elif "add_to_cart" in names:
            candidates = json.loads(recent["content"]).get("items", [])
            if candidates:
                name = "add_to_cart"
                args = {"dish_id": candidates[0]["dish_id"]}
        choice: Payload = {"content": "Finished."}
        if name:
            choice = {
                "tool_calls": [
                    {
                        "id": uuid4().hex,
                        "function": {
                            "name": name,
                            "arguments": json.dumps(args),
                        },
                    }
                ]
            }
        return ProviderReply.model_validate({"choices": [{"message": choice}]})


def main() -> None:
    if os.environ.get("P05_BROWSER_FIXTURE") != "1":
        raise RuntimeError("Explicit browser fixture configuration is required.")
    port = int(os.environ.get("P05_BACKEND_PORT", "18220"))
    live = os.environ.get("P05_LIVE_PROVIDER") == "1"
    settings = Settings(
        app_env="test",
        supabase_url=PROJECT,
        genie_mcp_url=f"http://127.0.0.1:{port}/mcp",
        genie_provider_requests=3 if live else 5,
        sim_speed_factor=1,
    )
    if live and settings.groq_api_key is None:
        raise RuntimeError("The authorized live smoke requires GROQ_API_KEY.")
    app = create_app(settings, genie_provider=None if live else BrowserProvider())
    key = ec.generate_private_key(ec.SECP256R1())
    public = jwt.algorithms.ECAlgorithm.to_jwk(key.public_key(), as_dict=True)
    app.state.supabase_verifier.jwks.fetch_data = lambda: {
        "keys": [{**public, "kid": "browser-fixture", "use": "sig", "alg": "ES256"}],
    }
    accounts: dict[str, tuple[UUID, bytes, bytes]] = {}
    refresh: dict[str, str] = {}

    def public_user(email: str, identity: UUID) -> Payload:
        return {
            "id": str(identity),
            "email": email,
            "aud": "authenticated",
            "role": "authenticated",
            "app_metadata": {},
            "user_metadata": {},
            "created_at": datetime.now(UTC).isoformat(),
        }

    def session(email: str) -> Payload:
        identity = accounts[email][0]
        now = int(datetime.now(UTC).timestamp())
        user = public_user(email, identity)
        token = jwt.encode(
            {
                **user,
                "sub": str(identity),
                "iss": PROJECT + "/auth/v1",
                "iat": now,
                "exp": now + 3600,
            },
            key,
            algorithm="ES256",
            headers={"kid": "browser-fixture"},
        )
        renewal = secrets.token_urlsafe(32)
        refresh[renewal] = email
        return {
            "access_token": token,
            "refresh_token": renewal,
            "token_type": "bearer",
            "expires_in": 3600,
            "expires_at": now + 3600,
            "user": user,
        }

    def digest(password: str, salt: bytes) -> bytes:
        return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)

    @app.post("/auth/v1/signup", response_model=None)
    async def signup(data: Annotated[Payload, Body()]) -> Payload | JSONResponse:
        email = data["email"]
        if email in accounts:
            return JSONResponse({"msg": "Fixture account exists"}, status_code=400)
        salt = secrets.token_bytes(16)
        accounts[email] = (uuid4(), salt, digest(data["password"], salt))
        return session(email)

    @app.post("/auth/v1/token", response_model=None)
    async def token(request: Request, data: Annotated[Payload, Body()]) -> Payload | JSONResponse:
        if request.query_params.get("grant_type") == "refresh_token":
            email = refresh.pop(data.get("refresh_token", ""), None)
            if email:
                return session(email)
        else:
            email = data.get("email", "")
            account = accounts.get(email)
            if account and compare_digest(account[2], digest(data.get("password", ""), account[1])):
                return session(email)
        return JSONResponse({"msg": "Invalid fixture credentials"}, status_code=400)

    @app.post("/auth/v1/logout", status_code=204)
    async def logout() -> None:
        return None

    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)


if __name__ == "__main__":
    main()
