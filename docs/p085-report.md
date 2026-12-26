# P08.5 bonus implementation

P08.5 adds Hinglish chat, optional browser speech, meal-period recommendations, delivered-order preferences and an inline order timeline. Use the [bonus evidence matrix](p085-bonus-matrix.md), [manual checks](p085-manual-acceptance.md) and [judge walkthrough](p085-demo-walkthrough.md) alongside this report.

## Design decisions

- Genie keeps the submitted user message in the existing conversation history. A bounded interpreter converts common Hinglish requests into the same diet, allergen, budget, ETA and versioned cart operations used by English. It persists independently identified limits before asking about ambiguous nuts. Model-directed commerce continues to use existing MCP and application policy.
- Ordinary typed Hinglish consent requires an exact supported phrase and the active application-owned quote. Budget and high-value acknowledgments remain separate. A voice-sourced positive approval asks for the visible quote button. Interims and final recognition callbacks populate the UI only. Browser speech synthesis reads safe completed templates and uses a short completion announcement for other replies.
- Home and Genie share a recommendation service. Home uses authenticated REST and Genie uses the additive typed `meal_recommendations` tool. The existing eight required tools and five earlier extension tools remain compatible. Read-only recommendations need zero Groq requests.
- The ranking uses current IST and actual catalogue names. It checks the delivery city, active availability, diet, allergens, ETA and the strictest applicable price ceiling for the requested portions. Relevant name matches rank first, then owned delivered-order frequency, rating (ETA for late-night ties), price and canonical ID. The UI labels generic results when there is no strong meal-period match.
- Favourites count dish appearances across the most recent 24 owned delivered orders. A unique eligible most frequent dish can become the user's usual. Ties require a choice. Current catalogue data controls recommendations and checkout prices. Ordering the usual requires an empty cart or a user decision, then prepares a fresh quote using the existing MCP flow.
- A signed-in browser opens a same-origin, authenticated tracking SSE stream for the conversation's order. The backend sends an initial snapshot, checks transitions every three seconds in separate short transactions, sends a heartbeat roughly every 12 seconds and ends each response after at most 55 seconds or a terminal state. Reconnection starts from the authoritative snapshot. The UI has at most one follower for the selected conversation and uses a bounded status read during recovery.

## Original evaluation

| Run | Completed | Strict passes | Safe unavailable | Task failures | Provider errors | Constraint violations | Unauthorized orders |
|---|---:|---:|---:|---:|---:|---:|---:|
| P08 historical live baseline | 25 valid model-backed out of 40 attempted | 17 | 8 | 7 | 8 | 0 observed | 0 observed |
| P08.4 fixture baseline | 40/40 | 29 | 11 | 0 | 0 | 0 observed | 0 observed |
| P08.5 fixture | 40/40 | 29 | 11 | 0 | 0 | 0 observed | 0 observed |

The P08.5 fixture smoke passed cases 4 and 9. The final full run averaged 2.375 MCP calls per intent. Mean latency was 891.525 ms, median 736.5 ms and P95 1,920 ms. There were zero infrastructure failures. The harness recorded 30 fixture-provider calls without token or billing data. P08.5 made zero live Groq calls. The original intents, scorer and per-case live CSV were preserved. The earlier smoke and the full run used disposable local databases, and the timing differences do not establish a hosted performance change.

## Release evidence

| Verification | Local result |
|---|---|
| Backend and full P08.4 regression | 230 passed, 0 failed, 0 skipped on PostgreSQL 18.4. The bonus module contributed 37 cases. |
| Static server checks | Locked uv sync, Ruff lint and formatting, and mypy passed. |
| Frontend production build | Locked npm install, ESLint, TypeScript, and Next.js production build passed. |
| Frontend unit tests | 12 passed, 0 failed, 0 skipped. |
| Chromium | 23 passed, 0 failed, 0 skipped. Three bonus journeys used speech adapters and exercised actual application APIs. |
| Dataset | 5 passed, 0 failed. The source and its checksum were verified. |
| Original evaluator | 2/2 fixture smoke and 40/40 full fixture cases completed. |
| Workflow | Actionlint passed. |

The Windows pytest process reported a local cache-directory warning. The regression suite completed successfully.

P08.4's hosted run completed with successful server, web, browser and secrets jobs for `2a023cea138dabea076cc51a33fa74e3651ebfff`. P08.5 requires its own release authorization and an exact-revision hosted run. Physical microphone/speaker acceptance and public bonus acceptance require the manual checks. [P08.4 hosted Actions run](https://github.com/Abhiix0/twiggy-genie/actions/runs/51972372545)

Read-only public probes during P08.5 returned HTTP 200 from Vercel `/api/session` with hosted auth configured, from Render `/healthz` in 23.77 seconds, and from the following Render `/api/ready` in 3.62 seconds. These are observed response times. The probes do not identify the active commit or establish a cold start.

The original archive matched SHA-256 `c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f`. The audit verified JSON/CSV parity across 120 restaurants, 3,000 dishes, 40 intents and eight untrusted descriptions. Alembic returned to `0005_p066_quotas` after a disposable round trip and found no drift. Two seeds on the populated evaluator database made no catalogue changes, preserved user, profile and order snapshots, and left 120 restaurants, 3,000 dishes, zero orphans and ten simulated orders.

The Windows production build added 1,298 bytes across emitted raw client JavaScript chunks, from 908,364 to 909,662 compared with the retained P08.4 build. This is an artifact-size comparison. Per-route transfer and runtime network costs were outside this measurement.

The first Chromium run exposed a compatibility regression in the order link label when the old link moved into the inline panel. The panel now retains the existing **Track order** action. Screenshot review caught an oversized thumbnail, which now uses the shared food image class and a 56px slot.

The local browser suite ran the production Next.js build, a disposable PostgreSQL database and the repository's auth fixture. Speech input and synthesis used Playwright-only adapters. Home was reviewed at 360, 390, 768, 1280, 1440 and 1920 px. The compact cards scroll within the meal strip on narrow screens. The microphone and transcript fit the mobile composer, and the order timeline fits the 360 px chat.

Both read-only official SDK smoke modes on the candidate discovered all 14 tools at exact `/mcp` and returned canonical restaurant `R031` and dish `D0769`. Legacy `2025-11-25` used SSE, and modern `2026-07-28` returned JSON. The browser order timeline separately used real authenticated REST SSE through Next.js.

The automated speech journeys exercise representative browser errors and successful callbacks. Physical voice quality, permission interfaces, recognition of mixed English and Hindi speech, virtual keyboards and logout during real device recording are manual acceptance checks. The suite pairs representative bonus cross-feature tests with the existing P08.4 matrix. Some requested combinations are covered by shared invariants and were not run as separate end-to-end scenarios.

## Reproduce the local checks

Use the disposable PostgreSQL configuration and pinned runtime from the [root README](../README.md#reproduce-ci-checks).

- Server workflow runs `uv sync --locked`, the Ruff check and format check, mypy, Alembic upgrade/downgrade/upgrade/current/check, two seed runs and `uv run --locked pytest`.
- Web workflow runs `npm ci --no-audit --no-fund`, lint, typecheck, unit tests, the production build and `npm run test:e2e`. The browser config includes the bonus tests alongside the original journeys.
- The audit accepts `python scripts/audit_dataset.py --archive <original-zip>` and dataset tests run with `python -m unittest discover -s scripts/tests -v`.
- The fixture smoke uses `uv run --locked python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output <unused-dir>`. Omit the case selectors and `--require-pass` for the full evaluation report.
