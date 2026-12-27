# ARCHITECTURE — Twiggy Genie
**Proposed baseline v1.0.** Copy or link this document from root ARCHITECTURE.md for submission.

The implemented P08.5 flows are documented in the [current architecture](../ARCHITECTURE.md) and [bonus report](p085-report.md). The table below records the planning baseline.

## 1. Architecture decisions
| Decision | Rationale / tradeoff |
|---|---|
| Modular monolith (FastAPI) + responsive Next.js | One backend deployment simplifies the deadline; module boundaries make behavior testable |
| PostgreSQL (Supabase managed preferred) | Transactions, joins, immutable snapshots and concurrent cart updates |
| Supabase Auth + internal user mapping | Avoid implementing password storage; eval principals do not require email verification |
| Official Python MCP SDK; stateless Streamable HTTP if version supports it | Standards-compliant tools, bearer checked on every request, avoids per-worker in-memory sessions |
| Bounded Python agent with provider adapter | Control trust boundary, cost, tool loop and approval; no framework needed for small tool set |
| Agent is real MCP client | Same endpoint/tools as external assistants; shared services also serve REST |
| SSE | Server-to-client text, tool results and order events. Fetch streaming for authenticated POST; no token in query string |
| Deterministic order simulator | Durable schedule and injected clock, restart-safe, no queue infrastructure |
| No external geocoding/routing dependency | User supplies coordinates or opt-in simulated city center, especially eval users |

Pin tested Python/Node/dependency versions in P00. Proposed framework choices: Next.js/TypeScript, Tailwind, customized accessible shadcn primitives, TanStack Query; Zustand only where local shared UI state warrants it; SQLAlchemy 2, Alembic, Pydantic; pytest, Vitest, Playwright. Model provider Groq/Gemini candidate selected by tool-calling reliability and measured cost, not brand. Verify official docs and capabilities during P00; do not rely on a current SDK version assumed by this plan.

## 2. Containers and trust boundaries
```mermaid
flowchart LR
  W[Responsive web] -->|HTTPS REST| A[FastAPI adapters]
  W -->|Authenticated SSE| G[Genie orchestrator]
  E[External MCP clients] -->|Bearer /mcp| M[MCP adapter]
  G -->|Scoped bearer /mcp| M
  G <-->|Tool schemas + safe results| L[LLM provider]
  A --> S[Shared commerce services]
  M --> S
  S --> P[Deterministic policy]
  S --> DB[(PostgreSQL)]
  P --> DB
  S --> O[Durable order schedule]
  O --> DB
  W <-->|Signup / login| I[Supabase Auth]
  I --> A
```
Only server adapters have database credentials. LLM never receives bearer, credentials, raw user address or arbitrary SQL/tools. MCP output does not include raw injected descriptions. All mutation paths resolve principal and use the same domain functions. The web app does not access commerce tables directly using a Supabase service role.

## 3. Repository
```
apps/web/
  app/                    # pages, route layouts, API proxy if needed
  components/             # primitives and theme
  features/{home,genie,catalogue,cart,orders,profile,auth,mcp}/
  lib/{api,auth,events,types}/
  tests/
apps/server/
  twiggy/
    main.py               # app factory and lifespan
    config.py
    api/                  # REST routes, schemas, auth dependencies
    identity/             # JWT verifier, token mint/revoke, principal
    catalogue/            # filters, ETA, ranking
    cart/                 # cart mutations and version
    safety/               # pure policy functions, normalization
    checkout/             # preview, approval, order placement
    orders/               # status logic, events, cancel
    mcp/                  # SDK server, transport, tools
    genie/                # agent, provider adapter, approval gating, SSE
    db/                   # SQLAlchemy sessions and models
  migrations/
  tests/{unit,integration,contract,security}/
data/raw/                 # competition source; rights check before public commit
evals/{runner,scenarios,judges,results}/
scripts/
docs/
.github/workflows/
.env.example
README.md
ARCHITECTURE.md
```

## 4. Component contracts
| Module | Owns | Never does |
|---|---|---|
| Identity | authenticated principal, profile, tokens | accept arbitrary user ID from request body |
| Catalogue | DB query, normalized filters, eligible dish relation, ETA | trust free-text description to infer facts |
| Safety | explicit rule evaluation, reason codes | call LLM to determine policy |
| Cart | transactional add/set/remove/swap, version | accept caller-supplied price |
| Checkout | immutable snapshot, expiry, approvals, lock/revalidate/consume | treat model-generated yes as trusted consent |
| Orders | durable schedule, status materialization, cancel | real payments |
| MCP | expose typed schemas, invoke services | duplicate policy logic |
| Genie | conversation intent, bounded MCP loop, typed SSE, human approval | call commerce mutation directly or fabricate result |
| UI | rendering, human actions, query cache | treat optimistic client cart as final truth |

Dependency direction: API/MCP adapters → services → repositories/domain → database. No REST self-calls from MCP; Genie uses a real MCP client. Initialize MCP lifespan exactly once under app lifespan; avoid /mcp/mcp path or redirects; validate `initialize`, `tools/list`, `tools/call` with bearer and correct content negotiation through actual deployed proxy. Install an Origin allowlist for browser-originated MCP requests and verify SDK behavior; allow non-browser client requests without Origin, reject untrusted present Origin.

P03 serves stateless Streamable HTTP at exact `/mcp` using the official SDK's low-level server. A request-local principal from shared bearer verification reaches each typed handler, which uses a transaction and the same P01/P02 services as REST. The parent lifespan owns the SDK session manager. No database schema change is required. [MCP contract](mcp-contract.md) · [Client and deployment verification](p03-mcp.md)

## 5. REST surface
All endpoints under /api except /mcp and /healthz. JSON, stable snake_case; strict schema, unknown properties rejected where appropriate. Bearer web JWT or scoped token depending on endpoint. No user_id inputs. Use same domain types as MCP.
| Method / path | Purpose |
|---|---|
| GET /healthz | liveness, no secrets |
| GET /api/ready | readiness including DB schema/seed, minimal public summary |
| POST /api/eval/token | mandatory fresh eval profile and scoped token |
| GET/PATCH /api/profile | own profile; PATCH only direct authenticated user; update version |
| POST /api/mcp/tokens; DELETE /api/mcp/tokens/{id} | issue/revoke own long-lived scoped integration tokens; web JWT only |
| GET /api/restaurants | same filters as search_restaurants |
| GET /api/restaurants/{id}/menu | get_menu; pagination |
| GET /api/cart | authoritative cart snapshot |
| POST /api/cart/items | add dish_id, quantity, expected_version optional |
| PATCH/DELETE /api/cart/items/{dish_id} | absolute set/remove, optional expected_version |
| POST /api/cart/replace | atomic replace |
| POST /api/cart/preview | issue quote |
| POST /api/cart/confirm | direct web human consent for quote; additional approval as separate action |
| POST /api/orders | create through checkout using confirmed preview; web direct action, never LLM-generated |
| GET /api/orders, GET /api/orders/{id} | own history/detail |
| POST /api/orders/{id}/cancel | cancel eligible order |
| GET /api/orders/{id}/events | authenticated SSE (or fetch-streaming) |
| POST /api/genie/conversations | create own session |
| GET /api/genie/conversations/{id} | owned messages & pending preview |
| POST /api/genie/conversations/{id}/messages | message and streamed events |
| POST /api/genie/conversations/{id}/approve | direct human approval for exact preview; stream results |
| GET /api/genie/conversations | history |

Genie card actions carry the conversation version from the displayed recommendations. The turn store checks it under the existing per-user lock before creating a turn. The agent then resolves the ordinal against the stored cards and applies the authenticated cart and profile checks through MCP. Conversation restrictions are saved before a clarification or recovery response, so refreshing the chat restores the same limits and only valid choices.

HTTP auth errors 401/403; unknown/foreign resource 404; business rule conflict 409 or validation 422; rate limit 429. Return `{error:{code,message,details},trace_id}`. Never include foreign resource existence in error. REST web approve/confirm records one-time authorization, then server may place immediately in same request; if separate place endpoint exposed, require valid recorded consent, never allow raw preview alone to bypass web human gate. MCP-specific consent semantics in [MCP](mcp-contract.md).

P02 uses the separate confirmation and placement operations in the [implemented REST contract](p02-api.md). `POST /api/cart/confirm` records the first approval and, when required, the distinct high-value approval. The order endpoint requires the recorded state. `GET /api/orders` and `GET /api/orders/{id}` materialize durable due transitions. Streaming order events are outside P02.

## 6. Agent

The Genie runner binds conversational restrictions independently of provider availability. A constraint clarification persists the known diet, allergens, budget and ETA before returning the question. Resume a recognized read-only request through the same authenticated MCP bridge. The current visible recommendation sequence carries catalogue IDs and portions and is bound to the profile and cart versions used to produce it. Checkout approval remains separate from both recommendation resolution and the model-facing tool set. [P08.4 verification](p084-report.md)

P04 implements this flow with the existing FastAPI app, locked Python MCP SDK, and Groq chat-completions API. A PostgreSQL turn lease and idempotent request ID protect each conversation while network work runs outside transactions. The server streams safe tool traces and catalogue cards and keeps approval out of the model's tool list. The application checks explicit user consent and performs placement over the same MCP interface. [Implemented Genie API and protocol](genie-api.md)

### State and stages
Persist conversation, messages, structured constraints (explicit request budget, allergy exclusions, diet restrictions, requested ETA, cuisine/spice, current referenced dish), last tool results' IDs, pending preview ID, approval step and state revision. Reload profile/cart every turn. Never reconstruct cart from chat transcript.

1. Authenticate, verify conversation owner, lock or serialize concurrent conversation turns with DB revision/lease. Stream started event.
2. Classify from user text (structured LLM output) plus trusted state: browse, order, quantity, swap/remove, clarify, approve/reject, track/cancel. No free-form tool parameters accepted without schema validation.
3. Ask one highest-value question when reference missing or multiple options/ambiguous intent (fresh “make it two”, “something nice”). No mutations in unresolved case. If constraints clear, act. Browse-only intent must not add/place. Ordering request may add/present a draft.
4. Retrieve eligible candidates via search/get_menu. Prefer direct dish name and quantity, hard constraints before ranking; use stable ID. Do not fabricate no-match replacements.
5. Run MCP tools through an allowlist and typed arguments. Bound loop (proposal: 8 tool calls/turn, 45s deadline, 1 retry for safe transient reads, max output size). Do not retry mutations blindly.
6. For order intent, preview via MCP; stream exact quote card, pause. Do not call place_order in model's ordinary tool allowlist. Read user action before model interpretation.
7. On explicit affirmative message to pending preview (conservative allowlist such as yes/confirm/haan, no contradictory clauses), or click with quote ID, backend records approval. Ambiguous response asks one question; reject/edits invalidate preview. If extra approval needed, show exact total and require separate affirmative turn. Server orchestrator—not LLM—calls place_order through MCP only after gate. Model cannot mint consent or invoke place_order directly.
8. Render tool results, stream text and structured events; record metrics, terminate. On error, show actionable state, refresh cart, no false success. New conversation does not erase shared cart.

Explicit request constraints live server-side with cart intent revision: direct user text or explicit UI action authorized to change them; LLM-suggested scope must be validated against actual latest user request and cannot weaken existing hard limits. External MCP cannot independently infer natural language, so tool args can tighten constraints and service persists them for cart; documented human-client trust boundary applies. If parsing numeric cap uncertain, clarify before mutating.

### Event protocol (server → web)
Each event JSON: `{type,seq,trace_id,conversation_id,payload}`. Monotonic per stream; event IDs/reconnect by fetching authoritative message history/cart and latest order. Payload schemas:
| Event | Payload |
|---|---|
| text_delta | delta |
| tool_started | call_id, name |
| tool_completed | call_id, name, duration_ms, safe_summary, ok |
| recommendations | list of canonical dishes from MCP result |
| cart_updated | canonical cart snapshot and version |
| clarification_required | question, optional choices grounded in results |
| confirmation_required | preview + approval step |
| order_placed | actual order |
| order_status | order ID/status/timestamp/ETA remaining |
| error | code, actionable message, retryable |
| done | outcome and final message ID |

SSE HTTP headers disable intermediary buffering/cache where supported; heartbeat; abort cancels provider request but not committed transaction; refresh authoritative state. Authenticate every stream, close on expiry or periodically revalidate. Browser via fetch supports Authorization header; never put token in URL. On deployment verify buffering/timeouts and same-origin proxy or approved CORS.

## 7. Runtime and deployment
- Frontend Vercel or equivalent; Python backend host that supports TLS, long-lived Streamable HTTP, SSE, predictable access; Supabase Postgres/Auth. Validate free-plan availability, limits, sleep and evaluator-access upfront; no promise of cost-free hosting. If provider incompatible, switch during P00 rather than late.
- Backend exposes /mcp exactly, /api/eval/token, readiness. One backend origin documented; front URL configured. No secrets committed. Avoid accidental auth on CORS preflight, enforce trusted origins.
- Env example: DATABASE_URL, SUPABASE_URL, SUPABASE_JWKS_URL (or verified project key configuration), SUPABASE_AUDIENCE, ALLOWED_ORIGINS, MCP_PUBLIC_URL, MCP_INTERNAL_URL, LLM_PROVIDER, LLM_MODEL, provider secret, EVAL_TOKEN_TTL, MCP_TOKEN_TTL, SIM_SPEED_FACTOR, LOG_LEVEL. Validate on boot; never expose provider credentials to browser. Separate test/production DB; migrations then seed.
- DB connection pool sized for provider; direct/pooler choice compatible with transactions. Durable order schedule means multiple instances safe. No in-memory state required for correctness.
- CI: lint, typecheck, migration/seed against PostgreSQL, pytest, MCP real transport, web build, browser E2E; secret scan. Production smoke on public origin after deploy.
- README: setup, run, exact token curl, MCP client configuration tested, architecture link, measured eval report, deployment links, known limitations. Root ARCHITECTURE.md to link actual docs. Keep service accessible through any evaluation availability window confirmed in challenge portal.

## 8. Walkthrough evidence

P05 uses the Next.js server as a browser-facing proxy. It keeps Supabase sessions in HttpOnly cookies, checks same-origin mutations and forwards only allowlisted REST and SSE requests to FastAPI using the user’s access token. The browser keeps a view of the latest cart version and profile and renders consent directly from authoritative quotes. Automated browser CI brings up a separate real PostgreSQL service and local auth/model fixtures. [P05 web contracts](p05-web.md)
Show sequence of recommendation → preview → visible user consent → placed. Explain shared services, transaction locks, cart version, token scoping, deterministic policy, and one real eval failure/fix. Demonstrate own account isolated from other eval user. Show real MCP Inspector or compatible client. Do not describe mock or passing unit tests as deployed behavior.
