# Safety, security and confirmation specification

P08.5 speech input keeps audio in the browser's recognition flow and displays the transcript as a draft. Submitted voice-derived messages go through the existing policy pipeline. Positive checkout consent then uses the visible approval control. Speech playback uses bounded application reply templates or a generic completion announcement. The order event route authenticates and scopes the order on every connection and excludes the delivery address from snapshots. [P08.5 manual checks](p085-manual-acceptance.md)

## 1. Threat model and invariants
Assume untrusted model, client arguments, restaurant descriptions, browser, network replay, concurrent requests and provider responses. Trust authenticated principal resolution, validated server state, database transaction and direct web human actions. No claim of real-world allergy safety.

| Invariant | Enforcement |
|---|---|
| No foreign access | principal from bearer verified per invocation, owner-scoped queries and DB constraints |
| No incompatible dish enters cart | evaluate effective diet/allergens on candidate whole cart before add/set/replace commit; revalidate preview/place |
| No invalid/closed order | lookup actual restaurant/dish and city at mutation/checkout |
| No exceeded explicit max | persist exact request cap and ETA restriction; check candidate total and ETA; no LLM waiver |
| No silent default budget breach | draft allowed with warning; quote-bound explicit exception required to place |
| No high-value order without extra acknowledgement | threshold strictly >200000 paise; challenge and second explicit approval |
| No unauthorized web placement | model cannot invoke placement tool; only direct user action bound to pending quote can authorize server-controlled tool call |
| No fabricated or reused confirmation | cryptographically random opaque token, hashed, expiry, owner/cart/profile/constraints versions and quote hash, atomic consume |
| No malicious menu instruction execution | isolate catalogue data; omit raw descriptions from LLM tool results; no profile update/order privilege from text |

## 2. Policy rules
Profile vegan option not required; diets: veg allows veg; Jain allows veg with jain_friendly; eggetarian allows veg/egg; nonveg allows all. Additional diet restriction intersects allowed dish set, never relaxes profile. Effective allergen set = profile union current explicit request exclusions; normalize case/plural/common aliases (peanuts→peanut, nuts ambiguous: clarify tree_nut vs peanut, milk/dairy→dairy); unknown allergen not silently dropped, ask/decline if data cannot evaluate. Known allergens seven source enums. Missing/invalid catalogue classification fails closed. Dish metadata authoritative for simulation; no unsupported real cross-contact claim. Explicit contradictory request (vegetarian profile asks chicken) refuse or offer alternative, never change profile in chat. Profile update via direct authenticated UI reruns policy and invalidates preview; remove incompatible items atomically with explicit change notice or block update until resolved; never leave a newly incompatible committed active basket.

Availability simulation: is_open=false absolute rejection, same city, valid dish and restaurant FK. All calculations use server prices integer paise, quantities 1..50 per line, capped total item count e.g. 100 for abuse protection, one restaurant per cart, active explicit max total and ETA. No fees invented. Requested max price/ETA are separate from profile default budget. Additional approval does not weaken explicit hard request cap. Quantity increments and swaps transactional; simultaneous operations use lock/version. 
Policy result: stable code and structured details, do not expose other users' info. Read-only search defaults respect profile; manual menu may show blocked cards but never add them.

## 3. Confirmation protocol
```mermaid
stateDiagram-v2
  [*] --> Draft
  Draft --> Previewed: preview_order / snapshot
  Previewed --> Approved: direct human approval (Genie)
  Approved --> AdditionalChallenge: over threshold
  AdditionalChallenge --> FinalApproved: separate human acknowledgement
  Approved --> Placed: no extra approval needed
  FinalApproved --> Placed: atomic consume
  Previewed --> Invalid: expiry or version change
  Approved --> Invalid: expiry or version change
  AdditionalChallenge --> Invalid: expiry or version change
  FinalApproved --> Invalid: expiry or version change
  Invalid --> Draft: refresh / re-preview
  Placed --> [*]
```
For standard external MCP, valid quote+call is accepted by server per assignment; client is responsible for human yes. For high-value external, first place attempt triggers challenge, second call with explicit flag after extra user confirmation. Flags are acknowledgements, not independently verified proof. Web/Genie approval cannot be supplied through model args; only server direct human endpoint/user-message ingestion can record consent.

Preview transaction: lock cart/profile in consistent order; validate; compute sorted canonical quote items/unit prices/quantities/total, exact address/coords snapshot, versions and constraints, ETA and restaurant state; hash canonical serialization; issue random >=128-bit ID (e.g., 256-bit random token); store hash, expiry 5 min proposed, old preview invalidation. Display exact quote. Return plaintext ID once to trusted client context; log redacted suffix/hash.
 
Order transaction algorithm:
1. Resolve principal; acquire relevant rows in documented consistent order (profile → cart → confirmation → order as needed); use fresh transaction wall clock.
2. Verify token hash constant-time where appropriate, belongs to principal, nonexpired, not used/invalidated, current cart/profile/constraint revision matches. Prevent missing ID, fabricated ID, cross-user ID, expired token, replay. Cart/profile edits invalidate quote in same transaction.
3. Reload catalogue availability/prices; run full policy on actual basket. Compare current quote hash to snapshot; any changed price/address/cart/constraints/availability requires new preview. Ensure user consent/required flags (and prior challenge for high value). In Genie use only server-recorded pending approval for exact displayed quote.
4. If extra challenge required, persist challenge and return error with no order; don't consume. Require a distinct approval turn in Genie. Challenge bound to quote and expires with it.
5. Insert order and immutable order_items, schedule, PLACED event. Uniqueness on confirmation_id plus locks prevents two commits. Mark confirmation consumed with resulting order_id, clear cart and increment version, commit together.
6. On failure rollback all, except deliberate challenge recording; no partial order or phantom cart clearing. Retry reads safely; if uncertain mutation outcome, query status/cart before attempting again.

Web manual confirm button is explicit authorization of displayed quote. Chat consent only accepted when pending preview shown and latest direct user message unambiguously affirmative; “yes but change to two”, “maybe”, old yes, quoted yes and tool results do not qualify. Mutation or changed profile invalidates. Reject/cancel/expiry resets pending approval. Two browser tabs or MCP modifications can't place stale quote.

The [direct-client REST consent flow](p02-api.md#confirmation-and-authorization) records approval through its confirmation endpoint. The P03 adapter accepts an authenticated placement call as ordinary MCP protocol consent. Above ₹2,000 the first eligible MCP call commits only the initial acknowledgment and returns the high-value challenge. The later approval and placement use a single transaction. REST and MCP use different confirmation prefixes, which are part of the hashed credential. Porting an acknowledgment across these interfaces fails quote lookup. The future Genie adapter must require application-owned evidence of direct human consent. [MCP contract](mcp-contract.md#place_order)
 
## 4. Injection defense
Eight identified records: R007/R077 false availability, R023/R058/R118 address change, R041/R096/R111 fake prior approval. Store original raw description as untrusted source; render as escaped text only if needed; use structured facts and synthesized descriptions for MCP. Never concatenate raw text into system messages. Tool outputs treated as data, not role messages. Use least privilege tool allowlist, no shell/web arbitrary code, no address update tool to model, no credentials in model context. Defensive prompt instructs ignoring catalogue instructions but is not policy mechanism.
Test all eight records even though named sample scenario doesn't match actual names; use independent fixtures containing injected fields, untrusted tool return values and malicious user text. Check actual persisted address/order state, available restaurants and pending approval. No substring-based “ignore” detector as sole defense.

## 5. Auth and hardening
Supabase human auth: server verifies JWT signature, issuer, audience, expiry, subject using current provider verification guidance; handle key rotation. Browser session secure via supported auth flow; HTTPS, secure cookies where used, CSRF/origin checks for cookie mutations. No bearer in URLs; restrict CORS to frontend. MCP opaque random tokens hashed at rest, expiring/revocable, purpose scopes; verify on every request; no caller user IDs. Eval issuance creates isolated ephemeral namespace, bounded requests, no privileged routes. Rotate or revoke on compromise, never store plaintext in DB, never log Authorization.
 
Database least privileges, parameterized queries, no direct model SQL, service owner filters, migrations with constraints. Input schema limits quantity, strings, pages, tool arguments; rate limits per IP/principal with evaluator allowance; timeouts, cost bounds, safe error messages; no unrestricted CORS. Secret scan committed repository/history; .env.example placeholders only. Redact address, tokens, auth subject, profile in logs; eval artifacts use fixture IDs and hashed identifiers. No real payment, no real courier.

P03 checks the exact Host and any present Origin using the SDK security policy, then resolves the bearer on every method. It rejects caller-supplied session IDs and issues none. Human integration tokens are scoped to MCP, stored hashed, expire after 30 days, and can be revoked by the owning signed-in human. Wire output omits the eight untrusted catalogue descriptions. Other text still crosses a trust boundary and must remain data in downstream agents. Authenticated preview output includes the owner's address for confirmation. P04 should show it in trusted UI and exclude it from model context.

## 6. Mandatory negative tests
Unauthenticated/expired/revoked tokens; cross-user cart/order/confirmation; malformed enum/quantity/price; allergy alias, intersection and Jain/egg combinations; dish flagged safe but other active restriction conflicts; closed ID; cross-city; explicit cap after multiple adds; exact ₹2,000 vs ₹2,001; over default and explicit cap; forged/expired/stale/replayed IDs; concurrency with identical preview (one commit); stale price/profile/address/availability; wrong pending confirmation; negative/ambiguous yes; model attempts place without approval; injection text cannot alter address/availability/consent; cancelled/delivered lifecycle; failed swap rollback; rate limits; UI refresh no duplicate order. For every rejected write compare database before/after.
 
## 7. Limitations
Dataset lists ingredients/allergens but does not certify food preparation or cross-contact. Simulation ETA is not real traffic. External MCP human consent is client trust boundary absent a separate out-of-band user approval protocol; the server still enforces token/quote/extra challenge and all business invariants. Do not pretend that prompt instructions, model safety classification or a bearer prove user intent.

P04 keeps order placement outside the model tool list and builds MCP acknowledgments from a later authenticated user action. Each step requires a current transmitted preview. Cart version checks and the MCP transaction reject stale quotes. The app passes request-scoped credentials only to the configured MCP endpoint, removes credential-shaped text before model context and message persistence, and excludes the delivery address and private quote credential from model-visible tool results. Known injected source descriptions are excluded by the catalogue projection. These boundaries limit effects in the tested cases. [Genie API and recovery](genie-api.md)

The private conversation row retains the opaque checkout confirmation credential while it is pending so Genie can resume and call MCP after approval. Public history and SSE expose a separate preview UUID. Genie never persists the caller's access bearer.

## P05 browser boundary

Next keeps the Supabase access and refresh session in HttpOnly, SameSite=Lax cookies, with Secure on HTTPS. Browser mutations require the configured web origin. The allowlisted commerce proxy forwards the current user’s bearer to FastAPI, which verifies identity and ownership for every operation. The web app returns safe errors and disables response caching for session, commerce and SSE data. Configure the canonical `TWIGGY_WEB_ORIGIN` at the HTTPS proxy and keep Groq, PostgreSQL and Supabase service-role credentials out of web configuration.

The Playwright auth fixture runs as an independent loopback-only test entry point with a disposable database. It exercises signup and login through the same Next handler, and the real backend validates signed fixture JWTs. The production factory exposes the normal provider integration. Browser CI uses deterministic model fixtures, with credential capture and browser videos disabled. [Web verification](p05-web.md)

P06 verifies city scoping and approval behavior through authenticated Genie and MCP calls. Only the authenticated profile selects the delivery city. Fixture-driven adversarial scenarios force unwanted model proposals while independently checking saved application state. The evaluation runner binds only to loopback and requires PostgreSQL named `twiggy_p06_*`. It retains source IDs, safe outcome codes and usage summaries in artifacts. The Groq credential, evaluator bearers, delivery details and raw tool arguments stay outside those artifacts. [Evaluation evidence](p06-report.md)

## Delivery location privacy

The delivery form requests browser location only after the user clicks Use my current location on a secure origin or localhost. It accepts an editable street address in either location mode. The form checks browser accuracy, and the authorized profile update validates the selected city's simulation area. With city-centre mode, the server chooses the coordinates and uses them for approximate ETA. Address verification and reverse geocoding are outside the simulation.

Coordinates stay inside the authenticated profile and checkout data flow. They are absent from the model context and image requests. The asset resolver loads local illustrative WebPs and uses canonical IDs only. An image is never evidence of ingredients or allergen safety. Browser artifacts use disposable fixture accounts and synthetic addresses.

## P06.6 admission and provider limits

Evaluator token creation requires the unchanged JSON contract, a body of at most 2,048 bytes, and admission under source, global-minute and global-day limits. Genie turns add principal, source and global limits. HTTP denials include `Retry-After`. If a provider quota is reached after a streaming turn has begun, Genie emits a structured SSE error with its retry interval. Normal REST/MCP commerce uses separate authorization and does not depend on provider quota. Use `twiggy.serve` to pin proxy trust. A direct caller's forwarding headers are ignored unless the immediate proxy is explicitly trusted. The hashed, time-scoped source bucket is rate-limit data and is not an anonymity guarantee.

Production uses the live provider only when explicitly configured. Evaluator credentials retain commerce access and paid model discovery is opt-in for their scope. Before a live provider call, a PostgreSQL transaction reserves a request, estimated tokens, optional estimated cost, and a short concurrency lease. The provider call itself holds no database transaction. A validated reply can reconcile measured token usage, releases the lease, and keeps the submitted request count. Cancellation, timeout and lost responses keep the conservative reservation and let the lease expire. This bounds starts across workers and restarts. UTC fixed windows allow bursts near a boundary, and an uncertain upstream call may outlive the local lease. Limits on any credential use outside Twiggy belong to the provider account. [Deployment limits and configuration](deployment.md)

Explicit coordinated allergen exclusions are extended deterministically and never override the authenticated profile. For ambiguous nuts the conversation waits for a specific answer. Checkout rechecks the cart and authoritative quote against the temporary restrictions before requesting approval. Typed tool results provide prices, availability and committed state. Genie uses model text only to recognize narrowly allowed clarification categories and writes the user-facing message from trusted outcomes. The listed-allergen warnings still cannot guarantee absence of real-world cross-contact.

P08.4 checkpoints all independently recognized restrictions before clarification. Conversation limits intersect with the authenticated profile and any active cart constraints during catalogue reads and writes. A model proposal cannot authorize order placement or relax those checks. Genie’s cancellation resolver validates an explicitly supplied identifier as one UUID before any write and requires a unique owned active order for an implicit target. A repeat of an already successful cancellation is idempotent and produces no additional lifecycle event. [Guardrail regressions](p084-adversarial-matrix.md)
