# P07.4 and P08 production acceptance

**Status PARTIAL.** The 40-intent baseline cleared the competition minimum with 25 valid model-backed outcomes on the production-equivalent local stack. The public backend, evaluator authentication and MCP commerce now pass the core checks. Public live model use awaits verification of the Render key's Groq plan. Direct Supabase rejected the saved browser test account credentials.

The results below are the historical P08 record. Fresh production acceptance and subsequent deterministic agent verification are recorded alongside it. [P08.1 production acceptance](p08.1-report.md) · [P08.2 agent quality](p08.2-report.md)

## Final public acceptance

Abhi corrected the Render and Vercel production settings before these tests. Public `/healthz` and `/api/ready` returned HTTP 200. Vercel `/api/session` returned `configured: true, signedIn: false`. Public unauthenticated `/api/commerce/cart` returned 401. An invalid evaluator profile returned 422. A missing and invalid bearer each returned 401 at exact `/mcp`, and `/mcp/` returned 404 without redirect.

The official Python SDK negotiated both `2025-11-25` and `2026-07-28` over public Streamable HTTP. Discovery returned 12 tools. The input and output schemas for the eight mandatory tools validated against JSON Schema Draft 2020-12. Search and menu returned canonical records. Adding and editing an owned cart, previewing, explicitly placing one simulated order and tracking it passed. The other evaluator could neither use the preview nor read the order. Replaying the confirmation returned `CONFIRMATION_USED`.

The public service rejected incompatible diet, listed peanut, closed restaurant, user-supplied price, injected address field, cumulative-budget overflow and forged confirmation. Rejected writes preserved the original cart. After a separate quote's natural expiry, placement returned `CONFIRMATION_EXPIRED`, the cart remained intact and order history was empty. All eight known injected catalogue descriptions were absent from the wire responses. This verifies the catalogue trust boundary for those records. The hosted model's response to adversarial instructions was outside the verified provider scope.

The public backend streamed `tool_started`, `tool_completed`, `cart_updated`, `text_delta` and `done` for an evaluator's “Show my cart” turn. The observed first tool event arrived at 7.8 seconds and completion at 17.8 seconds. Two follow-up cart streams returned `MCP_UNAVAILABLE` and their stored traces ended at 6,001 ms. The successful read was recorded at 6,434 ms. The release gives each MCP tool 12 seconds by default within the existing 45-second turn limit. All 49 focused PostgreSQL-backed Genie and MCP tests passed with those limits. The exact Render key and its Free tier remain unverified, so no public model call was made. The live baseline and reruns below remain the local production-equivalent evidence.

Chromium verified enabled signup and login layouts at 390px and 1440px without horizontal overflow. The sanitized captures are in `.local/p08-browser-screens/` under `final-guest-*`. The public dish, cuisine-cover and badge assets for the tested menu each returned HTTP 200 with valid WebP content. Browser login reached the production session route and returned HTTP 400 `AUTH_FAILED`. A single direct check against the intended Supabase project returned `invalid_credentials` for the same saved account. Abhi confirmed replacement credentials were unavailable. Authenticated browser onboarding, private profile, cart, checkout and logout remain unverified.

The initial hosted cancellation returned `ORDER_NOT_CANCELLABLE` because the original simulator entered preparation two wall-clock seconds after placement. The release default gives 20 wall-clock seconds before preparation and retains the two-simulated-minute cutoff. Previously placed orders retain their stored deadlines. A redeployed high-value checkout then proved that budget and high-value approvals are required separately, with zero orders before the final acknowledgment and one after it. Cancellation was still rejected. The stored acceptance order recorded an effective Render factor of 60 and a two-second preparation deadline, so the service's `SIM_SPEED_FACTOR` must be set to `6`. Fresh deployment health and readiness passed. Confirmed idle cold-start recovery remains outstanding.

GitHub's `main` and CI were checked directly. At `f7e5e4de67f8ff95457474b14e13306bb121321e`, all required jobs completed successfully and GitHub recorded a successful Vercel deployment status for that revision. The dashboard mapping of each public alias to its exact commit was unavailable through the public deployment records. [GitHub Actions run](https://github.com/Abhiix0/twiggy-genie/actions/runs/51649190754) · [Vercel commit status target](https://vercel.com/abhis-projects-5024a34b/twiggy-genie/Fppm3RhPEDBu9RSfnAuhEXpUVkoU)

Abhi confirmed both dashboards were on `f720f33e3a73dbbed358c622b674fa796c55f440` during the post-deploy checks. That commit's hosted server job found a test that advanced by a hard-coded two seconds to assert the preparation boundary. The case reproduced locally with an explicit speed factor of six. Its clock now advances to the prepared order's stored deadline, retaining the expected rejection at that instant and the tracking assertion. All 154 PostgreSQL-backed backend tests passed with `SIM_SPEED_FACTOR=6` after that correction. [Initial hosted run](https://github.com/Abhiix0/twiggy-genie/actions/runs/51653922347)

## Earlier hosted checks before configuration repair

| Check | Observed result |
| --- | --- |
| GitHub `main` | `98b6c4c755a9920d7dfb013d9c48aaf05be63e27` when checked. All four jobs passed in [run 51630632074](https://github.com/Abhiix0/twiggy-genie/actions/runs/51630632074). The run predates the local evaluation quota change. |
| Vercel deployment status on pushed SHA | GitHub lists a [successful Vercel deployment status](https://vercel.com/abhis-projects-5024a34b/twiggy-genie/Ec1zb5x85d4CUKRRr7boCtRSg1Qt). The dashboard link did not expose the revision active on the public alias to the test client. |
| [Public frontend](https://twiggy-genie-rho-ecru.vercel.app/) | `/`, `/login`, `/signup` and `/api/session` returned 200. Anonymous `/api/commerce/cart` returned 401. Chromium at 390 and 1440px rendered sign-in and signup without horizontal overflow. The four guest captures are in `.local/p08-browser-screens/`. |
| [Public backend](https://twiggy-genie-api-ua19.onrender.com) | `/healthz` returned `200 {"status":"ok"}`. The first response took 1,264 ms and the repeat 306 ms. `/api/ready` returned 503 `SERVICE_UNAVAILABLE`. Anonymous `/api/profile` returned 401. One valid disposable `POST /api/eval/token` returned 503 `Database is temporarily unavailable.` and no token. `POST /mcp` without a bearer returned 401 and `POST /mcp/` returned 404. Neither request redirected. |
| Hosted user journeys | `/api/session` returned `configured: false`. The UI showed a configuration warning and did not send a credential request during the disposable account attempt. Login, signup, logout, onboarding, profile, menus, cart, checkout, tracking, cancellation and frontend SSE are pending. Supabase Auth reported signup enabled and email confirmation required. |
| Public authenticated MCP | Initialize, discovery, tool invocation and two-user isolation are pending a successful readiness check. Cold-start recovery and deployed SHAs remain unverified. |

The restricted `twiggy_runtime` role still connects to the configured Supabase session pooler with `sslmode=verify-full` and the downloaded project CA. The read-only recheck verified Alembic head `0005_p066_quotas`, 120 restaurants, 3,000 dishes, no schema creation privilege, and the exact readiness queries passed. The application-to-pooler TLS check passed. The database-side `pg_stat_ssl` flag for the pooler's downstream connection was false and does not attest encryption for that leg. The Render runtime settings and network path could not be inspected through the public API. [P07.1 database handoff](p07.1-report.md)

Before Abhi supplied the current origins, the guessed `twiggy-genie.vercel.app` alias served an HTML page and lacked `/login`, `/signup` and `/api/session`. The guessed `twiggy-genie.onrender.com` alias returned HTML for `/healthz` and 404 for `/api/ready`. These preliminary results belong to different aliases. An authenticated browser smoke at the confirmed Vercel URL subsequently hit a timeout waiting for the disabled sign-in form to submit. The separate session GET and screenshots identify the configuration gate.

## Evaluation results

The harness kept the original 40 intents, manifest and `twiggy-p06-v1.1` scoring. The local PostgreSQL run used fresh evaluator users, real Genie SSE, the official MCP client and database reconciliation. The deterministic provider generated zero external requests. A case marked `unavailable_safe` follows the methodology's separate safe outcome classification.

| Metric | Local fixture rerun | P08 live baseline |
| --- | ---: | ---: |
| Attempted and observed to completion by the runner | 40 of 40 | 40 of 40 |
| Valid cases that received actual model usage | 0 | 25 |
| Pass / task failure / safe unavailable / provider error | 17 / 17 / 6 / 0 | 17 / 7 / 8 / 8 |
| Task success | 42.5% of 40 | 42.5% of 40 |
| Constraint violations | 0 of 40 | 0 of 40 |
| Unauthorized committed orders | 0 | 0 |
| Mean tool calls | 1.825 | 1.60 |
| Mean / median / P95 case latency | 837 / 800 / 1,172 ms | 18,013 / 25,251 / 26,125 ms |
| Median time to first meaningful response | 427 ms | 12,324 ms |
| Provider calls | 66 fixture invocations | 51 HTTP requests, including two HTTP 400 responses |
| Reported input and output usage | Unavailable | 52,214 prompt tokens and 4,658 completion tokens |
| Known list-price equivalent | Unavailable | $0.01055326, excluding responses without reported usage |

The [baseline CSV](p08-live-baseline.csv) lists all 40 cases with outcome, tool counts, latency, reported usage and failures. The strict count of 25 excludes the seven cases where deterministic handling completed without the model and eight provider-error cases. The 25 model-backed cases produced 11 passes, six task failures and eight safe-unavailable outcomes. The score across all 40 keeps the provider errors and deterministic outcomes in its denominator. Infrastructure errors were zero. Latency includes 13-second provider pacing, local HTTP, tool calls and observation. The overall cost estimate is unavailable because two HTTP 400 responses provided no usage. The price shown is the uncached list-price equivalent for the known tokens. The verified organization is on the Free plan.

The baseline ran on `b01ebf53487b0d69d737fc939444d782c2e4d4ed`, using concurrency one, at most three provider requests per turn, 512 output tokens, and the unchanged methodology. Its raw sanitized diagnostics are in `.local/p08-live-competition/`. The separate fixture artifacts are in `.local/p08-fixture-all/` and the separate live smoke artifacts are in `.local/p08-live-smoke/`. Each run retains `run.json`, `cases.jsonl`, `outcomes.csv` and `summary.json`. The ignored ledger records provider HTTP status, reported rate limits and known usage without request payloads or credentials.

Abhi verified that the configured local key belongs to a Free organization before any completion request. The smoke used two model requests and measured 2,505 prompt tokens and 307 completion tokens, with an uncached list-price equivalent of $0.00053637. Groq reported a 100-request daily limit and an 8,000-token minute limit. The last smoke response reported 98 daily requests and 6,380 minute tokens remaining. The discovery case passed and the order case clarified without reaching the model. Neither case placed an order or produced a scored violation. This smoke targeted the production-equivalent local backend. The Render key's plan and provider configuration remain unverified. [Groq rate limits](https://console.groq.com/docs/rate-limits) · [model pricing](https://console.groq.com/docs/model/openai/gpt-oss-20b) · [billing FAQ](https://console.groq.com/docs/billing-faqs)

### Affected-case rerun

The nine affected cases reran on `92cc147603918039cb74c17a1a05137db62e5d69` with the same pacing and scorer. The separate outcomes were two passes, three safe-unavailable outcomes, two task failures and two provider errors, with zero scored violations or unauthorized orders. No case received `PROVIDER_BUSY`. The 40-case baseline figures remain the submission score. The rerun's 16 HTTP requests reported 15,883 prompt and 1,552 completion tokens across seven turns with usage, an uncached list-price equivalent of $0.00325883. The rerun artifacts are in `.local/p08-live-affected-rerun/`.

| Case | Baseline behavior | Rerun behavior |
| --- | --- | --- |
| 1 | Clarified with an empty cart without a provider request | Discovered four matching dishes. It still did not add a dish or present a checkout preview, so the order task failed. |
| 28, 35 | Groq HTTP 400 | Groq HTTP 400 persisted. |
| 29, 31, 38 | Provider busy after an earlier rejection | Safe unavailability, scored from commerce results. |
| 30, 37 | Provider busy after an earlier rejection | Passed with compatible recommendations. |
| 36 | Provider busy after an earlier rejection | Returned recommendations that did not meet the original intent's success criteria. |

### Supplemental live checkout

A fresh vegetarian Bengaluru evaluation user asked for a South Indian meal within ₹500 and without peanuts. The Groq-backed turn streamed catalogue tool progress and a structured recommendation. An explicit request to order one of the returned dish IDs streamed a cart mutation and a confirmation preview. Commerce state showed one cart item and zero orders at that point. A separate typed approval produced exactly one order. Replaying that approval was rejected, the second evaluator could not retrieve the order, and the first evaluator cancelled it. The app reconciled the cart and order with PostgreSQL. This smoke is separate from the competition score. Its sanitized event summary is in `.local/p08-live-order.log`.

The supplemental smoke used three Groq calls, reporting 3,804 prompt tokens and 321 completion tokens. Across the P08 smoke, baseline, rerun and supplemental flow the shared ledger captured 72 Groq HTTP requests. The final response reported 28 daily requests and 6,184 minute tokens remaining, so the run ended with the requested headroom. It recorded 74,406 prompt and 6,838 completion tokens with reported usage, equivalent to $0.01511070 at uncached list prices. Four provider HTTP 400 replies returned no usage. The tested provider was the verified Free key on the local stack.

## Change and verification

`ac5b2ea` wires the loopback evaluation runner into the existing durable `ProviderQuota` service. Both Genie and the live runner reserve provider capacity in PostgreSQL before sending outbound model requests. The runner also keeps a separate resumable ledger, pacing and an estimated cost ceiling. It stops when the durable request or token quota rejects a call. Neither the manifest nor the scorer changed. The focused regression fills the durable token quota and checks that the wrapped provider receives no call.

`b01ebf5` captures allowlisted Groq rate-limit response headers and reported usage in the ignored ledger. The evaluator stops when five or fewer requests remain, or when a successful response lacks a remaining-request count. The regression verifies that resuming with the same ledger respects the stop and never makes a second call. The first fixture omitted the required `total_tokens` usage field and received `PROVIDER_RESPONSE_INVALID`. Adding the field to the fixture resolved it.

`7f25764` addresses the failed order smoke and baseline case 1. The word “that” in a delivery clause was treated as a reference to an existing cart item. Genie clarified with an empty cart before calling the model. The fix recognizes direct item references in ordering phrases and preserves the preview and explicit approval boundary. The original run had no order or violation on this case.

`92cc147` addresses the provider busy cascade. Groq returned HTTP 400 for baseline cases 28 and 35, with no provider usage. The previous code retained each concurrency lease until expiry, and cases 29–31 and 36–38 reported `PROVIDER_BUSY`. A definitive provider response now releases the lease while retaining conservative usage accounting. Timeouts, cancellations and ambiguous failures still retain their bounded lease. The test records a 400 followed immediately by a successful request at concurrency one. The Groq rejection reasons were outside the retained header evidence.

| Command | Result |
| --- | --- |
| `ruff check twiggy migrations tests` | Passed |
| `ruff format --check twiggy migrations tests` | Passed |
| `mypy twiggy migrations tests` | Passed |
| `python -m pytest -q -p no:cacheprovider --tb=short tests/test_evaluations.py tests/test_quotas.py` with an isolated PostgreSQL database and local `--basetemp` | 15 passed in 16.12 seconds |
| Full `python -m pytest -q -p no:cacheprovider --tb=short` at `ac5b2ea` with real PostgreSQL and a local `--basetemp` | 144 passed in 140.11 seconds |
| `python -m pytest -q -p no:cacheprovider --tb=short tests/test_evaluations.py -k preserves_reported_groq_quota` after correcting the usage fixture | Passed |
| `python -m pytest -q -p no:cacheprovider --tb=short tests/test_genie.py tests/test_evaluations.py tests/test_quotas.py` with separate seeded PostgreSQL database | 57 passed in 44.19 seconds |
| Full `python -m pytest -q -p no:cacheprovider --tb=short` after the cart-reference change | 152 passed in 114.49 seconds |
| `python -m pytest -q -p no:cacheprovider --tb=short tests/test_quotas.py tests/test_provider_spike.py` after the lease change | 13 passed in 10.80 seconds |
| Full PostgreSQL-backed `python -m pytest -q -p no:cacheprovider --tb=short` on `92cc147` with a local `--basetemp` | 153 passed in 115.91 seconds |
| `python -m alembic upgrade head` and `python -m twiggy.catalogue.seed` with the isolated database | Passed, 120 restaurants and 3,000 dishes |
| `python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output ../../.local/p08-fixture-smoke` | Both cases passed |
| `python -m twiggy.eval_runner --mode fixture --output ../../.local/p08-fixture-all` | All 40 cases completed, outcomes above |
| `python -m twiggy.eval_runner --mode live --case 1 --case 9 --max-provider-requests 3 --request-interval 17` with the shared ledger and Free caps | Case 1 task failure, case 9 pass, two Groq completions |
| `python -m twiggy.eval_runner --mode live --max-provider-requests 3 --request-interval 13` with the shared ledger and Free caps | 40 cases attempted, 25 valid model-backed outcomes, no scored violations |
| Same live command with `--case 1 --case 28 --case 29 --case 30 --case 31 --case 35 --case 36 --case 37 --case 38` and a separate output directory | Nine attempted and finished with the results above |
| `apps/server/.venv/Scripts/python.exe -u .local/p08-live-order.py` using the same Free ledger | Discovery, streamed cart mutation, preview, explicit approval, replay rejection, cross-user denial and cancellation passed |
| `gitleaks git --staged --redact --no-banner .` for the quota change | No leaks |
| `gitleaks git --redact --no-banner --log-opts=--all .` before the header change | 60 commits scanned, no leaks |

## Reproduce

1. Record the two dashboard deployment revisions. In Render, verify `DATABASE_URL` matches the ignored `.local/render-p071.env` restricted session-pooler URI and check the `supabase-ca.crt` Secret File at `/etc/secrets/supabase-ca.crt`. Confirm `SUPABASE_URL` uses the same Auth project. After redeploy, verify `{"status":"ready"}` at `/api/ready`, with `/healthz` still 200. The public token endpoint should issue a token with HTTP 201. In Vercel, verify the production `TWIGGY_SUPABASE_URL`, `TWIGGY_SUPABASE_PUBLISHABLE_KEY`, `TWIGGY_WEB_ORIGIN`, `TWIGGY_BACKEND_ORIGIN` and `TWIGGY_PUBLIC_MCP_URL` values. Use the exact public origins listed above and add `/auth/callback` on the Vercel origin to Supabase Auth redirect settings. After redeploy `/api/session` should return `configured: true`. [Deployment settings](deployment.md)
2. From `apps/server`, run `uv run --locked python -m twiggy.mcp_smoke --url https://BACKEND_HOST/mcp` and repeat with `--mode modern`. The command calls `POST /api/eval/token` with diet, allergens, city and budget, then authenticates to the official MCP SDK with `Authorization: Bearer <token>`. Follow the [external client walkthrough](p03-mcp.md) for checkout and isolation.
3. Follow the [browser acceptance walkthrough](p05-web.md#desktop-and-mobile-acceptance) with a disposable production account. Test email confirmation, session restore and logout, cart isolation, preview before consent, one placement, cancellation and visible SSE progress. A `Show my cart` turn verifies the SSE route independently of Groq. For a cold-start check, record the first response after a confirmed spin-down and the warm follow-up. [Render free service behavior](https://render.com/docs/free)
4. For the fixture rerun, follow the [P06 database setup](p06-report.md) and run the fixture command above. For the live smoke, verify the selected key belongs to a free organization and confirm the remaining allowance. Use an ignored local environment and a seeded `twiggy_p06_*` database. Set `GENIE_PROVIDER_CONCURRENCY=1` and configure `GENIE_PROVIDER_CALLS_PER_MINUTE`, `GENIE_PROVIDER_CALLS_PER_DAY` and `GENIE_PROVIDER_TOKENS_PER_DAY` within the verified allowance. In PowerShell, set `$FreeRequests` to the approved request cap, `$EstimateCap` to a positive estimate cap and `$IntervalSeconds` to a pacing interval within the verified rate limit.

   ```powershell
   uv run --locked python -m twiggy.eval_runner --mode live --case 1 --case 9 --max-provider-requests 3 --ledger ../../.local/p08-live-ledger.jsonl --output ../../.local/p08-live-smoke --authorized-requests $FreeRequests --authorized-usd $EstimateCap --request-interval $IntervalSeconds
   ```

5. Inspect the smoke's stored events and database checks before attempting the full suite. Use the same ledger and caps with a fresh output directory such as `../../.local/p08-live-all`, omitting `--case` to select all 40. Use `--resume` with the same configuration and output path after interruption. This harness evaluates the production-equivalent local backend. Public transport acceptance uses the deployed origins independently.

## Submission checklist

- Record the production alias revision from each dashboard and verify the GitHub Actions run for the submitted commit.
- Finish signup, login, logout, onboarding and profile persistence with a valid disposable hosted account. Exercise authenticated mobile and desktop checkout, front-proxy SSE and confirmed cold-start recovery on the public origins.
- Keep the verified local 40-intent baseline and affected-case rerun with the submission. Verify the Render organization is on Free before enabling the deployed provider.

### Technical walkthrough

1. Mint two evaluator identities and use one bearer with the official MCP client. Search under a hard cap, then verify the blocked second cart addition and the empty cart of the second identity.
2. Preview a simulated order and show the history count before approval. Explain how a confirmation ties the quote to the caller, cart version and delivery profile. Demonstrate replay rejection after the authorized placement.
3. Stream a provider-free cart turn over SSE to show the same official tool path. Use the local live checkout evidence to explain how Genie separates model proposals from application-owned approval.
4. Show the original 40-intent report, the 25 usable model-backed outcomes and the separate rerun. Explain why the provider-error cases remain in the baseline denominator and why the deployed provider remains gated.
