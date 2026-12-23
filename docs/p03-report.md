# P03 commerce MCP phase report

**PASS for the local P03 implementation gates.** The final serial run passed all 93 backend tests on PostgreSQL 18.4. Official Python and TypeScript clients each completed ordering over loopback HTTP. Public-origin verification remains open.

## Baseline and scope

The checkout started clean on `main` at `409a5e9`. It contained 23 commits reachable from HEAD, and the cached `origin/main` pointed to the same commit. The P02 report described 22 scanned commits and an earlier cached upstream position. No push or public deployment was performed during P03. The private challenge brief and original archive were unavailable. The implemented tool names and evaluator request follow the repository contract and Abhi's P03 instructions.

P03 delivers the authenticated /mcp transport, all eight mandatory tools, four explicit cart edits, and a copyable SDK client. The dataset, web shell, existing migrations, and dependency locks are unchanged. [Manual acceptance and external verification](p03-mcp.md)

## Architecture and authorization

- **Transport.** FastAPI serves exact `/mcp` using the official Python MCP SDK 2.4.1 low-level server. It owns the session manager in the app lifespan. The SDK handles JSON-RPC, discovery and negotiation. The stateless setting requires no process affinity or durable session identity. Legacy short calls return SSE on POST. The newer protocol's short calls return JSON on the same endpoint. The SDK's Host/Origin policy and a 64 KiB request body cap apply. [SDK release and transport documentation](https://github.com/modelcontextprotocol/python-sdk/releases) · [Stateless SDK example](https://github.com/modelcontextprotocol/python-sdk/tree/main/examples/stories/stateless_legacy)
- **Identity.** Shared verification handles evaluator tokens, Supabase access JWTs, and human-managed opaque MCP tokens. Each HTTP method verifies its bearer before invoking SDK handlers. A request-local context carries the immutable principal into tool execution. Tools never accept caller-supplied ownership. Human token management uses `POST /api/mcp/tokens` and `DELETE /api/mcp/tokens/{id}` with the signed provider bearer. The derived 30-day token can only invoke MCP as that human. PostgreSQL stores the hash, scope, owner, expiry, and revocation state.
- **Tools.** Required `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`. Extensions are `update_cart_item`, `remove_from_cart`, `replace_cart_item`, and `clear_cart`. The SDK publishes typed input and output schemas. Each known tool returns matching structured and JSON text content, with stable errors marked `isError`. Unknown tools fail at the protocol boundary. Catalogue projections retain original IDs and omit all raw restaurant descriptions. [Full argument and result schemas](mcp-contract.md)
- **Checkout.** The ordinary MCP placement invocation is protocol authorization for the exact owned MCP preview. REST continues to require its own direct approval endpoint. The two interfaces use different prefixes included in the persisted credential digest. A budget overage needs explicit acknowledgment. Above ₹2,000, the initial eligible call records the challenge without placing an order. The second explicit approval completes the order in the same transaction that rechecks policy, consumes the quote, saves the snapshots and initial event, and resets the cart. Row locks and the unique order-per-confirmation key prevent duplicates. Tracking and cancellation keep P02 ownership and lifecycle rules. [Approval protocol](mcp-contract.md#place_order)

## Evidence

- The real client minted evaluator credentials through REST, discovered 12 tools, searched, retrieved a menu, added and viewed a cart, previewed, placed, tracked, and cancelled over loopback HTTP. It exercised both wire protocol versions. Cross-user cart, confirmation and order calls were checked using distinct connections, including concurrent reads.
- Adversarial tests exercised malformed protocol/body/arguments, missing and revoked credentials, integration token scope, diet/Jain/eggetarian/allergen, cross-city, closed restaurant, mixed-cart, quantity, total and ETA restrictions, stale cart and profile, expiry, replay, missing budget and high-value approvals, same-confirmation races, cancellation boundaries, and all eight injected descriptions. Rejected writes were checked against stored state. The expected high-value challenge only updates the bound confirmation. A real SDK client timeout and an injected storage exception exercise connection recovery and diagnostic redaction.
- An independent run of the CLI with production settings and the PostgreSQL clock returned health/readiness 200 and missing bearer 401. It reported 12 tools on `2025-11-25` with SSE and on `2026-07-28` with JSON. A scripted CLI interaction placed and cancelled one simulated order.
- The official TypeScript MCP SDK 1.32.1 independently minted an evaluator, discovered 12 tools, exercised legacy SSE, and completed search, menu, cart, preview, placement, tracking, and cancellation over loopback. It was installed offline into an ignored scratch directory, with no application dependency changes. [Official TypeScript client documentation](https://github.com/modelcontextprotocol/typescript-sdk/blob/main/docs/clients/connect.md)

| Command or check | Outcome |
|---|---|
| `uv sync --offline --locked --check` | Verified the existing locked environment, with 52 installed packages and no changes required. |
| `uv run --offline --locked --no-sync ruff check twiggy migrations tests` | Passed. |
| `uv run --offline --locked --no-sync ruff format --check twiggy migrations tests` | All 42 files were formatted. |
| `uv run --offline --locked --no-sync mypy twiggy migrations tests` | No issues in 42 source files. |
| `alembic upgrade head`, `downgrade base`, `upgrade head`, `current`, `check` via the same locked `uv run` prefix | Native PostgreSQL 18.4 migration round trip passed. Head remained `0003_p02_orders` and schema drift check found no new operations. |
| `python -m twiggy.catalogue.seed` twice via the same locked `uv run` prefix | Imported 120 restaurants and 3,000 dishes. The rerun reported the same counts and `new_import=false`. |
| `python scripts/audit_dataset.py` and `python -m unittest discover -s scripts/tests -v` | The source retained CSV parity, 120 restaurants, 3,000 dishes, 40 intents, and eight untrusted descriptions. All five audit tests passed. The archive checksum was skipped because the ZIP was unavailable. |
| `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd test`, `npm.cmd run build` | Lint, Next.js type generation, TypeScript checks, all three web tests, and the optimized production build passed. |
| `python -m twiggy.mcp_smoke`, with `--mode modern` and `--order` in separate executions against a local Uvicorn server | Legacy SSE, newer JSON, and an interactive simulated placement and cancellation all succeeded. |
| `npm.cmd install --offline --ignore-scripts --no-audit --no-fund --prefix .local/p03-js-client '@modelcontextprotocol/sdk@1.32.1'` followed by the independent loopback Node probe | The TypeScript client completed all eight required calls. |
| `uv run --offline --locked --no-sync pytest -q --tb=short --basetemp $verifyTemp` | **93 passed in 189.33s** with one local pytest cache warning and zero skips. This rerun used the corrected Host and workspace-local temporary directory. |
| `uv run --offline --locked --no-sync pytest -q --tb=short -p no:cacheprovider --basetemp $verifyTemp` | Final serial run on the committed suite passed **93 tests in 230.15s**, with zero failures, skips, or warnings. Includes eight P03 tests and 85 retained P00–P02 tests. P03 replaces the historical development hello transport test. |
| `SHOW statement_timeout` and `SELECT pg_sleep(3)` through the application database engine | PostgreSQL reported `2s` and cancelled the long query with SQLSTATE `57014`. |
| `gitleaks git --redact --no-banner --log-opts=--all .` and `gitleaks dir --redact --no-banner docs` | No leaks at preflight or in the retained reports. The simulated database-error test also confirmed that credential-like diagnostics and bearer values were absent from the tool result and logs. |

## Failures and fixes

- The first transport suite returned two passes and one failure because its newer-protocol assertion expected SSE for a short call. The installed SDK returns JSON unless it commits a stream. The assertions now check the actual protocol response for each mode.
- Static checks caught initial imports, generic menu typing, and test typing errors. The SDK exception import and typed projections were corrected. The test helper accepts read-only mapping inputs and the settings fixture suppresses only the typing limitation on the real Pydantic `_env_file` argument.
- PowerShell selected a disabled `npm.ps1` shim on the first web attempt. Using `npm.cmd` ran the unchanged web checks and production build successfully.
- Fresh offline `uv sync` initially could not read the user's cache. With cache access, the cache lacked the pinned mypy wheel. The existing isolated P02 environment verified against the unchanged lockfile with `uv sync --offline --locked --check` and ran P03 against a fresh PostgreSQL database.
- The first full suite finished with **90 passed, two failures, and one setup error**. Starlette's default `testserver` Host was correctly denied, so the liveness test now makes its request to an allowed loopback Host. Pytest could not read its default Windows temporary directory, so the final run uses an ignored workspace-local base directory. A 0.5-second read timeout could expire before database dispatch under load. The timeout test holds an entered worker operation explicitly and waits for the SDK's five-second timeout. The production allowlist, transaction behavior, and statement timeout stayed in force.
- A later full run reported **91 passed and two failed in 15,280.83 seconds**. Both failures were PostgreSQL connect timeouts in preexisting order snapshot and cancellation tests. The database responded to readiness and the statement-timeout probe, and the suite was rerun serially with the original app database timeouts.

## Local commits

| Commit | Subject |
|---|---|
| `eeb24f6` | feat(checkout): isolate MCP consent and reuse atomic order placement |
| `9218247` | feat(mcp-auth): enforce scoped identity and integration token management |
| `4197765` | feat(mcp): replace development spike with production streamable HTTP transport |
| `7e91380` | test(mcp): verify evaluator workflows and adversarial transport security |

The final documentation commit contains this report, the walkthrough, deployment checks, and the public tool contract.

## Remaining verification

Hosted Supabase login, live LLM provider tool calling, public-origin MCP and SSE, GitHub-hosted CI, the original ZIP checksum, dataset redistribution permission, and Abhi's manual acceptance remain open. MCP Inspector and VS Code were not run. Proxy buffering, forwarded bearer headers, HTTPS, restart and cold-start timing, availability through January 31, and managed PostgreSQL and free-tier limits require deployment verification. [External verification commands and hosting review](p03-mcp.md#public-verification-after-approval)

P04 would add a bounded Genie loop using this MCP transport, application-owned conversation state, direct human approval for the exact displayed quote, separate high-value consent, prompt-injection handling, and streamed client events. This phase stops before that work.
