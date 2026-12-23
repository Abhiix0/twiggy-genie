# P02 checkout and order lifecycle report

## Delivery

**PASS for the local P02 acceptance gates.** Native PostgreSQL tests and a separate live HTTP smoke verified checkout authorization, single-order placement, rollback, ownership and simulator recovery. The external checks and Abhi’s manual acceptance remain open.

The initial checkout was clean at `3ce18ee` on `main`. P02 implements quote generation, direct-client REST consent, atomic placement, order history, tracking and cancellation. The [P02 API guide](p02-api.md) lists the endpoints and contains the two-user walkthrough. The dataset, design assets and web sources were preserved. The private challenge brief and original archive were unavailable for this checkout.

## Design and transaction boundary

- **Persistence.** Alembic adds `0003_p02_orders` after P01, with `checkout_confirmations`, `orders`, `order_items` and `order_events` in the private schema. Owner-bound composite keys connect the cart, confirmation and order. The order confirmation key is unique. A second unique index restricts the cart to one active preview. PostgreSQL guards stored order headers, line snapshots and event history from updates to historical facts.
- **Quote.** The preview takes the P01 profile/cart locks and a share lock on the relevant catalogue rows. It uses the existing basket assessor and stores the exact item, price, address, ETA and policy snapshot. A random token is returned in the response and only its SHA-256 digest is stored. Checkout uses the default 300-second TTL. A new preview supersedes the old one. Cart and profile versions, active constraints, the current checkout policy and the recomputed quote digest are verified before consent and before placement.
- **Consent and idempotency.** Direct REST records an explicit quote-specific approval. Default-budget overage needs its own acknowledgment. Above 200,000 paise the first call records consent and returns an intermediate state. Only a subsequent explicit approval completes that stage. A hard cap remains a policy failure. A bearer alone cannot prove a person approved the quote. A same-owner replay returns 409 `CONFIRMATION_USED` without returning an order payload. Foreign tokens return the same invalid-confirmation result as unknown tokens.
- **Placement.** The transaction locks the user, profile, cart, selected confirmation, and relevant catalogue rows in that order. It inserts the order, lines and initial event, consumes the confirmation and resets the cart to a new version before commit. FastAPI's function-scoped database dependency commits before sending the response. PostgreSQL row locks serialize competing writes. The unique confirmation key is a second database-level protection against duplicate placement. [PostgreSQL row locks](https://www.postgresql.org/docs/18/explicit-locking.html) · [FastAPI dependency scope](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/)
- **Lifecycle.** Placement persists the deadlines and speed factor. Reads acquire the order lock and append only due transitions, each once. Timestamps use the due instant even when a process resumes late or restarts with a different speed setting. Cancellation takes the same lock and is allowed before the preparation deadline. An already-cancelled order is safe to retry. Rejected cancellations leave the database unchanged. No queue or scheduler is needed.

## Verification

Tests used isolated native PostgreSQL 18.4 and a clean locked backend environment. The unchanged frontend sources match the clean copy used for the web regression.

| Command or check | Evidence |
|---|---|
| `uv sync --offline --locked` | Built a fresh local verification environment and installed 52 locked packages. |
| `uv run --offline --locked ruff check twiggy migrations tests` and `uv run --offline --locked ruff format --check twiggy migrations tests` | Lint passed and all 40 files were formatted. |
| `uv run --offline --locked mypy twiggy migrations tests` | No issues in 40 source files. |
| `uv run --offline --locked alembic upgrade head`, `downgrade base`, `upgrade head`, `check`, `current` | Full round trip passed, no schema drift, and current revision was `0003_p02_orders`. Downgrade to `0002_p01_commerce` and re-upgrade also passed separately. |
| `uv run --offline --locked python -m twiggy.catalogue.seed` (twice) | First run imported 120 restaurants and 3,000 dishes. Second run returned `new_import=false` with the same counts. |
| `uv run --offline --locked pytest -q --tb=short` | **86 passed in 106.09s**, with zero skips. Includes 63 P00/P01 regressions and 23 P02 cases, including live Uvicorn HTTP with two users. |
| Separate loopback Uvicorn HTTP smoke with PostgreSQL's default application clock | Health and readiness 200, stale preview 409, approval 200, placement 201, replay 409, foreign tracking and cancellation 404, owner cancellation 200. Order counts were one for the owner and zero for the other evaluator. |
| `python scripts/audit_dataset.py` and `python -m unittest discover -s scripts/tests -v` | Audit confirmed 120 restaurants, 3,000 dishes, 40 intents, JSON/CSV parity and eight untrusted descriptions. All five audit tests passed. ZIP checksum skipped because the archive was unavailable. |
| `npm run lint`, `npm run typecheck`, `npm test`, `npm run build` | Passed on the unchanged source. Three frontend tests passed and Next.js completed an optimized build. |
| `git diff --cached --check` and `gitleaks git --staged --redact --no-banner .` | Staged implementation changes passed whitespace and secret checks before each local commit. |

The verification suite covers owner boundaries for bearer credentials, quotes and orders, both approval thresholds, rejected policy changes, expiry, supersession, replay and a simultaneous double submission. It snapshots PostgreSQL state before and after rejection, including order headers, lines, events, confirmations and the cart. It checks immutable data after catalogue and profile edits and injects an interruption after database writes to verify rollback. Lifecycle checks cover cancellation at the deadline, repeated polling, concurrent advancement, and recovery in a new app instance.

Initial static checks flagged long SQL migration strings and test typing issues. The first checkout test run finished with **19 passed and 4 failed** because several lifecycle assertions counted the stored order lines instead of the event rows. A failing test also printed a loopback-only test database credential. That role password was rotated and verified, and the database fixture now uses a redacting secret type. A clean migration attempt begun before rotation subsequently received an authentication failure and was rerun with the replacement credential.

## Local commits

| Commit | Subject |
|---|---|
| `7a7184e` | feat(db): add checkout confirmations and order persistence |
| `e7758ce` | feat(checkout): generate validated version-bound order previews |
| `f581d34` | feat(simulator): implement durable order tracking and cancellation |
| `7d1f4e7` | feat(orders): place confirmed orders atomically and prevent duplicates |
| `2eafefb` | feat(api): expose authenticated checkout and order endpoints |
| `a014ce1` | test(orders): verify checkout security and lifecycle races |

The simulator landed before placement because placement uses its scheduling and projection functions. The final documentation commit contains this report and the walkthrough.

## Acceptance and open verification

The [walkthrough](p02-api.md#abhis-walkthrough) gives PowerShell commands and expected results for two users, an invalidated quote, approved placement, duplicate rejection, history isolation, simulated progress, early cancellation and disposable-database cleanup.

P00 and P01 carry-forward remains open for hosted Supabase login, live LLM tool calling, public-origin MCP and SSE, GitHub-hosted CI, the ZIP checksum, redistribution permission and Abhi’s walkthroughs. No P02 deployment or competition eval was performed.

Proposed P03 work is to replace the development hello route with the official commerce MCP tools, authenticate scoped callers on the remote transport, map the MCP approval protocol to the P02 services, and run real-client contract checks. Approval is required before that work starts.
