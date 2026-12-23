# P04 Genie orchestration report

**Overall PASS. Local implementation and the live synthetic provider gate both passed.** The final serial PostgreSQL run passed 111 tests, including 18 P04 cases and the 93 P00–P03 regressions. Public deployment, live food-intent evaluation, and Abhi's manual acceptance remain open.

## Baseline and scope

The repository started clean on `main` at `c451e14`. The cached `origin/main` pointed to that commit. The private brief and original ZIP were unavailable in the workspace. P04 follows the existing competition contract captured in the repository. The web shell, dataset, external MCP contract, and existing commerce migrations stayed in place. [Genie API and walkthrough](genie-api.md)

## Design

- **Provider.** A single Groq chat-completions adapter submits typed local tools, preserves model tool-call IDs on continuation, and reads usage when supplied. It requests hidden reasoning and never forwards provider diagnostics to API clients. The 20B model is the default, with a configurable 120B fallback on the same adapter. Model requests receive bounded, redacted conversation context and safe results. [Groq tool guidance](https://console.groq.com/docs/tool-use/local-tool-calling) · [Groq model and prices](https://console.groq.com/docs/model/openai/gpt-oss-20b)
- **Persistence.** Migration `0004_p04_genie` adds conversations, turns, messages and tool runs. A partial per-user uniqueness index enforces one active turn across conversations and processes. A conversational version orders the turns. A scoped request ID is unique, and an expired lease is recovered on the next claim. Network awaits occur after database transactions close.
- **MCP.** The official SDK initializes the same HTTP `/mcp` route used by P03 clients. It discovers published schemas and passes a subset appropriate to the current request. A fixed endpoint gets the authenticated caller's bearer. Genie validates proposed names and arguments locally and passes commerce work to MCP. Restaurant descriptions, current checkout credentials, profile addresses, and raw provider responses never reach the model through the commerce results.
- **Consent.** Placement stays out of the provider's tool list. A separate authenticated message or typed action must refer to the current transmitted quote and approval stage. Budget and high-value acknowledgments are independent. Genie records its placement attempt before calling MCP. A lost reply is reconciled using the exact owned confirmation receipt and canonical MCP tracking. MCP remains the authority for expiry, snapshot validation, hard restrictions, and atomic consumption.
- **Streaming and observability.** Authenticated FastAPI SSE emits named events with a turn ID, trace ID and sequence. Tool traces contain fixed names, timing and sanitized outcomes. History persists messages, traces, approval state and measured metrics. Charges are estimates where a documented price applies. The provider does bounded completion requests. The app streams tool progress and validated summaries, cards, and state updates as they become available. [Event inventory](genie-api.md#sse-events)

## Live provider verification

Abhi authorized the two synthetic Groq requests. The command `& .venv/Scripts/python.exe -m twiggy.genie_provider --authorize-request-charge` succeeded against `openai/gpt-oss-20b`. The model selected `record_sample`, supplied valid typed arguments, accepted the tool result under its original tool-call ID, and included the receipt in its final response. There was no user or catalogue data in the probe.

| Measured | Result |
|---|---|
| Requests and tool calls | Two provider requests and one synthetic tool selection |
| First request | 161 input + 35 output = 196 tokens |
| Continuation | 134 input + 9 output = 143 tokens |
| Total reported tokens | 339 |
| End-to-end probe latency | 1,227 ms |
| Estimated uncached cost | US$0.00006599 at published 20B list pricing. Actual billing was not measured. |

The application behavior suite uses a deterministic provider fixture and real PostgreSQL, Uvicorn, and MCP HTTP connections. It does not establish model behavior on live commerce prompts or the 40 supplied intents.

## Independent Genie smoke

The standalone `python -m twiggy.genie_smoke --allow-provider-use --url <loopback-origin> --message "Find Jain dinner under 500 without gluten and no peanuts"` ran against an independent local Uvicorn app with an injected scripted provider. Six returned cards met the documented catalogue checks for Jain compatibility, the ₹500 cap, and the listed gluten and peanut exclusions. The app performed two actual MCP calls. The measured first meaningful event was 1,822 ms and the persisted turn duration was 1,925 ms. The fixture returned 64 input and 16 output tokens across two provider-shaped requests. Those numbers reflect fixture metadata. This run incurred no provider cost.

During both provider waits, a separate PostgreSQL 18.4 connection read `pg_stat_activity` and found zero sessions idle in transaction in the test database. The engine reported `NullPool`. A separate authenticated user was also able to read a cart while the first user's provider was pending in the HTTP suite. These checks address connection lifetime and responsiveness under the tested concurrency.

## Verification

| Command or check | Observed result |
|---|---|
| `uv sync --offline --locked --check` | Existing isolated environment matched the lockfile. Checked 52 installed packages, with no changes. |
| `uv run --offline --locked --no-sync ruff check twiggy migrations tests` and `ruff format --check twiggy migrations tests` via the same prefix | Passed. All 52 tracked Python source and test files were formatted. |
| `uv run --offline --locked --no-sync mypy twiggy migrations tests` | No issues in 52 sources. |
| `alembic upgrade head`, `downgrade 0003_p02_orders`, `upgrade head`, `downgrade base`, `upgrade head`, `current`, `check` via the same locked prefix | Round trips succeeded on the disposable PostgreSQL database. Head is `0004_p04_genie`, and Alembic reported no schema drift. |
| `python -m twiggy.catalogue.seed` twice via the same locked prefix | Imported 120 restaurants and 3,000 dishes. Second run reported `new_import=false`, with unchanged counts. |
| `python scripts/audit_dataset.py`, `python -m unittest discover -s scripts/tests -v` | Source audit passed with CSV parity, six cities, 40 intents and eight untrusted descriptions. All five audit tests passed. No original ZIP was supplied. |
| `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd run test`, `npm.cmd run build` | All passed. Three frontend tests passed and Next.js completed the production build. |
| `& .venv/Scripts/pytest.exe -q --tb=short -p no:cacheprovider tests/test_genie.py` | First targeted runs passed 13 cases in 55.64s and 15 cases in 99.06s as coverage grew. |
| `uv run --offline --locked --no-sync pytest -q --tb=short -p no:cacheprovider --basetemp $verifyTemp` | First full run exercised all 111 cases. It reported 110 passes and one loopback HTTP timeout in an existing P03 test. |
| `& .venv/Scripts/pytest.exe -q --tb=short -p no:cacheprovider tests/test_mcp.py::test_client_timeout_and_redacted_database_error` | The isolated rerun passed in 7.86s. |
| `uv run --offline --locked --no-sync pytest -q --tb=short -p no:cacheprovider --basetemp $verifyTemp` with a fresh workspace-local base directory | Final serial run passed **111 tests in 287.65s**, with zero failures or skips. No PostgreSQL connection timeout occurred. |
| `gitleaks git --staged --redact --no-banner .` and `gitleaks dir --redact --no-banner docs` | Staged implementation and retained reports passed secret scanning. `git check-ignore .env` confirmed the credential file was ignored. |

## Failures and fixes

- Initial Alembic autogeneration produced duplicate names for two compound constraints, and the local migration template omitted imports. The revision explicitly names the sequence unique constraint and imports SQLAlchemy and Alembic. Migration and drift checks passed.
- Initial static checks found missing type-visible settings defaults, an overly narrow provider protocol attribute, and two test-helper typing issues. Keyword defaults, a read-only protocol property, and typed test helpers resolved them.
- The first full regression run finished with 110 passes and one failure in 500.52 seconds. An existing P03 timeout test hit an HTTP read timeout while minting its evaluator token, before the intended MCP timeout probe. The test runner session was interrupted around that point. The failure did not report a PostgreSQL connect or statement timeout. The test was repeated in isolation before another serial run. Application timeouts and assertions stayed in force.

## Local commits

| Commit | Subject |
|---|---|
| `3f1921e` | feat(llm): implement typed provider adapter and tool-calling verification |
| `601b9e1` | feat(conversations): add persistent user-scoped Genie conversation state |
| `03cf94f` | feat(agent-mcp): connect Genie to the official commerce MCP client |
| `dcc6c94` | feat(agent): expose bounded Genie turns with approval gates and SSE |
| `2d4a4fc` | test(agent): verify multi-turn orchestration, approval safety and streaming |

The final documentation commit contains the report, API walkthrough, and AI usage log.

## Open checks and P05

Hosted Supabase login, public-origin MCP and Genie SSE, GitHub-hosted CI, original ZIP checksum, redistribution permission, and Abhi's manual acceptance remain open. P03's intermittent PostgreSQL connection timeouts are a deployment/load risk. P04 uses the original connect and statement timeouts and performs short, separate database transactions around network calls. Before public deployment, verify ingress and connection limits, request quotas, and the provider account budget for evaluator access. The model-independent approval gate limits effects in the tested cases. The full live competition prompts and public reverse-proxy verification remain future checks.

P05 can integrate the existing web shell with authenticated conversation history, streamed progress, recommendation and cart cards, and stage-specific explicit approval controls. It should recover after disconnects by reading history and current commerce state.
