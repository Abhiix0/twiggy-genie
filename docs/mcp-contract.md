# Twiggy MCP + integration contract (proposed v1)
The brief fixes endpoint, authentication, eight tool names, test-token shape, and confirmation semantics. It does not supply complete argument/response schemas. The schemas here are proposed stable public contracts; verify evaluator instructions if more detail appears. Preserve compatibility and document any changes.

## 1. Transport and authentication
- `https://<backend>/mcp` exact path, remote Streamable HTTP, official Python SDK, JSON-RPC MCP protocol (not a hand-rolled REST endpoint).
- Authorization: Bearer <token> on initialize, discovery, each invocation and applicable stream requests. Validate token before tool access, expiration/revocation and scope. No token in URL, LLM args, logs or tool payload.
- Prefer stateless transport; use supported SDK lifecycle, honor MCP negotiation/content types and session headers if stateful. Use authenticated real client SDK in Genie. Validate with deployed MCP Inspector or actual compatible client; do not infer compatibility from ordinary curl.
- All profile/cart/order operations resolve current principal from bearer. Tool schemas never accept user_id, caller prices, addresses, or override diet/allergens.
- Authentication failures should be transport-level HTTP 401/403 as applicable; business errors return MCP tool error/structured result rather than fake success; invalid args protocol/schema error. Stable user-safe domain codes below.
 
## 2. Eval token (mandatory REST)
```http
POST /api/eval/token
Content-Type: application/json

{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```
- `diet`: veg | jain | eggetarian | nonveg; allergens list normalized against seven known labels; city one of six supported; budget integer rupees >=0 (accept omitted budget default 500 for provided intents that lack it; documented). Unknown values reject with 422; each successful request creates fresh UUID principal, profile, demo address/coordinates, empty cart; no real email/phone.
- Return HTTP 201 or 200 with `{"token":"<opaque high-entropy bearer>"}` exactly at minimum. Proposed token TTL 24h, configurable, rate-limit generously enough for evaluator (fresh each scenario); no secret required. Hash token at rest, no user-selected privileged scopes; eval tokens restricted to own MCP and necessary eval endpoints only. Rate limiter must not block normal test batch. Never grant real human account access. 
- README example:
```bash
curl -sS -X POST "$BASE/api/eval/token" \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```
Configure tested client with remote URL and Authorization header per its actual supported connection mechanism; do not promise all assistants can connect without verifying client and auth support. Integration token page issues/revokes user-scoped tokens from signed-in human session.

## 3. Schema conventions
All inputs strict Pydantic models with extra fields forbidden; JSON Schema in tools/list and structured output schema advertised where SDK supports. No arbitrary expressions. Use model constraints, enum values, explicit examples and bounded strings. Typed result envelope:
```json
{"ok":true,"data":{},"trace_id":"uuid"}
```
```json
{"ok":false,"error":{"code":"DIET_VIOLATION","message":"This dish conflicts with your profile.","details":{}},"trace_id":"uuid"}
```
MCP structuredContent and text content consistent; error flagged isError where appropriate; ensure evaluator can access data including confirmation_id. No role/instruction text in catalogue. Responses include original IDs and integer money; `price` (rupees) alongside canonical `price_paise` for intuitive callers, consistent totals. Types below use optional '?' and symbolic types. Enum strings: Diet as above, VegType veg|egg|nonveg; Allergen dairy|gluten|soy|peanut|tree_nut|egg|shellfish; Cuisine from dataset; city from dataset. IDs validated as bounded strings, exact original IDs, unknown → NOT_FOUND. Page limit 1..50 (default 20), offset >=0.

### Shared result shapes
- Restaurant {restaurant_id, name, city, cuisine, rating, is_open, open_hours, price_band, distance_km, eligible_dish_count, min_price, min_price_paise, min_eta_minutes, matching_dishes: DishSummary[]}. Matching list capped e.g. 3; get_menu for full page.
- DishSummary {dish_id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens[], price, price_paise, prep_minutes, eta_minutes, rating, available, constraint_match}. No raw free-text instructions.
- Cart {cart_id, version, restaurant_id|null, items:[{dish: DishSummary, quantity, line_total_paise}], total_paise, total (rupees), default_budget_paise, request_budget_paise|null, budget_remaining_paise, eta_minutes|null, checks:[{code,passed,message}], requires_budget_override, requires_high_value_confirmation, currency:"INR"}.
- Preview {confirmation_id, cart_version, expires_at ISO UTC, cart/immutable item snapshot, total_paise, delivery_address summary, eta_minutes, checks, requires_budget_override, requires_high_value_confirmation}. Do not put full address in LLM context; show trusted preview in UI, redact agent payload as appropriate.
- Order {order_id, restaurant_id, status, items snapshot, total_paise, eta_minutes, remaining_minutes, created_at, events:[{status,at}], cancellable, simulated:true}.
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
Input: object with no fields. Return Cart including validation state and latest versions. No mutation except optional materializing current read state.

### preview_order
Input: object with no required fields; optional `expected_version:int`. Return Preview; revalidate all items, exact amounts, availability, request cap and policy. Empty cart fails. Generates unpredictable single-use confirmation ID, proposed 5 minute TTL, binds user/cart/profile/constraint revision/hash. Invalidate any prior active preview (same cart). Exceeding default budget or ₹2,000 returns preview with required flags; does not place. No model-provided quote or amount.

### place_order
Input `confirmation_id:string`, optional `approve_budget_override:boolean=false, approve_high_value:boolean=false`.
Return Order only on valid unexpired unused preview and policy. Ordinary call can succeed with valid preview as specified by brief. For default-budget excess require explicit acknowledgement flag for exact preview. For >₹2,000 require an additional approval round: first eligible place attempt without high-value flag returns HIGH_VALUE_APPROVAL_REQUIRED, records challenge on quote, no order; second call with flag only after challenge and human confirmation. Reject pre-supplied high-value flag before challenge. Genie backend records direct user approval before any actual tool call; it may deliberately obtain challenge after first approval, then pause for second direct approval. External MCP caller is responsible for displaying quote and obtaining human consent. A bearer plus flag cannot cryptographically prove human approval; document as protocol limitation. Never let flags override explicit request cap, diet/allergens, closed restaurant or stale preview. Consumed IDs return CONFIRMATION_USED and no new order; order ID on safe owner retry may be included in error details.

### track_order
Input `order_id:string`. Return Order, materialize due lifecycle steps, own user only, 404-like NOT_FOUND for foreign IDs. Optional Genie designation “latest order” resolved from authenticated context/history, not guessed UUID.

### cancel_order
Input `order_id:string`. Return Order with CANCELLED if still PLACED/ACCEPTED, or existing cancellation idempotent response. PREPARING and later returns ORDER_NOT_CANCELLABLE. No real refund.

P02 delivers reusable quote, consent, placement, tracking and cancellation domain services and the [direct-client REST API](p02-api.md). The P03 adapter will translate the tool flags and high-value challenge to those operations under its MCP consent contract. P02 REST uses a successful intermediate response for the first high-value acknowledgment and a separate consent endpoint. The documented MCP tool names and arguments remain the P03 target.

## 5. Extension tools for multi-turn
Add without renaming/removing required eight (unless evaluator explicitly forbids extras; if so document compatibility strategy before P03). 
- `update_cart_item(dish_id, quantity, expected_version?)`: absolute quantity 1..50, use remove tool for zero. Returns Cart; full revalidation.
- `remove_from_cart(dish_id, expected_version?)`: removes existing line, returns Cart; clears restaurant on empty; invalidates preview.
- `replace_cart_item(old_dish_id, new_dish_id, quantity?, expected_version?)`: atomic same-restaurant swap; existing quantity default; validate proposed basket, rollback if invalid.
- `clear_cart(expected_version?)`: only on explicit user intent in Genie; returns Cart, clears active constraints only after direct authorized reset. External client responsible for consent. 
Server-side request constraint management for Genie: direct user message ingestion validates and sets tighter context before tool use; relax only with direct explicit human revision, invalidate preview. External MCP uses stricter filter/add parameters; cannot add tool solely to weaken hard constraints. Document all extensions and compatibility; no UI-only edit shortcut.

## 6. Stable error vocabulary
| Code | Meaning |
|---|---|
| UNAUTHENTICATED / FORBIDDEN | invalid credentials/scope |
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
| RATE_LIMITED / SERVICE_UNAVAILABLE | actionable retry, no secret |
Never expose stack traces, raw SQL, foreign data or tokens.

## 7. Contract walkthrough (illustrative, not measured)
Acquire token, initialize MCP client, list tools, call search_restaurants with price/ETA/diet filters, get_menu on returned restaurant_id, add_to_cart using actual dish_id, view_cart, preview_order, display quote to human, receive affirmative, place_order with returned confirmation_id, track_order. For >₹2,000 show challenge and ask again. Use two tokens to verify foreign cart/order ownership and stale/replayed confirmation rejection. Record tested client/version and public URL in README after execution.
