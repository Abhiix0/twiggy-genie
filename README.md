# Twiggy Genie

Twiggy Genie is an AccioJob India AI Open Round 2 build for simulated food ordering. The web application supports account setup, catalogue discovery, menus, carts, streamed Genie conversations, checkout, order tracking, and MCP connection setup.

## Judge entry points

[Frontend](https://twiggy-genie-rho-ecru.vercel.app) · [Backend readiness](https://twiggy-genie-api-ua19.onrender.com/api/ready) · [Exact MCP endpoint](https://twiggy-genie-api-ua19.onrender.com/mcp) · [Local setup](#run-locally) · [Three-minute walkthrough and P08.9 checks](docs/p089-report.md) · [Architecture](ARCHITECTURE.md) · [Environment example](.env.example)

### Try the app

1. [Sign in](https://twiggy-genie-rho-ecru.vercel.app/login) with a verified disposable account supplied privately by Abhi through the authorized judging channel. If none is supplied, [sign up](https://twiggy-genie-rho-ecru.vercel.app/signup) using an inbox you control, follow the confirmation email in the same browser and sign in. No public password or shared test account is required.
2. Complete onboarding. For the local P08.9 rehearsal choose Hyderabad, non-vegetarian, no saved allergens and ₹500. With an empty cart, start a fresh Genie chat and ask **Show me vegetarian biryani under ₹300 without peanuts**. Inspect the listed allergens and prices before choosing a card. Catalogue labels cannot rule out kitchen cross-contact.
3. Ask “Add the first one”, then “Checkout”. Review the quote before approving. Orders and tracking are simulated. The web session and an external evaluator have separate identities and carts.

### Connect an MCP client

Connect a Streamable HTTP client to the exact `/mcp` path. Issue a disposable evaluator bearer with `POST /api/eval/token` using the desired city, diet, allergens and budget, then pass it as `Authorization: Bearer <token>`. A successful request returns HTTP 201 with a fresh token, valid for 24 hours by default. Keep the bearer and checkout confirmations off screen. This token cannot sign in to the web app. The catalogue and ordering API expose 14 typed MCP tools. Both SDK protocol modes share the same ownership and checkout rules. [Tool and consent contracts](docs/mcp-contract.md)

For a strict-client demo, use MCP Inspector 2.13.0 with Streamable HTTP and the same authorization header. List the tools, preview a cart, then demonstrate a structured rejection using a consumed confirmation from an explicitly approved simulated checkout. [P08.8 local rehearsal](docs/p088-report.md)

The original 40-intent deterministic evaluator distinguishes 29 strict successes from 11 safely unavailable requests. The historical live evaluation recorded 17/40 strict successes, with 25 valid model-backed cases. Read the release report for the candidate's exact verification and hosted status before using it for submission.

Required tools are `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order` and `cancel_order`. Extensions are `update_cart_item`, `remove_from_cart`, `replace_cart_item`, `clear_cart`, `list_orders` and `meal_recommendations`.

### Feature status

The following evidence is local unless marked historical. [Main CI](https://github.com/Abhiix0/twiggy-genie/actions/runs/52108038281) and [release CI](https://github.com/Abhiix0/twiggy-genie/actions/runs/52107273708) cover P08.8. P08.9 publication and signed-in hosted verification are pending.

| Area | Implemented and checked locally | Qualification |
| --- | --- | --- |
| M1 Accounts | Sign-in, profile, location and isolation | Browser tests use a local signed auth fixture |
| M2 Commerce | Filters, prep plus travel ETA, cart and lifecycle | No payments or physical delivery |
| M3 MCP | 14 typed tools, two official SDK modes, strict Inspector | Use exact `/mcp` with a bearer |
| M4 Genie | Grounded search, edits, clarification and approval | Complex planning may require authorized Groq access |
| M5 Safety | Diet, listed allergens, spend, ownership and replay checks | A hard cap cannot be waived by approval |
| M6 Evaluation | [Run the original 40 cases](#evaluation-status) | Scripted and live metrics are separate |
| Hinglish | Common mixed-language requests and edits | Bounded vocabulary |
| Voice | Editable dictation and optional playback | Adapters tested. Physical browser support varies |
| Meal time | Five IST windows rank eligible dishes | Open status still comes from the catalogue |
| Memory | Favourites from delivered orders | New accounts have no invented history |
| Tracking | Owned SSE updates and reconnect | Hosted reconnect pending |

Abhi directed the product and supplied audit evidence. Codex assisted with implementation, diagnosis, tests and documentation. Runtime language-model access is optional and requires separate authorization. See the [AI usage log](docs/ai-usage.md) and [deployment guide](docs/deployment.md).

## Phase history

Start with the [P05 web setup and acceptance walkthrough](docs/p05-web.md), [P05 phase report](docs/p05-report.md), and [architecture](ARCHITECTURE.md). The [Genie API](docs/genie-api.md) and [MCP client walkthrough](docs/p03-mcp.md) also work independently of the web UI.

P06.5 adds canonical catalogue imagery and consent-based delivery location, and refines the existing responsive layouts and budget warnings. See the [P06.5 acceptance checklist and verification](docs/p065-report.md) and [catalogue asset guide](apps/web/public/README-ASSETS.md).

P06.6 adds deterministic compound allergen handling and PostgreSQL-backed evaluator and live Genie admission. See the [production hardening report](docs/p06.6-report.md) and [deployment rehearsal](docs/deployment.md).

## Historical production acceptance

The P08.3 production recheck verified public readiness, both official authenticated MCP client modes, cancellation before preparation, and the complete simulated delivery lifecycle on disposable evaluator accounts. Production ran `7e6bf30f6e0f3b95372ce2fd2faa4f5096f40f6b` on Render and Vercel, as confirmed in both dashboards. Hosted Groq activation requires verification of the Render key and current remaining Free allowance. Authenticated browser acceptance uses the disposable accounts after email confirmation. [P08.3 evidence](docs/p083-report.md) · [P08.1 history](docs/p08.1-report.md) · [Public frontend](https://twiggy-genie-rho-ecru.vercel.app) · [Public backend](https://twiggy-genie-api-ua19.onrender.com) · [Verified GitHub Actions run 51910309105](https://github.com/Abhiix0/twiggy-genie/actions/runs/51910309105)

The P08.4 public probes confirmed readiness, configured frontend auth and all 13 tools in both official MCP modes. Hosted Actions passed server, web, browser and secrets for `2a023cea138dabea076cc51a33fa74e3651ebfff`. P08.5 adds Hinglish ordering, browser speech, time-based meal picks, delivered-order favourites and live tracking inside Genie. Hosted checks for the current candidate remain pending. [P08.4 public evidence](docs/p084-report.md#independent-public-observations) · [P08.4 green Actions run](https://github.com/Abhiix0/twiggy-genie/actions/runs/51972372545) · [P08.5 report](docs/p085-report.md) · [Judge walkthrough](docs/p085-demo-walkthrough.md)

External evaluators mint a fresh bearer with `POST /api/eval/token` and send `Authorization: Bearer <token>` to the public backend's exact MCP endpoint. The original smoke covered the mandatory eight and four cart edits. Current local discovery also includes history and meal recommendations. [Public MCP](https://twiggy-genie-api-ua19.onrender.com/mcp) · [SDK smoke and client configuration](docs/p03-mcp.md)

The token request accepts `{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}`. An external MCP client uses Streamable HTTP with the endpoint above and the returned bearer. This read-only smoke command mints its own evaluator token and lists tools, searches the catalogue and opens a menu.

```powershell
Set-Location apps/server
uv run --locked python -m twiggy.mcp_smoke --url https://twiggy-genie-api-ua19.onrender.com/mcp
uv run --locked python -m twiggy.mcp_smoke --url https://twiggy-genie-api-ua19.onrender.com/mcp --mode modern
```

## Evaluation status

P06 exercised all 40 supplied intents with a deterministic provider over authenticated Genie SSE, official MCP HTTP transport and PostgreSQL. That phase recorded 17 passes, 17 task failures, six safe-unavailable cases, zero observed constraint violations and **zero live model-backed cases**. [P06 historical evidence](docs/p06-report.md)

P08 met the competition minimum with 25 valid model-backed cases using Groq `openai/gpt-oss-20b` on the production-equivalent local API. Across all 40 original intents it recorded 17 passes (42.5%), eight safe-unavailable outcomes, seven task failures, eight provider errors, zero observed constraint violations and zero unauthorized orders. The mean was 1.60 MCP calls per case. Mean, median and P95 latency were 18.01, 25.25 and 26.13 seconds, including request pacing. Groq reported 52,214 prompt and 4,658 completion tokens for turns with usage, equivalent to $0.01055 at uncached list prices. Total cost is unmeasured for the two HTTP 400 replies. [Original per-intent baseline](docs/p08-live-baseline.csv) · [P08 evidence and live evaluation instructions](docs/p08-report.md)

To reproduce fixture results, use a seeded loopback PostgreSQL database named `twiggy_p06_*`, set `P06_TEST_DATABASE_URL` to its URL, and run from `apps/server`.

```powershell
uv run --locked python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output ../../.local/eval-smoke
uv run --locked python -m twiggy.eval_runner --mode fixture --output ../../.local/eval-full
```

Use a fresh output directory for each run. P08.2 recorded 10 of 10 passes in the priority fixture rerun and 24 of 40 in the full fixture run, with zero observed violations or unauthorized orders. The unchanged competition manifest and scorer were used. Live P08.2 verification remains open. [P08.2 regression results and walkthrough](docs/p08.2-report.md)

P08.3 reran the full unchanged suite deterministically. It recorded 24 passes (60%), nine safe-unavailable outcomes, seven task failures, zero provider errors, zero constraint violations, and zero unauthorized orders. The fixture averaged 2.375 MCP calls and 1.263 seconds per case. There was no live provider rerun. [P08.3 evaluation and walkthrough](docs/p083-report.md#evaluation)

The final P08.4 code reran all 40 original intents with the unchanged scorer. It recorded **29 strict passes (72.5%)**, 11 safe-unavailable outcomes, and zero task failures, provider errors, infrastructure errors, observed constraint violations or unauthorized orders. It averaged 2.375 MCP calls and 1.970 seconds per case, with a 3.660-second P95. The historical live baseline remains separate. [P08.4 evaluation](docs/p084-report.md#evaluation) · [Adversarial matrix](docs/p084-adversarial-matrix.md) · [Manual acceptance](docs/p084-manual-acceptance.md)

P08.5 preserved **29/40 strict fixture passes** and 11 safe-unavailable outcomes, with zero observed violations and unauthorized orders. The final run averaged 2.375 MCP calls and 0.892 seconds per case. P08.5 made zero live model calls. [P08.5 evaluation and bonus evidence](docs/p085-report.md#original-evaluation)

P08.6 corrects the independent P08.5 audit findings and preserves all 40 fixture outcomes by case ID. The original evaluator and historical live evidence remain available. [P08.6 release evidence](docs/p086-report.md) · [Persistent-guard rehearsal](docs/p086-acceptance-matrix.md) · [Judge walkthrough](docs/p085-demo-walkthrough.md)

P08.7 separates approval questions from consent, persists restrictions before clarification, version-checks Genie card actions, and fixes meal query validation and ranked pagination. The [local release report](docs/p087-report.md) records the independent audit rerun, the unchanged evaluation outcomes, and the hosted gates. [Ordering rehearsal](docs/p087-acceptance-matrix.md)

## Run locally

Use Node 24.13.0 with npm 11.6.2, Python 3.14.2 with uv 0.11.11, and PostgreSQL 18.4. Use these PowerShell commands for a fresh clone. Skip the first two lines in an existing checkout.

```powershell
git clone https://github.com/Abhiix0/twiggy-genie.git
Set-Location twiggy-genie
Copy-Item .env.example .env
```

Generate a random URL-safe password privately. Set it as `POSTGRES_PASSWORD` in the ignored `.env` and in `DATABASE_URL=postgresql+psycopg://twiggy:PASSWORD@127.0.0.1:55432/twiggy_p00`. Run `docker compose up -d --wait postgres`. A native PostgreSQL install works too. Use a dedicated local database and adjust its connection string in `.env`.

The backend exposes MCP once running. The default Host allowlist permits loopback clients. Keep `GENIE_PROVIDER_MODE=disabled` and `GENIE_EVAL_LIVE_ENABLED=false`. No provider key is needed for deterministic discovery or checkout. Set backend `SUPABASE_URL` before startup for human login. The server derives its loopback MCP URL from `PORT`. Start the backend in one terminal.

```powershell
Set-Location apps/server
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m twiggy.serve
```

Set `SUPABASE_URL` in the backend `.env` to your Supabase project URL. Set `TWIGGY_SUPABASE_URL` to the same project and `TWIGGY_SUPABASE_PUBLISHABLE_KEY` in an ignored `apps/web/.env.local`. Enable email auth, use asymmetric project signing keys and allow `http://127.0.0.1:3000/auth/callback` for email confirmation. Start the web app in a second terminal from the repo root. Set `TWIGGY_WEB_ORIGIN=http://127.0.0.1:3000` and `TWIGGY_PUBLIC_MCP_URL=http://127.0.0.1:8000/mcp` locally. For a disposable local account without a hosted project, follow the [browser fixture steps](docs/p05-web.md#browser-and-ci-checks).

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
4. From `apps/server`, run `uv run --locked python -m twiggy.mcp_smoke`. It mints an evaluator token, discovers the typed tools, searches, and reads a menu at exact `/mcp`. Look for protocol `2025-11-25` and `"sse": true`. Add `--mode modern` for the newer JSON response path. To test production, pass `--url https://twiggy-genie-api-ua19.onrender.com/mcp`. [Interactive placement walkthrough](docs/p03-mcp.md)
5. Follow the [P02 checkout walkthrough](docs/p02-api.md#abhis-walkthrough) in a disposable database. Check a stale preview, one successful order, a rejected placement retry, cancellation, and ownership isolation.
6. Follow the [Genie walkthrough](docs/genie-api.md#abhis-walkthrough) for streamed recommendations, cart changes, explicit approval, order tracking, and the reproducible provider-fixture test.

The canonical extract is at `data/twiggy_genie_v1/`. The dataset instructions designate it for seeding and evaluating the competition build. The original ZIP SHA-256 verified as `c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f`. Public redistribution permission remains unverified. Keep the archive in an ignored location such as `data/raw/`. [Dataset instructions](data/twiggy_genie_v1/README.md)

## Reproduce CI checks

From `apps/server`, set `P00_TEST_DATABASE_URL`, `P01_TEST_DATABASE_URL` and `P06_TEST_DATABASE_URL` in the test terminal to the same dedicated local URL as `DATABASE_URL` (127.0.0.1, database `twiggy_p06_ci`). These opt into real PostgreSQL integration, including the P03 loopback MCP suite. Run the migration round trip only on a disposable database. Downgrade removes the phase tables and their data.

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
