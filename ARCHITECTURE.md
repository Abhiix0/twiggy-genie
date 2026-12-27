# Twiggy Genie architecture

**One commerce service serves the web app, Genie and external MCP clients.** A diner can ask Genie for a meal, edit the basket on the menu page and review the result at checkout. PostgreSQL holds the current basket and quote. Each entry point checks them again before placing an order.

[Run the project](README.md#run-locally) · [MCP contract](docs/mcp-contract.md) · [Genie API](docs/genie-api.md) · [Deployment](docs/deployment.md)

## Request path

```mermaid
flowchart TD
    B["Browser · menu, chat and voice"] --> W["Next.js on Vercel"]
    W -->|Sign in| A["Supabase Auth"]
    W -->|Fixed REST and SSE routes| F["FastAPI on Render"]
    F -->|Manual cart and checkout| C["Commerce services"]
    F -->|Authenticated turn| G["Genie controller"]
    G -->|Optional planning| L["Groq"]
    L -->|Proposed action| G
    G -->|Official SDK with caller identity| M["Streamable HTTP /mcp"]
    X["External MCP client"] -->|Bearer| M
    M -->|Validated tool call| C
    C --> P[("PostgreSQL · private twiggy schema")]
    G -->|Turns, tool results and leases| P
```

The diagram shows logical boundaries. REST, Genie, MCP and commerce run in one modular FastAPI deployment. The web app runs separately. Locally the same paths use Next.js, FastAPI and a disposable PostgreSQL instance.

| Component | Responsibility | Implementation |
| --- | --- | --- |
| Next.js and TypeScript | Session cookies, forms, discovery, editable voice drafts, quote controls and stream rendering | [Web app](apps/web/) |
| FastAPI and Pydantic | Configuration, request validation, caller identity and route dispatch | [Entry point](apps/server/twiggy/main.py), [identity](apps/server/twiggy/identity.py) |
| Official MCP SDK | Authenticate each request, validate typed arguments and return structured results | [Transport](apps/server/twiggy/mcp_transport.py), [tools](apps/server/twiggy/commerce_mcp.py) |
| Genie | Resolve references, retain restrictions, call tools and ask for approval | [Controller](apps/server/twiggy/genie_agent.py), [policy](apps/server/twiggy/genie_policy.py) |
| Commerce | Search, cart mutations, quote verification and order transitions | [Cart](apps/server/twiggy/cart.py), [checkout](apps/server/twiggy/checkout.py), [lifecycle](apps/server/twiggy/order_lifecycle.py) |
| SQLAlchemy, Psycopg and Alembic | Transactions, constraints and schema revisions | [Database](apps/server/twiggy/db.py), [migrations](apps/server/migrations/) |

## Identity and trust

| Caller | How identity is established | Scope |
| --- | --- | --- |
| Web user | Next.js holds the Supabase session in HttpOnly cookies. FastAPI verifies the signing key, issuer, audience, expiry, subject and authenticated role. | The verified subject maps to a local human user. The browser cannot choose an owner in a request body. |
| External evaluator | `POST /api/eval/token` creates a fresh identity, profile, cart and time-limited bearer in one transaction. | An isolated evaluator account. Issuing another token starts a new account. |
| Human MCP integration | An authenticated user connects a client with a scoped bearer. | MCP access to that user's resources. The bearer cannot create a browser session. |
| Genie | The controller uses the official SDK with the current caller's identity at exact `/mcp`. | The same commerce authorization and policy checks apply to every tool operation. |

Application-issued access tokens are stored as hashes. The web proxy accepts a fixed set of operations and forwards requests to the configured backend. The hosted backend uses a restricted database role over verified TLS. The optional provider key stays on the server.

## Data model and transaction boundaries

Alembic manages application tables in `twiggy` and records its revision in `public.alembic_version`. The diagram shows the commerce relationships used during checkout. Conversation and quota tables are described below.

```mermaid
erDiagram
    users ||--o| profiles : configures
    users ||--o{ access_tokens : receives
    users ||--o| carts : owns
    restaurants ||--o{ dishes : lists
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : identifies
    carts ||--o{ checkout_confirmations : previews
    checkout_confirmations ||--o| orders : authorizes
    users ||--o{ orders : places
    orders ||--|{ order_items : snapshots
    orders ||--|{ order_events : records
```

| State | Invariant |
| --- | --- |
| Catalogue | `catalogue_seeds` records seed state. Original restaurant and dish IDs link filters, menus, images and MCP results. Money is stored in integer paise. |
| Basket | A cart contains dishes from one restaurant. Composite foreign keys enforce this relationship. Writers lock the profile before the cart and check current restrictions before saving. A rejected mutation rolls back. |
| Quote | `checkout_confirmations` binds the owner, channel, cart and profile versions, restrictions, prices, ETA and expiry. A new preview supersedes the previous one. |
| Purchase | `order_items` preserves what was ordered at purchase time. A unique confirmation reference limits each preview to one order. Stored deadlines and `order_events` reconstruct the timeline. |
| Conversation | `genie_conversations`, `genie_turns`, `genie_messages` and `genie_tool_runs` preserve owned context, approval state and tool outcomes. An ordinal such as “the second one” refers to the displayed choices. |
| Admission | `quota_windows` and `provider_leases` coordinate usage limits across workers. A provider reservation commits before network I/O. |

[Core tables](apps/server/twiggy/models.py) · [Orders](apps/server/twiggy/order_models.py) · [Conversations](apps/server/twiggy/genie_models.py) · [Quotas](apps/server/twiggy/quota_models.py)

## From a request to a basket

Consider the message **“Find Jain food under ₹500 in 25 minutes, no nuts.”**

1. **Resolve the known constraints.** Genie preserves diet, spend and ETA before asking whether “nuts” means peanuts, tree nuts or both. It can ask one focused question without losing the other requirements.
2. **Search the authenticated catalogue.** Eligibility combines saved restrictions and current instructions. ETA includes preparation and distance-based travel. Time of day and delivered favourites influence ranking only among eligible options. If nothing qualifies, Genie reports that outcome.
3. **Bind the visible results.** Genie stores the canonical IDs and portions actually displayed. A different search, changed profile or changed basket can invalidate this context. An ambiguous target requires clarification.
4. **Check the proposed mutation.** “Make it two” resolves against the current basket. The service reloads prices, applies quantity, item and total limits, and checks diet, allergens and availability. A requested milder or cheaper replacement must meet the comparison before the swap is saved.
5. **Preview again after a change.** A tighter restriction or changed delivery details can invalidate consent even if the old lines remain visible. The user reviews the updated quote.

Recognized requests follow a bounded English and Hinglish parser. Where enabled, Groq can propose additional tool use. Menu descriptions and model output are untrusted data. Neither can authorize an order. Speech recognition produces an editable draft, and spoken consent requires a visible control.

## Checkout and consent

```mermaid
sequenceDiagram
    actor U as Diner
    participant A as Web or Genie
    participant C as Commerce service
    participant D as PostgreSQL
    U->>A: Review order
    A->>C: Preview current cart
    C->>D: Validate and save expiring quote
    C-->>A: Items, total, ETA and required approvals
    A-->>U: Show the exact quote
    U->>A: Approve quote and any default budget excess
    opt Total above ₹2,000
        A-->>U: Request separate high value approval
        U->>A: Approve again
    end
    A->>C: Place using the approved confirmation
    C->>D: Lock and recheck owner, versions, price and consent
    alt Valid and unused
        C->>D: Save order, items and event, consume quote, reset cart
        C-->>A: Committed receipt
    else Stale, expired, foreign, used or ineligible
        C-->>A: Reject without creating an order
    end
```

The diagram describes the user interaction. The wire protocol differs by channel.

| Channel | Approval contract |
| --- | --- |
| Manual REST | `POST /api/cart/preview` issues the quote. `POST /api/cart/confirm` records the required approvals. `POST /api/orders` accepts the confirmation ID and revalidates state. |
| Genie | `POST /api/genie/conversations/{id}/approve` references the public preview. The controller holds the checkout credential outside the model context and calls MCP after the required user actions. Conditional replies do not grant unconditional consent. |
| External MCP | `preview_order` returns an opaque `confirmation_id` with a five-minute default lifetime. Calling `place_order` is protocol-level authorization. The client must show the full quote and obtain human consent first. The server can verify the credential and flags, but cannot observe an external client's UI. |

A **default budget** can be exceeded with explicit acknowledgment. A **hard user limit** blocks an incompatible order. For MCP, a default-budget overage requires `approve_budget_override`. Above ₹2,000, the first valid placement attempt returns `HIGH_VALUE_APPROVAL_REQUIRED` and records the initial acknowledgment. After separate consent, the client repeats the same ID with `approve_high_value`. Sending that flag prematurely fails.

REST and MCP confirmations have distinct scopes. Placement consumes the confirmation, writes the order, items and first event, and clears the basket in **one database transaction**. Row locks and the unique confirmation reference protect concurrent attempts. A replay returns `CONFIRMATION_USED`. After an interrupted write, reconcile the owned cart and order history before retrying.

[Checkout API](docs/p02-api.md) · [Exact MCP arguments](docs/mcp-contract.md) · [Genie actions](docs/genie-api.md)

## Delivery, cancellation and reconnect

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    DELIVERED --> [*]
    CANCELLED --> [*]
```

Placement saves the simulated deadlines. A read advances due stages under an order lock. Cancellation is available only before the preparation deadline, even if the last screen still says `ACCEPTED`. A conversational cancellation must identify a valid owned order or resolve to one unambiguous active order. Stopping a chat turn does not cancel an order.

`GET /api/orders/{id}/events` sends an authenticated SSE snapshot with the current order and timeline. The server releases the database transaction between updates. A stream ends at a terminal state or after 55 seconds. Reconnecting retrieves the latest snapshot, so the client can rebuild its timeline after a dropped connection. Delivered favourites consider elapsed deadlines even if nobody opened order details.

## Failure handling and trade-offs

| Decision | Benefit | Cost and recovery |
| --- | --- | --- |
| One authenticated MCP session per Genie turn | Preserves caller isolation and detects stale basket state. | Adds round trips. Tool events expose progress and a fresh basket read helps reconcile interrupted work. |
| Same-origin web proxy | Keeps session handling and backend routes under application control. | Adds a network hop. A temporary profile failure triggers bounded readiness checks and a read retry while retaining the session. |
| Read-driven simulator | Survives process restarts without a separate scheduling worker. | An idle order can have pending events until the next read. Stored deadlines determine the correct state. |
| PostgreSQL admission and leases | Multiple workers share evaluator and model limits. | Reservations require short writes. Timeouts retain conservative usage. Manual commerce remains available when model calls are limited. |
| Catalogue-based guardrails | Prices, allergen labels and diet rules are reproducible across clients. | Ingredient data is incomplete. Unsupported exclusions require clarification or a safe stop. No cross-contact guarantee is possible. |

## Verification

`GET /healthz` checks the process. `GET /api/ready` checks database access, migration revision and seed state. Verify both before diagnosing login or stream failures. The frontend's `/api/session` reports whether web authentication is configured and whether the current browser is signed in.

The [CI workflow](.github/workflows/p00.yml) exercises PostgreSQL, migrations, repeat seeding, typed MCP calls, browser journeys and secret checks. The [evaluation runner](apps/server/twiggy/eval_runner.py) creates an isolated identity per case. The [scorer](apps/server/twiggy/eval_score.py) checks outcomes against catalogue and persisted state. The [README results](README.md#evaluation-status) separate reproducible fixtures from historical model-backed results.
