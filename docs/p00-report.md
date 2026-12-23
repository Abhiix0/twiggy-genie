# P00 foundation and risk spike

**PARTIAL.** The local foundation, source audit, PostgreSQL migration and real MCP transport are functional. Live provider behavior, public-origin streaming and Abhi’s manual acceptance remain open. The original ZIP and private challenge terms were unavailable.

## Delivered

| Area | Files and decisions |
|---|---|
| Dataset | `scripts/audit_dataset.py`, regression tests, source checkout attributes and private-source ignore rules. Original tracked dataset, planning docs and assets are intact. |
| Server | `apps/server/`, `compose.yaml` and `.env.example`. FastAPI 0.168.4, Python 3.14.2, Uvicorn 0.58.0, PostgreSQL 18.4, SQLAlchemy 2.1.10, Psycopg 3.3.10 and Alembic 1.20.1. Readiness requires connectivity and baseline revision. |
| Development transport | Official MCP Python SDK 2.4.1, exact `/mcp`, parent lifespan, no slash redirect, stateless SSE response, a typed `hello` and temporary per-request bearer auth. Default config keeps the route disabled. The decision record describes the P03 replacement. |
| Provider risk spike | Optional Groq probe validates one synthetic typed tool call and captures actual usage if run. HTTP fixture tests exercise argument validation, usage capture and timeout. |
| Web | `apps/web/` and `.node-version`. Next.js 16.5.3, React 19.3.1, TypeScript 6.0.3, ESLint 10.17.0 and Node 24.13.0. The theme and route shell use the approved references. Home reads FastAPI liveness server-side. |
| Checks and setup | `.github/workflows/p00.yml`, `README.md`, `ARCHITECTURE.md`, `docs/p00-decisions.md`. Locked npm/uv installs, backend and web checks, isolated PostgreSQL, source audit and Gitleaks. |

The liveness request is the web shell’s only API dependency. FastAPI uses an independent synchronous readiness query in its worker pool. PostgreSQL is the integration target for the transactional schema and concurrency behavior planned for P01 onward. The external MCP wire behavior comes from the official SDK. The P00 bearer guard protects transport access without creating user principals.

## Source and external risks

- The extract contained 120 restaurants, 3,000 dishes and 40 intents. All IDs were unique, every dish referenced an existing restaurant, each restaurant had 25 dishes, and each of Bengaluru, Chennai, Delhi, Hyderabad, Mumbai and Pune had 20 restaurants and 500 dishes. JSON/CSV parity passed. There are 111 open records and spice levels 0 through 5. The source README’s 1–5 range omits observed zeroes.
- The audit located eight known untrusted descriptions at R007, R023, R041, R058, R077, R096, R111 and R118. Intent 5 requests paneer biryani in Pune, where both the cuisine and dish name are absent. Intent 6 names Spice House 7, which is absent. R007 is Dosa Junction 7. These are catalogue findings and no competition intents were run end to end.
- The audit emits SHA-256 for each file. The documented ZIP hash is `c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f`. ZIP identity was skipped because only the extract was available. Redistribution permission still needs the private brief or organizer confirmation.
- Public GitHub metadata verified that the existing repo was created on 23 December after the 21 December unlock and is already public. I used the existing clean `main` for local commits. The public rules say **26 December at 11:59 PM**, while the roadmap says 27 December. The rules say the live link must remain up through **31 January**. Confirm the portal’s dates and terms. [AccioJob Round 2 rules](https://acciojob.com/aiopen/rules)
- Groq tool support, token fields and published limits were reviewed. Live invocation was skipped with exit 2 because `GROQ_API_KEY` was absent. No provider usage or cost was measured. Render, Vercel and Supabase were reviewed from official documentation. Public-origin cold/warm timing, Authorization headers, SSE buffering and managed DB connectivity remain unverified. The decision record gives test steps and fallbacks. [Groq tool calling](https://console.groq.com/docs/tool-use/local-tool-calling) · [Render free services](https://render.com/docs/free) · [Supabase pricing](https://supabase.com/pricing)

## Commands and results

Tests ran on Windows against an isolated native PostgreSQL 18.4 instance. The backend and data were checked from a clean Git archive with a fresh virtual environment and database. The web was checked in a separate clean directory with the final manifest and lockfile.

| Command or check | Result |
|---|---|
| `uv sync --offline --locked` | PASS. Installed 52 backend packages into the clean environment from the cache and lockfile. |
| `uv run --offline --locked ruff check twiggy migrations tests` | PASS. All checks passed. |
| `uv run --offline --locked ruff format --check twiggy migrations tests` | PASS. All 13 source files formatted. |
| `uv run --offline --locked mypy twiggy migrations tests` | PASS. No issues in 13 source files. |
| `psql -h 127.0.0.1 -p 55432 -U twiggy -d twiggy_p00 -Atc 'SELECT current_database(), version()'` | PASS. PostgreSQL 18.4 and the isolated `twiggy_p00` database. |
| `uv run --offline --locked alembic upgrade head`, `downgrade base`, `upgrade head`, `current` | PASS. Fresh database completed the round trip and reported `0001_p00_baseline (head)`. A separate check returned readiness 503 after downgrade and 200 after upgrade. |
| `uv run --offline --locked pytest` with `P00_TEST_DATABASE_URL` | PASS. 8 passed, zero skipped. Includes the real PostgreSQL readiness check, real loopback MCP, and three mock-HTTP provider tests. |
| `python scripts/audit_dataset.py` and `python -m unittest discover -s scripts/tests -v` | PASS. Extract findings reproduced and 5 tests passed. ZIP verification skipped. |
| `docker compose config --quiet` using generated local password | PASS for Compose configuration. Docker daemon unavailable, so database integration used the separate native cluster. |
| `python -m uvicorn twiggy.main:create_app --factory` followed by HTTP smoke and `python -m twiggy.mcp_smoke --delay 2` | PASS. Liveness and readiness 200. Missing MCP bearer 401. The SDK observed `initialize`, `tools/list` and `tools/call` on protocol `2025-11-25`. SSE progress arrived at 0.012s and the result at 2.31s. The transport test also checked invalid bearer, invalid Host/Origin and 404 on path variants. |
| `npm ci --prefer-offline --no-audit --no-fund` | PASS. Installed 146 packages from the final web lockfile into the clean directory. |
| `npm run lint` and `npm run typecheck` | PASS. ESLint 10, Next route type generation and TypeScript all exited 0. |
| `npm test` | PASS. 3 passed, zero skipped. |
| `npm run build` | PASS. Optimized Next.js production build completed. |
| `python -m uvicorn twiggy.main:create_app --factory --host 127.0.0.1 --port 18080` and `npm run start -- --port 18081` | PASS. The production server returned 200 on all 10 shell routes. Home rendered the live FastAPI liveness result. Backend health and real PostgreSQL readiness both returned 200. |
| `gitleaks git --redact --no-banner --log-opts=--all .` and `gitleaks dir --redact --no-banner` on the clean implementation archive | PASS. No leaks detected by Gitleaks 8.30.1. Staged backend and web changes also passed a redacted scan. |
| `python -m twiggy.provider_spike` | SKIPPED with exit 2. No Groq credential. |
| Public-origin smoke, GitHub-hosted workflow and user walkthrough | PENDING. Local checks ran. The public deployment and workflow were not triggered. |

Earlier checks found recoverable issues. Initial direct registry access and Git index writes were restricted in the sandbox. The authorized retries resolved dependency resolution and local commits. Default native PostgreSQL initialization failed under the sandbox token and with a missing password file. The retry used an isolated cluster with a generated password. Early Ruff and mypy runs found formatting issues and six API/type mismatches, which were corrected. Alembic initially could not import `twiggy` from the Windows console script until its path separator was configured. The first post-migration full suite reported **7 passed and 1 failed** because Psycopg async cannot use Windows’ Proactor event loop. Switching readiness to a synchronous connection resolved it. An early HTTP smoke started Next before the clean build existed. The next combined attempt timed out before Uvicorn logged startup. Independent terminal startup with the completed build passed all HTTP checks.

## Local commits

- `dcd5944` audits the supplied dataset and adds regression tests.
- `51e4ded` adds the FastAPI, migration, MCP and provider foundations.
- `efdaf4c` adds the locked web shell.
- The documentation and CI commit contains this report.

## Manual acceptance

Follow the [README walkthrough](../README.md#acceptance-walkthrough). Verify liveness and readiness, Home’s live backend status and routes, the dataset counts and anomalies, and exact `/mcp` with the SDK smoke command and its early progress event. Confirm the portal terms and decide whether to authorize a staging check and provide a free-only provider credential through local environment configuration.

If P00 is accepted, the proposed P01 scope is PostgreSQL commerce and identity migrations, transactional catalogue import with original IDs, profile and eval principals, catalogue/ETA reads, and safety-checked cart operations. P00 stopped before that scope. Deployment and remote CI require a separately authorized change. The P00 hello and shared development token are temporary.
