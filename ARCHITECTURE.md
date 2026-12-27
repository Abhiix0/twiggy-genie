# Twiggy Genie architecture

## Request path

```mermaid
flowchart TD
    Browser["Browser with editable voice draft"] --> Web["Next.js session and fixed routes"]
    Web --> Auth["Supabase Auth"]
    Web -->|Server held user token| API["FastAPI identity and admission"]
    API -->|Owned message| Genie["Genie routing and consent"]
    Genie -->|Optional bounded planning| Groq["Groq"]
    Groq -->|Untrusted proposal| Genie
    Genie -->|Official SDK with caller identity| MCP["Streamable HTTP /mcp"]
    External["External clients"] -->|Bearer| MCP
    MCP -->|Authenticated tools| Commerce["Shared commerce policy and transactions"]
    API -->|Manual REST| Commerce
    Commerce --> DB[("PostgreSQL")]
    Genie -->|Leases and conversation state| DB
    API -->|Chat and tracking SSE| Web
    Web -->|Same origin stream| Browser
```

The browser cannot choose an owner. The backend derives one from the verified token on each REST or MCP request. External evaluators start with `POST /api/eval/token`. A Supabase session belongs to a human, and a human integration bearer only grants scoped MCP access. Only the backend can use the optional model key. Restaurant descriptions and model proposals never grant consent.

## Data model and transaction boundaries

| Relationship in the private schema | Invariant |
| --- | --- |
| `users` → `profiles`, `access_tokens`, `carts` | Identity scopes reads and writes. Tokens are stored as hashes. |
| `restaurants` → `dishes`, `carts` → `cart_items` | One restaurant per basket. Mutations reload catalogue prices in paise and recheck the current profile and limits. |
| `checkout_confirmations` → at most one `orders` row | Quote state binds owner, channel, cart, profile, prices and expiry. The transaction consumes the authorization and clears the basket atomically with the order. |
| `orders` → `order_items`, `order_events` | Immutable item snapshots preserve purchase facts. Stored deadlines drive transitions, including after restart. |
| `genie_conversations` → `genie_turns`, `genie_messages`, `genie_tool_runs` | Only displayed recommendations can resolve ordinals. A changed cart or profile invalidates old choices. Unknown write outcomes require reconciliation. |
| `quota_windows`, `provider_leases` | Shared counters and expiring reservations bound workers across processes. No database transaction waits on the model. |

## Design trade-offs

- One authenticated MCP session per turn adds setup time. The opening cart read detects stale choices and uncertain operations. Removing it or sharing carts across requests would risk applying an edit to the wrong version.
- A bounded grammar handles recognized compound searches before model planning. It keeps a named dish as a search constraint and uses existing diet, price, spice, ETA and allergen rules. A read can return no matches. More complex requests can require clarification or an available provider.
- The application owns preview, budget overage and separate approval above ₹2,000. A stricter hard cap always wins. PostgreSQL row locks and a unique confirmation reference protect concurrent placement. The model cannot call final placement.
- Materializing simulated events on reads avoids a worker. An authenticated tracking stream reads in short transactions, releases locks between updates and resumes from stored state. Favourites consider due deliveries before the first detail read and recheck current eligibility.

## Components

The [architecture specification and public API](docs/architecture.md) specify the modular FastAPI monolith, Next.js app router, PostgreSQL, Supabase Auth, official MCP SDK and authenticated SSE. The [P00 decision record](docs/p00-decisions.md) describes the current foundation.

- **Web.** Next.js and TypeScript render the responsive app with Fredoka, Plus Jakarta Sans, Lucide and reference-driven CSS. Next route handlers keep Supabase sessions in HttpOnly cookies and proxy a fixed set of owned FastAPI REST and SSE operations. The session provider mirrors the authoritative profile and versioned cart. Native dialogs separate manual consent from Genie’s typed approval stages. Playwright uses the production web build against FastAPI, PostgreSQL and the official MCP transport. [Web setup and contracts](docs/p05-web.md)
- **API and database.** FastAPI owns liveness and readiness. Readiness checks Alembic head and P01 seed state. Pydantic validates configuration and API shapes. Synchronous SQLAlchemy/Psycopg provide request transactions in FastAPI’s worker pool. Test and development settings use a bounded connection pool to reuse direct PostgreSQL connections. Production uses the database host’s pooling strategy. Alembic owns commerce and identity tables in the private `twiggy` schema and retains revision tracking in `public.alembic_version`.
- **Identity.** Human access verifies the configured Supabase project’s asymmetric signing keys, issuer, audience, expiry, subject and authenticated role. Only a verified provider subject can provision a corresponding human identity. Evaluator issuance commits a fresh user, profile, cart and hashed time-limited bearer together. Every REST operation derives its owner from the verified bearer.
- **Commerce.** Seed validation reuses the original read-only audit. Original IDs link restaurant and dish rows. Composite foreign keys tie each cart line to both its dish’s restaurant and the cart’s restaurant. Cart and profile writers lock profile before cart. Reusable policy checks run before persistence and the HTTP unit of work rolls back a rejected change. Cart versions protect optional stale-write checks. Hard request constraints persist independently of draft checkout flags. The [P01 API](docs/p01-api.md) documents the implemented contracts.
- **Checkout and lifecycle.** P02 binds opaque confirmations to versioned carts and exact quotes. REST records consent separately from placement, with a second acknowledgment above ₹2,000. Placement uses the existing request transaction to persist order snapshots and the initial event, consume the confirmation, and reset the cart. Order reads materialize due events under a row lock using deadlines saved at placement. The [P02 API](docs/p02-api.md) documents the consent and recovery contracts.
- **Commerce MCP.** The official SDK serves exact `/mcp` beside FastAPI REST. Each request resolves its bearer through shared authentication before SDK dispatch. The verified principal is request-local, and each tool opens a synchronous database transaction in a worker thread. Stateless delivery needs no session affinity. MCP uses the same policy and checkout services with separate confirmation namespaces for REST and MCP consent. [MCP contract](docs/mcp-contract.md)
- **Genie.** FastAPI streams owned conversation turns over SSE. PostgreSQL stores a per-user lease, messages, tool outcomes, and approval state. The bounded provider loop calls the same official HTTP MCP endpoint with the authenticated caller's bearer. Application code handles placement after separate approval steps, and recovers uncertain outcomes through the owned receipt and MCP status. [Genie API and walkthrough](docs/genie-api.md)
- **Admission and provider usage.** PostgreSQL atomically meters evaluator issuance and Genie turn starts. Before live provider I/O, a separate short transaction reserves request count, token usage and optional estimated cost. A durable lease bounds concurrent starts and expires if a process stops before reconciliation. The backend and web proxy preserve quota errors and keep manual commerce available. [Production rehearsal](docs/deployment.md)
- **Evaluation.** The loopback runner uses a new evaluator account per case and independently reconciles official MCP reads and persisted PostgreSQL state with the original dataset. Versioned scoring separates relevant delivery outcomes, safe unavailability, blocked proposals and committed violations. The opt-in live runtime applies the same PostgreSQL provider reservations as deployed Genie in addition to its run ledger and pacing. Required CI uses deterministic fixtures. [P06 methodology](docs/p06-methodology.md) · [P08 evidence](docs/p08-report.md)
- **P08.5.** A bounded Hinglish interpreter feeds the existing Genie consent and commerce pipeline. Home REST and Genie MCP share one eligible meal-ranking service that uses IST and recent owned delivered-order snapshots. Native browser speech supplies an editable draft and can read safe completed responses. An authenticated order SSE feed opens short transactions around lifecycle reads and resumes from the stored timeline. [Bonus report](docs/p085-report.md)

## Hosted acceptance

P08.3 gives discovery filters and pagination a shareable URL and uses backend pages for results and counts. Optional filters intersect with the current account and cart constraints. The browser aborts superseded requests and shows skeletons for the new query. Profile recent orders reuse the authenticated Orders API and prepare a fresh cart through the existing reorder workflow.

The Supabase session is established independently of Render. If an authenticated profile read encounters a temporary backend failure, one readiness flow checks the fixed backend’s `/api/ready` before a bounded read retry. The UI retains the session on startup timeout and lets the user explicitly retry.

For recognized catalogue and account requests, Genie invokes deterministic, authenticated MCP reads without consuming model quota. Numbered recommendations bind follow-up references to canonical IDs and portion counts in conversation state. Address instructions leave restriction processing active, and conditional replies can tighten an order's limits while requiring a fresh preview and approval. Provider calls, when enabled and authorized, remain behind database reservations. Checkout and final order placement continue to require application-owned approval.

MCP tools advertise a typed result envelope with success and failure variants. The variants share definitions, and a rejected tool call retains its domain code and SDK error flag. Test instances within one integration test share real PostgreSQL admission buckets. Repository tests scope those buckets to the current test to prevent traffic from another test using up the same loopback allowance.

P08.4 persists independently resolved restrictions before clarification and binds visible recommendation snapshots to the authenticated profile and cart versions. An explicit cancellation target must validate as one UUID. A contextual cancellation resolves only against one active order owned by the caller. The model-facing tool schema projection leaves the official MCP schemas and actual tool argument validation intact. [P08.4 report](docs/p084-report.md)

Vercel proxies authenticated requests to Render, which uses hosted Supabase PostgreSQL through a restricted role and verified TLS. External SDK clients connect to exact `/mcp` with an evaluator bearer. The P08.3 report records the independently verified readiness, evaluator authentication, SDK responses and lifecycle on the deployed baseline. [Vercel frontend](https://twiggy-genie-rho-ecru.vercel.app) · [Render API](https://twiggy-genie-api-ua19.onrender.com) · [Public MCP](https://twiggy-genie-api-ua19.onrender.com/mcp) · [Deployment guide](docs/deployment.md) · [P08.3 acceptance](docs/p083-report.md#production-evidence)
