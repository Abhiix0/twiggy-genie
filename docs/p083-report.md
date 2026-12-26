# P08.3 product quality and release evidence

**Status PARTIAL.** The changes and local verification are recorded below. Hosted Groq activation and authenticated human browser acceptance depend on verified external prerequisites.

## Findings

- The previous browser build sent the selected cuisine to the backend and returned matching PostgreSQL catalogue rows. Filters and pagination lived in component state. Refresh and navigation lost the search, the old count was visible during loading, and the filter grid’s CSS overrode its collapsed state. P08.3 uses validated URL parameters, backend counts, request cancellation, and loading skeletons. The menu inherits applicable discovery filters and treats restaurant and dish ratings independently.
- The commerce proxy’s 12-second normal timeout was shorter than a Render Free spin-up. A temporary profile error after valid Supabase login could leave the user at a generic retry state. The fast path still reads the profile directly. A transient failure now triggers a bounded authenticated probe of `/api/ready`, followed by one safe profile retry. The browser preserves the session and offers recovery after a timeout. [Render Free cold starts](https://render.com/docs/free#spinning-down-on-idle) · [Vercel function duration](https://vercel.com/docs/functions/configuring-functions/duration)
- On the deployed snapshot, the provider is optional and production auto mode does not activate Groq. The reported offline message alone does not distinguish explicit disablement from auto mode. The activation is authorized for signed-in users once the exact Render key and remaining allowance are verified. The proposed limits reserve capacity on the verified Free plan and remain subject to the remaining project and organization allowances. [Operator configuration](deployment.md#groq-free-activation-for-signed-in-users)
- Genie now recognizes bounded cuisine and constraint searches, previous-order questions, budget requests and numbered catalogue references without an external model. Those paths use the official authenticated MCP transport. Prior orders provide context for fresh catalogue checks, and reordering from the profile uses the existing validated cart flow. Final placement still requires the original checkout protocol.

## Production evidence

| Check | Independently observed result |
| --- | --- |
| Release baseline | Local and remote `main` started at `7e6bf30f6e0f3b95372ce2fd2faa4f5096f40f6b`. Abhi confirmed the same active SHA on Render and Vercel. |
| CI baseline | `server`, `web`, `browser`, and `secrets` all succeeded for `7e6bf30`. [GitHub Actions run 51910309105](https://github.com/Abhiix0/twiggy-genie/actions/runs/51910309105) |
| Public origins | Frontend `/`, `/login`, `/signup`, `/api/session` and backend `/healthz` and `/api/ready` returned HTTP 200. The session was configured and signed out. `/profile` served the frontend shell while the private profile API returned 401. |
| Official public MCP | Legacy negotiated `2025-11-25` over SSE and modern negotiated `2026-07-28` over JSON. Both discovered the deployed 12 tools. Exact `/mcp` rejected missing and invalid bearers with 401 without redirect, and `/mcp/` returned 404. |
| Cancellation | A new disposable order was cancelled in 8.965 seconds and tracking returned `CANCELLED`. |
| Delivery | A separate order had `PLACED` at 0 seconds, `ACCEPTED` at 10, `PREPARING` at 20, `OUT_FOR_DELIVERY` at 120, and `DELIVERED` at 200. Its quoted ETA was 20 simulated minutes. This establishes effective simulator factor six for the new order. Late cancellation returned `ORDER_NOT_CANCELLABLE`. |
| Provider-independent SSE | The public backend accepted “Show my cart.” It emitted `tool_started`, `tool_completed`, `cart_updated`, `text_delta`, and `done`. First tool event 7.825 s, completion 18.218 s. |

The public deployment baseline predates the P08.3 code. Its exact live tool, turn and provider settings still need runtime configuration evidence. The release checks below keep hosted failures and local results separate.

## Evaluation

| Run | Attempted | Strict passes | Safe unavailable | Task failures | Provider errors | Constraint violations | Unauthorized orders |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Historical P08 live baseline, 25 valid model-backed cases | 40 | 17 (42.5%) | 8 | 7 | 8 | 0 | 0 |
| P08.3 deterministic fixture, complete manifest | 40 | 24 (60%) | 9 | 7 | 0 | 0 | 0 |
| P08.3 deterministic smoke, cases 4 and 9 | 2 | 2 | 0 | 0 | 0 | 0 | 0 |

The full fixture run at `68bfac0` used the unchanged `twiggy-p06-v1.1` scorer and original manifest on the disposable PostgreSQL database. Mean MCP calls per case were 2.375. Mean latency was 1.263 s, median 1.119 s, P95 2.597 s, and median time to first meaningful event 514 ms. Cases 5, 6, 12, 19, 26, 33, and 40 failed the strict scorer. The smoke averaged 1.5 MCP calls and 1.575 s per case. Fixture completions had no reported tokens or list-price estimate and made zero external provider requests. No P08.3 live rerun was executed. The previous P08.2 full fixture had the same outcome counts. [Original live evidence](p08-report.md) · [P08.2 history and failure walkthrough](p08.2-report.md)

From `apps/server`, set `P06_TEST_DATABASE_URL` to the seeded disposable database and use fresh output directories for the fixture runs.

```sh
uv run --locked python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output ../../.local/p083-smoke
uv run --locked python -m twiggy.eval_runner --mode fixture --output ../../.local/p083-eval
```

## Mandatory requirements

| Requirement | Evidence | Hosted release gate |
| --- | --- | --- |
| M1 Authentication, profile and isolation | Browser runs used the existing Supabase test adapter, real commerce API and separate authenticated users. The second account could not read the first account’s order. | Two human accounts need hosted email confirmation and acceptance. |
| M2 Catalogue, carts and lifecycle | Browser tests used real seed data for all eight cuisine filters. Server tests cover the correlated price, diet, spice, rating, ETA and allergen filters. Disposable production orders separately confirmed cancellation and the full delivery timeline on the baseline release. | Repeat key checks after release. |
| M3 Authenticated official MCP | Both official client modes passed in production on the baseline. Integration tests cover typed tools, token scoping, ownership and confirmation. | Repeat both modes on the final release, including discovery of `list_orders`. |
| M4 Agent workflow | Real MCP integration and the browser fixtures cover scoped discovery, ordinal references, cart versions, consent, tracking, and recovery. | Signed-in live Groq is pending verified organization, key and allowance. |
| M5 Code-enforced safety | The PostgreSQL suite covers dietary/allergen constraints, budget and high-value approval, expired, stale, foreign and replayed confirmations, eight stored injection cases, and concurrency. | Repeat a disposable hosted checkout and isolation check. |
| M6 Reproducible evaluation | Original 25 valid model-backed cases documented, with all 40 inputs rerun deterministically using the same scorer. | Current model behavior remains unmeasured. |

## Local verification

Python 3.14.2, uv 0.11.11, Node 24.13.0, npm 11.6.2, PostgreSQL 18.4, and the existing lockfiles were used. Backend and browser ran against separate disposable databases.

| Command | Result |
| --- | --- |
| `uv sync --locked` | Passed |
| `uv run --locked ruff check twiggy migrations tests` | Passed |
| `uv run --locked ruff format --check twiggy migrations tests` | Passed, 63 files |
| `uv run --locked mypy twiggy migrations tests` | Passed, 63 files |
| `uv run --locked pytest -p no:cacheprovider --basetemp ../../.local/p083-backend-final --tb=short` | 161 passed, zero failed or skipped |
| `uv run --locked alembic upgrade head`, `uv run --locked alembic downgrade base`, `uv run --locked alembic upgrade head`, `uv run --locked alembic check` | Passed on the migration-only database, and drift check passed |
| `uv run --locked python -m twiggy.catalogue.seed` twice | First import created the seed, second import was idempotent. 120 restaurants, 3,000 dishes, and zero orphan dishes. |
| `python scripts/audit_dataset.py --archive PATH_TO_ORIGINAL_ZIP` and `python -m unittest discover -s scripts/tests -v` | Audit passed with source parity, known anomalies and verified archive checksum. Five tests passed. |
| `npm ci --no-audit --no-fund`, `npm run lint`, `npm run typecheck`, `npm test`, `npm run build` | All passed. Twelve web tests passed with zero failed or skipped. |
| `npm run test:e2e` | 19 Chromium journeys passed with zero failed or skipped. The final run includes the corrected discovery locator. The responsive journey passed at 360, 390, 768, 1280, 1440 and 1920 px. |
| `actionlint .github/workflows/p00.yml` | Passed |

## Manual acceptance after release

1. Confirm both disposable accounts using the Twiggy Genie email links in your inbox. Open the links individually and keep credentials in the Git-ignored `.local/p08-browser.env`. Keep email verification enabled in Supabase.
2. On desktop, sign in with account A, deny location access, save a manual address and update diet, allergens and budget. Reload Profile, filter discovery, add and update cart items, and verify the order appears only after explicit approval. Check tracking and sign out.
3. On mobile, sign in with account B in a separate browser context. Verify account A’s cart, order URL and checkout quote are inaccessible. Check independent Profile and Orders views and sign out.
4. Verify the GitHub Actions jobs and active Render and Vercel revisions against the release SHA. Confirm Vercel allows the route’s configured duration and check the Render runtime values in its dashboard.
5. Match the Render Groq key to the verified Free project and check its remaining daily and minute allowance. Apply the documented ceilings within that balance and keep `GENIE_EVAL_LIVE_ENABLED=false`. Test a bounded signed-in model smoke under the approved allowance. [Render and Groq configuration](deployment.md#groq-free-activation-for-signed-in-users)

## Walkthrough

1. Ask for “biryani restaurants within my current budget,” then say “Add the second one” and “Make it two.” Genie uses the authenticated catalogue, stores the returned dish IDs, and uses the versioned cart. It asks which item to change if the reference is ambiguous.
2. Ask Genie to preview checkout. Show that recent orders still has no new entry. The application owns the private confirmation and binds it to the user, cart and profile versions, quote and expiry. If necessary, acknowledge the default budget overage and high total as separate stages.
3. Approve the displayed order. PostgreSQL locks the affected commerce and confirmation state and records the order atomically. Repeating the approval cannot consume the same confirmation twice. Open Profile to see the order and show that Reorder prepares a new cart against the current catalogue and restrictions.
4. Explain that the backend revalidates the profile and added request constraints against prices and listed allergens, and rejects closed restaurants. The API withholds injected restaurant descriptions from the planner. The integration suite includes all eight known injected rows.
5. Show the historical prawn-curry case and its shellfish exclusion. The known incompatible request now triggers a compatible curry search with the exclusion applied. The deterministic scorer passed the revised path. The unchanged historical live run remains the comparison point. [P08.2 per-case evidence](p08.2-report.md)
