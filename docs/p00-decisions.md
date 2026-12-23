# P00 decision record

## Submission and source

Unauthenticated GitHub API metadata reported the existing `Abhiix0/twiggy-genie` repository as **public** and created at `2026-12-23T05:23:03Z`. The first local commit is `9a0588d`, dated 23 December at 10:53:51 IST. Both follow the public rules’ 21 December brief unlock. The public rules say submissions close **26 December at 11:59 PM** and the live link must stay up through **31 January**. The roadmap says **27 December** based on prior discussions. Confirm the portal’s deadline and availability window. The private challenge brief and redistribution terms were unavailable. The project documentation records the public-visibility requirement. [AccioJob public rules](https://acciojob.com/aiopen/rules)

The extracted JSON is canonical and already tracked along with both CSVs. The audit checks raw file hashes, original IDs and full parity. Git stores the CSVs with LF while the existing physical copies have CRLF, so raw CSV fingerprints can differ between the extract and the Git snapshot. Archive hashing verifies ZIP identity when available. Confirm dataset rights before any new publication. If rights restrict distribution, resolve the already-public tracked history with Abhi and the organizer.

The mockups include illustrative fees, reviews, availability and order state. The PRD, security doc and MCP contract govern those behaviors. P00 applies the visual direction to navigable placeholders and shows real backend liveness. The proposed commerce contracts remain as documented.

The web lint baseline uses ESLint 10 with the official Next.js rules and TypeScript rules declared directly. The Next.js shared preset's React and accessibility plugins currently require ESLint 9, which reached end of life. Keyboard and mobile review stay in the walkthrough for this shell. [ESLint version support](https://eslint.org/version-support/)

## PostgreSQL and API

Use PostgreSQL 18.4 with Alembic and synchronous SQLAlchemy/Psycopg. FastAPI runs readiness in its worker pool. This avoids Psycopg's Windows Proactor incompatibility without changing the MCP event loop. The P00 revision records migration state. Readiness verifies that state over a fresh connection with connection and statement timeouts. P01 should update readiness for the active migration head and seed state. Use an isolated DB for migration round trips. For managed Supabase, prefer the direct migration connection and check the session pooler for an IPv4-only persistent app host. Verify TLS, startup options, connectivity and quotas against the chosen project. [Supabase connection guidance](https://supabase.com/docs/guides/database/connecting-to-postgres)

## MCP SDK and protocol

The pinned official SDK is `mcp==2.4.1`. The smoke command uses `mode="legacy"` to force `initialize`, then calls `tools/list` and `tools/call`. The FastAPI lifespan owns the manager. The SDK handles protocol negotiation and serialization. An exact Starlette route handles `/mcp` and slash redirects are disabled. A present Origin must be allowed. The default host allowlist is loopback. The temporary shared bearer has no principal, scopes, expiry or revocation. It is disabled by default and rejected in production configuration. The SSE mode streams progress and results on the POST response. [SDK version](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.4.1) · [ASGI mounting](https://py.sdk.modelcontextprotocol.io/run/asgi/) · [Protocol versions](https://py.sdk.modelcontextprotocol.io/protocol-versions/)

In P03 remove `hello`, its CLI and the shared bearer guard. Reuse the exact route and lifespan pattern, then resolve principals through the scoped token service, register the assignment’s typed tools and verify the evaluator’s real client.

## Model provider

Groq `openai/gpt-oss-20b` is the first candidate. The documented protocol supports a selected local function and returns tool arguments and token usage. Groq publishes free limits of 10 requests/minute and 100/day for this model, plus token limits. A multi-turn 40-intent run could exceed the daily quota. Account limits and actual usage need verification. Gemini is a fallback candidate if the project has a function-calling model with free quota. [Groq tool calling](https://console.groq.com/docs/tool-use/local-tool-calling) · [Groq rate limits](https://console.groq.com/docs/rate-limits) · [Gemini function calling](https://ai.google.dev/gemini-api/docs/function-calling)

From `apps/server`, after verifying billing is disabled and setting `GROQ_API_KEY` privately, run `uv run --locked python -m twiggy.provider_spike --confirmed-free`. This sends one synthetic request, validates the tool and arguments, captures usage and elapsed time, and times out. A missing key yields a skip. HTTP mocks cover deterministic validation, usage handling and timeout.

## Hosting

Candidate split is Vercel for Next.js, Render for the Python web service and Supabase for PostgreSQL/Auth. Render documents 15-minute free-service idle sleep, roughly a minute to wake, 750 free service hours per workspace/month, ephemeral disk, TLS termination and a 100-minute HTTP response limit. Singapore is a candidate backend region. Render's free Postgres expires after 30 days, which can fall before the stated January 31 availability date. Supabase Free pauses projects after a week of inactivity. Vercel's proxy has separate limits, so test streaming at the direct backend origin first. Account eligibility, auth header forwarding, SSE buffering and effective client timeouts need live verification. [Render free services](https://render.com/docs/free) · [Render regions](https://render.com/docs/regions) · [Render HTTP limits](https://render.com/docs/render-vs-vercel-comparison) · [Supabase Free](https://supabase.com/pricing) · [Vercel limits](https://vercel.com/docs/limits)

After explicit staging deployment authorization, verify from outside the backend network:

1. Use `apps/server` as the Render service root. Build with `pip install uv==0.11.11 && uv sync --locked --no-dev` and start with `uv run --locked --no-dev python -m uvicorn twiggy.main:create_app --factory --host 0.0.0.0 --port "$PORT"`. Use a generated staging secret and set `DEV_MCP_ALLOWED_HOSTS` to the exact staging host. Set `APP_ENV=development` and opt in to `ENABLE_DEV_MCP` only for the temporary staging check.
2. After idle sleep, time a GET to `/healthz`. Verify TLS and 401 plus the bearer challenge on an unauthorized request to exact `/mcp`. From a cold service again, run the SDK smoke command with `--url https://STAGING_HOST/mcp --delay 10` and the staging token set privately. Repeat warm. Compare first progress time with final time to detect SSE buffering. A protected tool succeeding with the header and failing without it tests header forwarding.
3. Repeat with the evaluator’s client and timeout before selecting the host. Confirm quotas and region, disable the spike and remove the staging token. If sleep or buffering prevents the evaluator run, use an approved always-on Python host with a direct HTTPS origin and rerun the same probes. Paid plans require Abhi’s authorization.
