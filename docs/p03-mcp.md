# Run and verify commerce MCP

The server uses the same PostgreSQL commerce engine as REST. Connect an official MCP client to exact `/mcp` with `Authorization: Bearer <token>`. See the [tool and error contract](mcp-contract.md).

## Abhi’s local acceptance

1. Follow the database setup in the [P02 walkthrough](p02-api.md#abhis-walkthrough) with a disposable database. Set `SIM_SPEED_FACTOR=1` before starting Uvicorn if you want two wall-clock minutes before preparation. Migrate to head, seed the catalogue, and start on `127.0.0.1:8000` as shown there.
2. From `apps/server` run these commands in a second terminal. The smoke script mints a fresh evaluator through REST and keeps the bearer in memory. It then discovers tools, searches, and reads a menu over MCP.

```powershell
uv run --locked python -m twiggy.mcp_smoke
uv run --locked python -m twiggy.mcp_smoke --mode modern
curl.exe -i -X POST http://127.0.0.1:8000/mcp
```

The first line should print protocol `2025-11-25`, 12 tool names, original restaurant and dish IDs, and `"sse": true`. The second uses `2026-07-28` and short replies are JSON. The curl request should receive HTTP 401. Requests to `/mcp/` return 404 without a redirect.

3. Use the same client script to run an interactive simulated order with a third fresh evaluator.

```powershell
uv run --locked python -m twiggy.mcp_smoke --order
```

Review the exact quote and type `PLACE` only if you want to place it. Supply any separate budget or high-value prompts shown. The script prints the order ID and events and offers `CANCEL` while eligible. To use a bearer you already minted, add `--existing-token` and enter it at the hidden prompt. Avoid using an account with items you want to keep when running the interactive workflow.

4. For reproducible two-user, high-value, policy, revocation, and concurrent placement checks, set `P01_TEST_DATABASE_URL` to the disposable database and run the suite below.

```powershell
uv run --locked pytest -q tests/test_mcp.py
```

The tests start independent loopback Uvicorn apps on ephemeral ports. They use the official SDK over HTTP and inspect PostgreSQL after rejections and successful writes. Stop the server and follow the P02 disposable-database cleanup.

## Client configuration

This example is for VS Code's `mcp.json` editor configuration with a password input. Use a local URL until public deployment is approved. Clients that only support OAuth discovery cannot use the bearer-only integration. This example follows documented configuration syntax. VS Code and MCP Inspector are separate interoperability checks. [VS Code MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "twiggy-bearer",
      "description": "Twiggy Genie evaluator or integration bearer",
      "password": true
    }
  ],
  "servers": {
    "twiggy-genie": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer ${input:twiggy-bearer}" }
    }
  }
}
```

## Public verification after approval

- Candidate topology is Render for FastAPI and Supabase for PostgreSQL/Auth. Use a persistent ASGI process with the platform's `PORT`, readiness on `/api/ready`, and the exact public domain in `MCP_ALLOWED_HOSTS`. Add an explicit browser Origin only if needed. Run migrations and readiness against a TLS-secured managed database with the seed present. Check connection limits and use a session pooler endpoint if the host cannot reach the direct DB address.
- Keep `/mcp` at the backend origin. Pass through `Authorization`, `Accept`, and MCP protocol headers. Preserve the Host value. Disable proxy buffering, transformation, and caching of SSE. Keep bearer headers, request bodies, and query strings out of logs. The app sends `Cache-Control: no-store` and adds `X-Accel-Buffering: no` on SSE. Verify behavior through the actual proxy.
- The database uses a three-second connect timeout and a two-second statement timeout with short-lived SQLAlchemy sessions. A client timeout or disconnect can occur after a write commits. Resolve uncertain placement by checking owned order history and treating `CONFIRMATION_USED` as a consumed quote. Stateless transport can admit fresh requests after restart, with commerce state held in PostgreSQL. The existing evaluator mint limit is per worker and peer. Set and validate proxy connection and request limits for the actual deployment before exposing it.
- Render documents idle sleep after 15 minutes, about a minute to wake, 750 monthly shared free instance-hours, and a 100-minute web response limit. Its free PostgreSQL expires after 30 days. Supabase Free can pause after one inactive week. These limits can affect availability through January 31. Check the actual account, cold start against the evaluator timeout, database continuity, and budget before relying on the free plans. [Render Free](https://render.com/docs/free) · [Render web response limit](https://render.com/docs/render-vs-vercel-comparison) · [Supabase pricing](https://supabase.com/pricing) · [AccioJob availability rule](https://acciojob.com/aiopen/rules)

Keep the service build context at repository root so the seed command can find the canonical catalogue. Confirm redistribution terms before including that data in a hosted build. From the repository root, use `uv sync --project apps/server --locked --no-dev` in the build. Once hosting is authorized and the database is prepared, use this start command.

```bash
uv run --project apps/server --locked --no-dev python -m uvicorn twiggy.main:create_app --factory \
  --host 0.0.0.0 --port "$PORT" --timeout-graceful-shutdown 15 --no-access-log
```

Run these checks from a separate network inside the locked client's `apps/server` directory. Set the actual HTTPS origin first.

```powershell
$publicOrigin = 'https://YOUR-BACKEND-HOST'
curl.exe --fail "$publicOrigin/healthz"
curl.exe --fail "$publicOrigin/api/ready"
Measure-Command { uv run --locked python -m twiggy.mcp_smoke --url "$publicOrigin/mcp" | Out-Host }
uv run --locked python -m twiggy.mcp_smoke --url "$publicOrigin/mcp" --mode modern
uv run --locked python -m twiggy.mcp_smoke --url "$publicOrigin/mcp" --order
curl.exe -i -X POST "$publicOrigin/mcp"
```

Repeat the read-only run after at least 16 idle minutes, and again warm. Compare elapsed time, protocol and content type. Then restart the app and check that fresh authenticated connections work and a previously stored order remains visible to its owner. Only run the order variant on an authorized evaluator deployment and keep tokens, confirmation IDs, and addresses out of shared transcripts. The [P08 public verification](p08-report.md#final-public-acceptance) records the official SDK results and readiness of the deployed endpoint.
