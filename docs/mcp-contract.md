# Twiggy MCP and integration contract

P03 implements the repository's competition contract for the exact endpoint, bearer authentication, eight mandatory tool names, evaluator token shape, and confirmation workflow. The private brief remains unavailable in this workspace. The Python SDK publishes the implemented JSON Schemas in `tools/list`.

## 1. Transport and authentication
- `https://<backend>/mcp` exact path, remote Streamable HTTP, official Python SDK, JSON-RPC MCP protocol (not a hand-rolled REST endpoint).
- Authorization: Bearer <token> on initialize, discovery, each invocation and applicable stream requests. Validate token before tool access, expiration/revocation and scope. No token in URL, LLM args, logs or tool payload.
- Stateless transport uses the official Python SDK 2.4.1 and the parent FastAPI lifespan. Legacy `2025-11-25` requests negotiate through `initialize` and use SSE on POST. The SDK's `2026-07-28` transport uses a versioned per-request envelope and returns JSON for short commerce calls. No session ID is issued. Requests carrying one receive HTTP 400 after authentication. There is no resumable event stream or standalone subscription for these tools.
- Set `MCP_ALLOWED_HOSTS` and `MCP_ALLOWED_ORIGINS` as JSON lists. Absent Origin is valid for non-browser clients. Present Origin must match the allowlist. Legacy clients should accept both `application/json` and `text/event-stream`. The request body is capped at 64 KiB.
- All profile/cart/order operations resolve current principal from bearer. Tool schemas never accept user_id, caller prices, addresses, or override diet/allergens.
- Invalid or revoked credentials return HTTP 401 with `WWW-Authenticate: Bearer`. Malformed envelopes and unknown tool names are SDK protocol errors. Known tools with invalid arguments return an `isError` result with `VALIDATION_ERROR`. Transport and tool responses disable caching.
- The bearer can be an evaluator token, a supported signed Supabase access token, or a `tg_mcp_` token issued to a signed-in human. Clients must support configuring the Authorization header directly. OAuth discovery and browser CORS preflight are outside this contract.
 
## 2. Eval token (mandatory REST)
```http
POST /api/eval/token
Content-Type: application/json

{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```
- `diet`: veg | jain | eggetarian | nonveg; allergens list normalized against seven known labels; city one of six supported; budget integer rupees >=0 (accept omitted budget default 500 for provided intents that lack it; documented). Unknown values reject with 422; each successful request creates fresh UUID principal, profile, demo address/coordinates, empty cart; no real email/phone.
- The endpoint accepts up to 2,048 bytes and returns `429` with `Retry-After` if issuance is temporarily limited. It requires neither Supabase signup nor a shared evaluator credential. Live Genie may be disabled for evaluator tokens while authenticated MCP commerce stays available.
- Return HTTP 201 with `{"token":"<opaque high-entropy bearer>"}`. Default TTL is 24 hours, configurable. Tokens are hashed at rest and resolve only the evaluator's own principal. Evaluators cannot issue human integration tokens.
- README example:
```bash
curl -sS -X POST "$BASE/api/eval/token" \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```
Human integration token endpoints require the signed Supabase bearer. `POST /api/mcp/tokens` returns 201 with `token_id` (UUID), `token` (shown once), and `expires_at` (UTC). The issued token expires in 30 days and works only at `/mcp` as the same human principal. `DELETE /api/mcp/tokens/{id}` revokes an active owned integration token and returns 204. Missing, foreign, and already-revoked IDs return 404. Set up a profile through the existing human REST routes before using commerce.

## 3. Schema conventions
All inputs use strict Pydantic models and forbid extra fields. The tool list advertises a JSON Schema for each input and a root object schema for each output. The output schema validates success and failure independently and shares their definitions at the root. Typed result envelope:
```json
{"ok":true,"data":{},"trace_id":"uuid"}
```
```json
{"ok":false,"error":{"code":"DIET_VIOLATION","message":"This dish conflicts with your profile.","details":{}},"trace_id":"uuid"}
```
MCP structuredContent and text content consistent; error flagged isError where appropriate; ensure evaluator can access data including confirmation_id. No role/instruction text in catalogue. Responses include original IDs and integer money; `price` (rupees) alongside canonical `price_paise` for intuitive callers, consistent totals. Types below use optional '?' and symbolic types. Enum strings: Diet as above, VegType veg|egg|nonveg; Allergen dairy|gluten|soy|peanut|tree_nut|egg|shellfish; Cuisine from dataset; city from dataset. IDs validated as bounded strings, exact original IDs, unknown → NOT_FOUND. Page limit 1..50 (default 20), offset >=0.

SDK tool annotations describe effects for clients. Tracking can persist due events, and previewing supersedes a previous quote. Authorization and policy checks run in the shared services independently of these annotations.

### Shared result shapes
- Restaurant {restaurant_id, name, city, cuisine, rating, is_open, open_hours, price_band, distance_km, eligible_dish_count, min_price, min_price_paise, min_eta_minutes, matching_dishes: DishSummary[]}. Matching list capped at three. Use `get_menu` for a full page.
- DishSummary {dish_id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens[], price, price_paise, prep_minutes, eta_minutes, rating, available, constraint_match}. No raw free-text instructions.

`constraint_match` describes dish-level eligibility for the active diet, listed allergen exclusions, per-item price, delivery ETA and other catalogue filters. `available` reports restaurant availability separately. Browse results can include dishes that would exceed the basket's hard total when added. Cart mutations check the resulting basket at current prices, and preview and placement revalidate it.
- Cart {cart_id, version, constraint_revision, restaurant_id|null, items:[{dish: DishSummary, quantity, line_total_paise}], total_paise, total (rupees), default_budget_paise, request_budget_paise|null, budget_remaining_paise, eta_minutes|null, active_constraints, checks:[{code,passed,message}], requires_budget_override, requires_high_value_confirmation, currency:"INR"}.
- Preview includes `confirmation_id`, UTC `expires_at`, cart ID and version, profile version and restrictions, constraint revision and values, restaurant ID and name, delivery address and coordinate source, item snapshots, total and default budget in paise, prep/travel/ETA minutes, checks, both approval flags, and INR currency. Display the address in trusted client UI and keep it out of model context.
- Order includes `order_id`, restaurant ID and name, delivery address snapshot, status, item snapshots, `total_paise`, `eta_minutes`, `remaining_minutes`, `created_at`, `events:[{status,at}]`, `cancellable`, `simulated:true` and INR currency.
- Quote and order item snapshots include dish ID, name, quantity, unit price and line total in paise, prep time, diet classification, Jain compatibility, and allergen labels.
- Paginated<T> {items:T[], total_count, limit, offset, has_more}.

## 4. Eight required tools
### search_restaurants
Input:
```text
city?: City               # defaults profile.city; different city rejected
query?: string            # restaurant or dish name, max 120
cuisine?: Cuisine
diet?: Diet               # additional restriction, cannot loosen profile
veg_only?: boolean        # compatibility convenience; true tightens only
exclude_allergens?: Allergen[]
max_price?: int           # unit dish rupees; >=0
min_rating?: number       # restaurant rating >=0 <=5
min_dish_rating?: number
max_eta_minutes?: int
min_spice_level?: int      # 0..5
max_spice_level?: int
limit?: int
offset?: int
```
Return Paginated<Restaurant>, only matching eligible dishes correlated with all filters, open according to simulation and city. No hard-coded restaurant matches. Read-only filters do not mutate profile/cart. Named query match against restaurant name/id, dish names; don't infer from suffix alone.

### get_menu
Input: `restaurant_id: string`, optional `query, diet, veg_only, exclude_allergens, max_price, min_dish_rating,max_eta_minutes,min_spice_level,max_spice_level, limit, offset` same meanings. Return {restaurant, menu:Paginated<DishSummary>}. Safe default excludes diet/allergen conflicts from recommendations; public manual menu may show unavailable rows with disabled actions; closed restaurant may be viewed, available=false. Foreign city unavailable. Filtered query with no matches returns empty page, not fabricated alternatives.

### add_to_cart
Input: `dish_id:string, quantity?:int=1, expected_version?:int, max_total?:int, exclude_allergens?:Allergen[], diet?:Diet, max_eta_minutes?:int`. Quantity increment semantics; max_total in rupees, persisted active explicit cap if supplied, cannot silently loosen existing cap. Optional dietary/allergen restrictions tighten current cart. All explicit cart constraints apply to proposed whole cart. If existing line + increment >50 reject; restaurant mismatch returns CART_RESTAURANT_CONFLICT, no implicit cart clearing. Dish availability, price, diet, allergens, ETA, explicit cap checked before commit; total above default budget allowed as draft marked needs approval, never place without approved exception. Return Cart.

### view_cart
Input: object with no fields. Return Cart including validation state, latest versions, and `active_constraints`. This read leaves the cart unchanged.

### preview_order
Input supports optional `expected_version:int`. Returns the exact quote, including delivery address and coordinate source, plus an opaque `confirmation_id` and expiration. The default expiry is five minutes. The quote binds owner, cart and profile versions, active constraints, and details including item prices, total and ETA. A new preview supersedes the previous preview for the cart, including when it came from REST. No order or approval is created.

### place_order
Input `confirmation_id:string`, optional `approve_budget_override:boolean=false, approve_high_value:boolean=false`.
An ordinary call with a valid MCP preview is protocol-level authorization. When the quote flags a default-budget excess, the first call must include `approve_budget_override: true`. Above ₹2,000 the first otherwise valid call with the high-value flag omitted or false returns the structured `HIGH_VALUE_APPROVAL_REQUIRED` tool error and records the initial acknowledgment. The cart and order history stay intact. After obtaining separate client-side approval, call again with the same ID and `approve_high_value: true`. The recorded budget acknowledgment carries forward. A premature high-value flag fails without recording consent. The hard budget or ETA cap and all other policies always apply. Replays return `CONFIRMATION_USED` without an order payload.

The external client must present the full quote and obtain direct human approval. Bearer requests and flags provide protocol evidence only. Genie records direct user approval in application-owned state and invokes placement over MCP from application code. [Genie approval flow](genie-api.md#approval-and-recovery)

### track_order
Input `order_id:string`. Return Order, materialize due lifecycle steps, own user only, 404-like NOT_FOUND for foreign IDs. Optional Genie designation “latest order” resolved from authenticated context/history, not guessed UUID.

### cancel_order
Input `order_id:string`. Return Order with CANCELLED if still PLACED/ACCEPTED, or existing cancellation idempotent response. PREPARING and later returns ORDER_NOT_CANCELLABLE. No real refund.

Both adapters reuse quote locking, policy and consent checks, and atomic placement. MCP IDs begin `tg_mcp_confirm_`. REST confirmations have their existing opaque prefix and still require explicit approval through their own endpoint. The full token is hashed, so changing the prefix cannot translate an ID. [Direct-client REST flow](p02-api.md#confirmation-and-authorization)

## 5. Extension tools for multi-turn

P08.3 adds `list_orders`, a read-only extension with optional `limit` and `offset` inputs. It returns a typed page of recent simulated orders for the authenticated caller using the same scoped history service as the web app. Genie uses it for recent-order summaries and compatible alternatives from a previous restaurant. The eight required tool schemas remain compatible.

P08.5 adds the read-only `meal_recommendations` tool. It accepts the catalogue filters, optional `period` (`breakfast`, `lunch`, `evening`, `dinner`, `late_night`), `max_total` in whole rupees, `portions` and a result `limit` of one to six. The typed result has the active period, `items`, owned `favourites`, `matched_period` and an eligible `usual_id` when there is a unique preference. Each result includes current canonical pricing, diet and allergen labels, restaurant and delivery ETA. Genie calls this tool deterministically. Order-tracking SSE is a separate authenticated REST route, while MCP clients continue to use `track_order`.

The following four cart edits complete the six extensions. Both supported modes expose 14 tools including the mandatory eight.
- `update_cart_item(dish_id, quantity, expected_version?)`: absolute quantity 1..50, use remove tool for zero. Returns Cart; full revalidation.
- `remove_from_cart(dish_id, expected_version?)`: removes existing line, returns Cart; clears restaurant on empty; invalidates preview.
- `replace_cart_item(old_dish_id, new_dish_id, quantity?, expected_version?)`: atomic same-restaurant swap; existing quantity default; validate proposed basket, rollback if invalid.
- `clear_cart(expected_version?)`: only on explicit user intent in Genie; returns Cart, clears active constraints only after direct authorized reset. External client responsible for consent. 

Update and replace also accept the optional tightening arguments from `add_to_cart`. Cart writes use an optional `expected_version` to reject stale clients. `clear_cart` is the only explicit reset exposed by MCP. P04 will own any further conversation-based constraint changes.

P08.6 adds optional `max_unit_price` in whole rupees to add, update and replace. It tightens the maximum canonical price per dish independently of `max_total`. Cart and quote snapshots include `max_unit_price_paise` when the cap is active. Browse through meal recommendations can use `dish_query` to match dish names or exact dish IDs without matching a restaurant name alone. Existing call shapes remain valid.

## 6. Stable error vocabulary
| Code | Meaning |
|---|---|
| UNAUTHENTICATED / FORBIDDEN | invalid credentials/scope |
| SESSION_UNSUPPORTED | HTTP 400 for an incoming MCP session ID |
| NOT_FOUND | missing or foreign resource |
| VALIDATION_ERROR | malformed args or unsupported enums |
| DIET_VIOLATION / ALLERGEN_CONFLICT | incompatible item |
| RESTAURANT_CLOSED / CITY_MISMATCH | cannot order |
| CART_RESTAURANT_CONFLICT | existing basket different restaurant |
| CART_VERSION_CONFLICT | refresh current cart |
| CART_EMPTY / QUANTITY_LIMIT | invalid basket |
| REQUEST_BUDGET_EXCEEDED / ETA_EXCEEDED | active hard restriction |
| BUDGET_APPROVAL_REQUIRED / HIGH_VALUE_APPROVAL_REQUIRED | preview requires explicit exception/challenge |
| CONFIRMATION_INVALID / CONFIRMATION_EXPIRED / CONFIRMATION_STALE / CONFIRMATION_USED | re-preview or check existing order |
| ORDER_NOT_CANCELLABLE | terminal/late status |
| RATE_LIMITED / SERVICE_UNAVAILABLE | request limit or transient dependency failure |
| INTERNAL_ERROR | unexpected server failure with a trace ID for log correlation |
Never expose stack traces, raw SQL, foreign data or tokens.

## 7. Verification

The P08.4 model-facing schema projection is internal to Genie. The official `tools/list` contract still exposes the full 13 typed tools. The catalogue matrix uses the SDK over loopback for all 96 city/cuisine/filter combinations and every seeded menu. The cancellation tool still validates ownership and the order’s stored preparation deadline within the transaction. [P08.4 traceability](p084-adversarial-matrix.md)

Use the [local and external-client walkthrough](p03-mcp.md) and the [P03 phase report](p03-report.md). Public-origin verification remains open.
