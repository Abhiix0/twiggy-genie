# Twiggy Genie

Twiggy Genie is an AccioJob India AI Open Round 2 build for simulated food ordering. The P05 web application supports account setup, catalogue discovery, menus, carts, streamed Genie conversations, checkout, order tracking, and MCP connection setup.

Start with the [P05 web setup and acceptance walkthrough](docs/p05-web.md), [P05 phase report](docs/p05-report.md), and [architecture](ARCHITECTURE.md). The [Genie API](docs/genie-api.md) and [MCP client walkthrough](docs/p03-mcp.md) also work independently of the web UI.

P06.5 adds canonical catalogue imagery and consent-based delivery location, and refines the existing responsive layouts and budget warnings. See the [P06.5 acceptance checklist and verification](docs/p065-report.md) and [catalogue asset guide](apps/web/public/README-ASSETS.md).

P06.6 adds deterministic compound allergen handling and PostgreSQL-backed evaluator and live Genie admission. See the [production hardening report](docs/p06.6-report.md) and [deployment rehearsal](docs/deployment.md).

## Production acceptance

The public web app is at [twiggy-genie-rho-ecru.vercel.app](https://twiggy-genie-rho-ecru.vercel.app) and the API is at [twiggy-genie-api-ua19.onrender.com](https://twiggy-genie-api-ua19.onrender.com). Public liveness, database readiness, evaluator token issuance, authenticated MCP and the provider-free Genie event stream passed. The Vercel sign-in and signup forms are enabled. Hosted sign-in with the disposable account and public live-model behavior remain under verification. See the [production acceptance report](docs/p08-report.md#final-public-acceptance) for evidence and limitations. [Successful hosted CI run on `f7e5e4d`](https://github.com/Abhiix0/twiggy-genie/actions/runs/51649190754)

External evaluators mint a fresh bearer with `POST /api/eval/token` and send `Authorization: Bearer <token>` to the public backend's exact [MCP endpoint](https://twiggy-genie-api-ua19.onrender.com/mcp). The official SDK discovered all eight mandatory tools on the public service. [SDK smoke command and client configuration](docs/p03-mcp.md)

The token request accepts `{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}`. An external MCP client uses Streamable HTTP with the endpoint above and the returned bearer. This read-only smoke command mints its own evaluator token and lists tools, searches the catalogue and opens a menu.

```powershell
Set-Location apps/server
uv run --locked python -m twiggy.mcp_smoke --url https://twiggy-genie-api-ua19.onrender.com/mcp
```

## Evaluation status

P06 exercised all 40 supplied intents with a deterministic provider over real authenticated Genie SSE, official MCP HTTP transport, and PostgreSQL. The final fixture run recorded 17 passes, 17 task failures, six safe-unavailable cases and zero observed constraint violations. Abhi authorized fixture runs only. The P06 live count is **0 of 40**, so live task success, constraint-violation rate, mean tool calls, latency, token usage, and estimated cost are unmeasured. The configured live target is Groq `openai/gpt-oss-20b`. The competition's live evaluation minimum remains open. [P06 evidence, per-intent outcomes and reproduction commands](docs/p06-report.md)

P08 attempted all 40 original intents on Groq `openai/gpt-oss-20b` using the production-equivalent local API. The baseline includes 25 valid cases with an actual model response. Across all 40 cases it recorded 17 passes (42.5%), eight safe-unavailable outcomes, seven task failures and eight provider errors. There were zero observed constraint violations or unauthorized orders. The mean was 1.60 tool calls per case. Mean, median and P95 latency were 18.01, 25.25 and 26.13 seconds, including request pacing. Groq reported 52,214 prompt and 4,658 completion tokens for the turns with usage, equivalent to $0.01055 at uncached list prices. Total cost is unmeasured for the two HTTP 400 replies. [Per-intent baseline](docs/p08-live-baseline.csv) · [Evidence and reproduction](docs/p08-report.md)

## Run locally

Use Node 24.13.0 with npm 11.6.2, Python 3.14.2 with uv 0.11.11, and PostgreSQL 18.4. Run these PowerShell commands from the repo root on first setup.

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Set the generated password as `POSTGRES_PASSWORD` in the ignored `.env` and in `DATABASE_URL=postgresql+psycopg://twiggy:PASSWORD@127.0.0.1:55432/twiggy_p00`. Run `docker compose up -d --wait postgres`. A native PostgreSQL install works too. Use a dedicated local database and adjust its connection string in `.env`.

The backend exposes MCP once running. The default Host allowlist permits loopback clients. For Genie, configure `GROQ_API_KEY` in the ignored `.env` and set `GENIE_MCP_URL` if the backend listens on a port other than 8000. Start the backend in one terminal.

```powershell
Set-Location apps/server
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m twiggy.serve
```

Set `SUPABASE_URL` in the backend `.env` to your Supabase project URL. Set `TWIGGY_SUPABASE_URL` to the same project and `TWIGGY_SUPABASE_PUBLISHABLE_KEY` in an ignored `apps/web/.env.local`. Enable email auth, use asymmetric project signing keys and allow `http://127.0.0.1:3000/auth/callback` for email confirmation. Start the web app in a second terminal from the repo root. For a disposable local account without a hosted project, follow the browser fixture steps in the acceptance walkthrough.

```powershell
Set-Location apps/web
npm.cmd ci --no-audit --no-fund
npm.cmd run dev
```

The web process defaults to `http://127.0.0.1:8000` for the backend. To override it, set `TWIGGY_BACKEND_ORIGIN` in the web terminal or in an ignored `apps/web/.env.local` file. Use a bare HTTPS origin or an HTTP origin on `127.0.0.1`.

## Acceptance walkthrough

1. Run `curl.exe --fail http://127.0.0.1:8000/healthz` and `curl.exe --fail http://127.0.0.1:8000/api/ready`. Look for `{"status":"ok"}` and `{"status":"ready"}`. Ready returns 503 until the database is reachable, Alembic head is applied, and the catalogue is seeded.
2. Open the local web app at `http://127.0.0.1:3000`. Sign up, set a city and food preferences, then follow the [desktop and mobile acceptance walkthrough](docs/p05-web.md#desktop-and-mobile-acceptance).
3. From the repo root, run `python scripts/audit_dataset.py`. Look for `csv_parity: true`, 120 restaurants, 3,000 dishes, 40 intents and both anomalies. With the supplied ZIP, add `--archive PATH_TO_ZIP` to verify SHA-256. Use `--source PATH_TO_EXTRACT` for a separately supplied extract. The script reads the source files and hashes the ZIP without extracting it.
4. From `apps/server`, run `uv run --locked python -m twiggy.mcp_smoke`. It mints an evaluator token, discovers 12 tools, searches, and reads a menu at exact `/mcp`. Look for protocol `2025-11-25` and `"sse": true`. Add `--mode modern` for the newer JSON response path or follow the [interactive placement walkthrough](docs/p03-mcp.md).
5. Follow the [P02 checkout walkthrough](docs/p02-api.md#abhis-walkthrough) in a disposable database. Check a stale preview, one successful order, a rejected placement retry, cancellation, and ownership isolation.
6. Follow the [Genie walkthrough](docs/genie-api.md#abhis-walkthrough) for streamed recommendations, cart changes, explicit approval, order tracking, and the reproducible provider-fixture test.

The existing extract at `data/twiggy_genie_v1/` is the canonical input. Dataset redistribution permission remains to be confirmed with the competition brief. Keep separately obtained originals in an ignored path such as `data/raw/`.

## Reproduce CI checks

From `apps/server`, set `P00_TEST_DATABASE_URL` and `P01_TEST_DATABASE_URL` in the test terminal to the same dedicated local URL as `DATABASE_URL`. These opt into real PostgreSQL integration, including the P03 loopback MCP suite. Run the migration round trip only on a disposable database. Downgrade removes the phase tables and their data.

```powershell
uv sync --locked
uv run --locked ruff check twiggy migrations tests
uv run --locked ruff format --check twiggy migrations tests
uv run --locked mypy twiggy migrations tests
uv run --locked alembic upgrade head
uv run --locked alembic downgrade base
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked alembic check
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m twiggy.catalogue.seed
uv run --locked pytest
```

From `apps/web` run `npm ci --no-audit --no-fund`, `npm run lint`, `npm run typecheck`, `npm test`, and `npm run build`. The browser job runs `npm run test:e2e` with a separate seeded PostgreSQL database and deterministic provider. Use `npm.cmd` on PowerShell if script execution is restricted. From the root run `python scripts/audit_dataset.py`, `python -m unittest discover -s scripts/tests -v` and `gitleaks git --redact --log-opts=--all .`. See [browser and CI setup](docs/p05-web.md#browser-and-ci-checks).
