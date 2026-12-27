# Twiggy Genie

**Find a meal, change your mind and review the exact bill before you order.** Twiggy Genie is a simulated food-ordering app built for AccioJob India AI Open, Round 2. Browse the menu, ask Genie in English or Hinglish, or connect an MCP client. All three paths use the same catalogue, prices and checkout rules.

[Open Twiggy Genie](https://twiggy-genie-rho-ecru.vercel.app) · [API readiness](https://twiggy-genie-api-ua19.onrender.com/api/ready) · [Connect MCP](#connect-an-mcp-client) · [Run locally](#run-locally) · [Evaluation](#evaluation-status) · [Architecture](ARCHITECTURE.md)

[![Twiggy full-stack checks](https://github.com/Abhiix0/twiggy-genie/actions/workflows/p00.yml/badge.svg?branch=main)](https://github.com/Abhiix0/twiggy-genie/actions/workflows/p00.yml)

![Genie conversation with recommendations and a cart alongside the chat](docs/assets/genie-workspace.png)

## Judge entry points

### Try the app

1. **Sign in.** Open [Login](https://twiggy-genie-rho-ecru.vercel.app/login) in a private window. Use a verified test account supplied privately if available, or [sign up](https://twiggy-genie-rho-ecru.vercel.app/signup) with an inbox you control. Confirm the email in the same browser. The first profile load can take about a minute while Render wakes up.
2. **Set a baseline.** Choose Hyderabad, non-vegetarian, no saved allergens and a ₹500 default budget for this disposable account. Start with an empty cart and a new Genie conversation.
3. **Ask for a constrained meal.** Try “Show me vegetarian biryani under ₹300 without peanuts”. Check the price, diet and listed allergens on the cards. Expand **Tool activity** to see what Genie used.
4. **Test a follow-up.** Say “Add the first one”, then “Make it two”. If the new total breaks your ₹300 limit, expect Genie to keep the cart within the limit. Check the quantity and total before continuing.
5. **Review the order.** Ask for “Checkout”. The preview alone creates no order. Approve the displayed quote to place one simulated order. Open **Track order**, refresh and check that the timeline resumes. Try **Profile → Recent orders** to revisit it.

No payment is collected and no food is dispatched. Allergen checks use catalogue labels. They cannot establish kitchen cross-contact safety.

[Home](docs/assets/home-dashboard.png) · [Restaurant menu](docs/assets/restaurant-menu.png) · [Mobile recommendations](docs/assets/recommendation-mobile.png) · [Checkout and tracking](docs/assets/checkout-tracking.png) · [Full rehearsal](docs/p089-report.md)

### Connect an MCP client

Use **Streamable HTTP** at **`https://twiggy-genie-api-ua19.onrender.com/mcp`**. Keep the exact path without a trailing slash. Opening the URL in a browser does not establish an authenticated MCP session.

For a standalone test login, issue a disposable evaluator identity. This PowerShell example keeps the token in memory.

```powershell
$api = 'https://twiggy-genie-api-ua19.onrender.com'
$profile = @{ city = 'Hyderabad'; diet = 'nonveg'; allergens = @(); budget = 500 }
$session = Invoke-RestMethod -Method Post -Uri "$api/api/eval/token" -ContentType 'application/json' -Body ($profile | ConvertTo-Json)
$headers = @{ Authorization = "Bearer $($session.token)" }
```

`POST /api/eval/token` returns HTTP 201 and a bearer valid for 24 hours by default. Supply the value of `$headers.Authorization` in the client's **Authorization** header. Keep tokens and confirmation IDs out of screenshots and logs. Each issuance creates a separate cart and order history. Web login uses Supabase.

In MCP Inspector 2.13.0, connect, list the **14 typed tools**, then search, read a menu and add a returned dish ID. Use `view_cart` and `preview_order` to show the exact bill. Obtain approval before calling `place_order`. A successful confirmation cannot be reused.

| Purpose | Tool names |
| --- | --- |
| Required discovery | `search_restaurants`, `get_menu` |
| Required cart and checkout | `add_to_cart`, `view_cart`, `preview_order`, `place_order` |
| Required lifecycle | `track_order`, `cancel_order` |
| Cart extensions | `update_cart_item`, `remove_from_cart`, `replace_cart_item`, `clear_cart` |
| History and recommendations | `list_orders`, `meal_recommendations` |

For a client that should use your **web account**, use **Profile → Connect an MCP client**. See the [tool schemas and approval protocol](docs/mcp-contract.md) and [client walkthrough](docs/p03-mcp.md).

## Feature status

| Area | Implemented behaviour |
| --- | --- |
| M1 · Accounts | Email signup and login, delivery address, optional browser location, vegetarian, non-vegetarian or Jain diet, allergens, default budget and user-owned carts and orders. |
| M2 · Commerce | 120 restaurants and 3,000 dishes across six cities. Combine cuisine, diet, price, rating and ETA filters. ETA includes preparation and distance-based travel. Closed restaurants cannot accept orders. |
| M3 · MCP | Bearer authentication, typed inputs and results, structured failures and expiring, single-use checkout confirmations. Tested with the official SDK and Inspector. |
| M4 · Genie | Streamed replies, readable tool activity, clarification for ambiguous references, quantity changes, swaps and a visible quote before approval. |
| M5 · Guardrails | Server checks diet, listed allergens, request limits and current prices. Default-budget overages require consent. Above ₹2,000, a second approval is required. Hard limits remain binding. Menu text has no authority to change rules. |
| M6 · Evaluation | Reproducible 40-intent runner with independent state checks. Results below separate scripted and live runs. |

### Bonus features

- **Hinglish and voice.** Try “₹300 ke andar veg biryani dikhao”. Dictation creates an editable draft. Send it explicitly or use text. Playback is optional. Spoken approval requires the visible checkout control.
- **Time-aware picks.** Home and Genie rank eligible meals across five India Standard Time windows.
- **Preference memory.** Delivered orders inform favourites. Reordering rechecks current availability, prices and restrictions before a fresh checkout.
- **Live tracking.** The in-chat order card follows authenticated server-sent events and reloads the saved timeline on reconnect.

Hinglish covers common ordering phrases. Speech support depends on the browser and device. The automated suite exercises speech adapters. Physical microphone and speaker checks remain a separate manual step. Recognized searches and cart operations work without Groq. More open-ended requests can require the optional model.

## Run locally

The tested toolchain uses Python 3.14.2, uv 0.11.11, Node.js 24.13.0, npm 11.6.2 and PostgreSQL 18.4. Commands below use PowerShell and Docker Compose. The API, evaluator and MCP smoke tests can run without a hosted login or model key.

### 1. Configure the database

```powershell
git clone https://github.com/Abhiix0/twiggy-genie.git
Set-Location twiggy-genie
Copy-Item .env.example .env
```

Edit the root `.env` using the [tracked example](.env.example). Replace both password placeholders with the same random URL-safe value. For human sign-in, set `SUPABASE_URL` before starting the API. Otherwise leave it unset.

```dotenv
POSTGRES_PASSWORD=REPLACE_ME
DATABASE_URL=postgresql+psycopg://twiggy:REPLACE_ME@127.0.0.1:55432/twiggy_p00
GENIE_PROVIDER_MODE=disabled
GENIE_EVAL_LIVE_ENABLED=false
```

### 2. Start FastAPI and MCP

```powershell
docker compose up -d --wait postgres
Set-Location apps/server
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m twiggy.serve
```

Check [liveness](http://127.0.0.1:8000/healthz) for `{"status":"ok"}` and [readiness](http://127.0.0.1:8000/api/ready) for `{"status":"ready"}`. A 503 from readiness means the database, migration revision or catalogue needs attention.

### 3. Start the web app

Enable email authentication and asymmetric signing keys in the same Supabase project used by the API. Allow `http://127.0.0.1:3000/auth/callback` as a redirect. Create `apps/web/.env.local` with the following values.

```dotenv
TWIGGY_SUPABASE_URL=https://YOUR_PROJECT.supabase.co
TWIGGY_SUPABASE_PUBLISHABLE_KEY=YOUR_PUBLISHABLE_KEY
TWIGGY_WEB_ORIGIN=http://127.0.0.1:3000
TWIGGY_BACKEND_ORIGIN=http://127.0.0.1:8000
TWIGGY_PUBLIC_MCP_URL=http://127.0.0.1:8000/mcp
```

In a second terminal from the repository root, run the web app and open [127.0.0.1:3000](http://127.0.0.1:3000).

```powershell
Set-Location apps/web
npm.cmd ci --no-audit --no-fund
npm.cmd run dev
```

For local browser tests without Supabase, use the [loopback authentication fixture](docs/p05-web.md#browser-and-ci-checks). Keep both environment files private. Only the backend reads `GROQ_API_KEY`. Production requires explicit `GENIE_PROVIDER_MODE=groq` to enable Groq. Evaluator live access has a separate switch. See the [deployment guide](docs/deployment.md).

## Evaluation status

The competition scorer checks 40 original intents. A safe refusal or unavailable meal earns no strict success. The separate regression suite passed **40/40 checks** across 10 holdouts and 30 follow-ups. These checks do not count toward intent success.

| Metric | P08.9 deterministic fixture | Historical P08 live Groq |
| --- | ---: | ---: |
| Strict task successes | 29/40 (72.5%) | 17/40 (42.5%) |
| Safely unavailable | 11 | 8 |
| Task failures | 0 | 7 |
| Provider errors | 0 | 8 |
| Observed constraint violations | 0 | 0 |
| Unauthorized orders | 0 | 0 |
| Mean MCP calls per case | 2.375 | 1.60 |
| Mean / median / P95 latency | 0.546 / 0.473 / 1.160 s | 18.01 / 25.25 / 26.13 s |
| Provider usage | No live calls | 52,214 input and 4,658 output tokens |
| Estimated cost | No provider spend | US$0.01055 at uncached list prices for reported usage |

Seven fixture cases had no local match and four had no eligible soy-free choice. The live run used `openai/gpt-oss-20b` through a local API with production-equivalent behaviour. Of 40 attempts, 25 had verified model-backed outcomes. Live latency includes pacing. No fresh live model evaluation was run for P08.9.

[Scoring methodology](docs/p06-methodology.md) · [Live evidence](docs/p08-report.md) · [Fixture results and case IDs](docs/p089-report.md)

### Reproduce the evaluation

Use a **new disposable database**. The evaluator accepts loopback databases named `twiggy_p06_*`. In a fresh PowerShell terminal at the repository root, with the Compose database running, use the following commands. The password prompt takes the URL-safe password from step 1.

```powershell
docker compose exec -T postgres createdb -U twiggy twiggy_p06_ci
$pw = Read-Host 'Local database password' -AsSecureString
$plain = [System.Net.NetworkCredential]::new('', $pw).Password
$env:DATABASE_URL = "postgresql+psycopg://twiggy:$plain@127.0.0.1:55432/twiggy_p06_ci"
Remove-Variable plain, pw
$env:P06_TEST_DATABASE_URL = $env:DATABASE_URL
Set-Location apps/server
uv run --locked alembic upgrade head
uv run --locked python -m twiggy.catalogue.seed
$run = "../../.local/eval-$(Get-Date -Format yyyyMMdd-HHmmss)"
uv run --locked python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output "$run/smoke"
uv run --locked python -m twiggy.eval_runner --mode fixture --output "$run/full"
```

## Reproduce CI checks

[Main CI at `16ee3b2`](https://github.com/Abhiix0/twiggy-genie/actions/runs/52119566732) passed server, web, browser and secrets. The release verification covered **348 backend tests, 12 web unit tests, 27 Chromium journeys and 5 dataset tests**. The [workflow](.github/workflows/p00.yml) defines the clean jobs. The [release report](docs/p089-report.md) records the pre-merge rehearsal.

Run the backend checks in `apps/server` with the disposable test environment above. The final two client smoke commands target the development API on port 8000. Keep it running in its original terminal.

```powershell
$env:P00_TEST_DATABASE_URL = $env:DATABASE_URL
$env:P01_TEST_DATABASE_URL = $env:DATABASE_URL
uv run --locked ruff check twiggy migrations tests
uv run --locked ruff format --check twiggy migrations tests
uv run --locked mypy twiggy migrations tests
uv run --locked alembic check
uv run --locked pytest
uv run --locked python -m twiggy.mcp_smoke
uv run --locked python -m twiggy.mcp_smoke --mode modern
```

From `apps/web`, run `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd test` and `npm.cmd run build`. For Chromium, follow the [browser setup](docs/p05-web.md#browser-and-ci-checks) using a separate seeded `twiggy_browser_ci` database and `P05_TEST_DATABASE_URL`. From the repository root, run `python scripts/audit_dataset.py` and `python -m unittest discover -s scripts/tests -v`.

## AI usage and data

Abhi directed the product, supplied audit cases and reviewed releases. Codex assisted with implementation, debugging, tests and documentation. The [AI usage log](docs/ai-usage.md) records development assistance. The [architecture](ARCHITECTURE.md) explains what the optional runtime model can propose and which decisions stay in application code.

The [competition dataset](data/twiggy_genie_v1/README.md) provides the catalogue and evaluation intents. Food images are illustrative. The original archive checksum was verified for the rehearsal. Redistribution rights remain unverified. Keep the original ZIP outside version control.
