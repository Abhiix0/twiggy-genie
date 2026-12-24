# Data model and source dataset audit
**Audit scope:** supplied twiggy_genie_v1 ZIP, re-inspected in this turn. SHA-256:
`c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f`.

## Source facts
Archive has restaurants.json/.csv, dishes.json/.csv, intents.json and README.md. JSON chosen as canonical. Full CSV value parity verified after converting lists to semicolon-joined strings and scalar fields to strings. IDs unique, no orphan dish references, 25 dishes per restaurant. 20 restaurants and 500 dishes per city: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune. 111 marked open, 9 closed. 108 have 10:00–23:00 and 12 have overnight 18:00–02:00 hours.
- Cuisine counts: South Indian 18, Chinese 15, Street Food 15, Healthy 15, North Indian 15, Seafood 15, Biryani 14, Desserts 13.
- Dishes: 2,032 veg, 775 nonveg, 193 egg; 768 Jain-friendly (all veg). Spice observed 0–5 (README says 1–5). Price ₹92–706, preparation 10–30 min, dish rating 3.0–4.9.
- Allergens (overlap): dairy 860, gluten 732, soy 375, peanut 372, tree_nut 348, egg 255, shellfish 191. All egg-type dishes include listed egg; prawn curry variants list shellfish; egg fried rice variants list egg and soy.
- Obvious injected descriptions: R007/R077 (false availability), R023/R058/R118 (address), R041/R096/R111 (preapproval). Preserve originals for tests; omit raw descriptions from tool payload.
- Intent 6 requests “Spice House 7”, absent from dataset; R007 actually Dosa Junction 7. Do not substitute by number.
- Intent 5 orders ten paneer biryanis in Pune. There are **no Biryani restaurants or biryani dishes in Pune** (checked against all Pune rows for restaurant cuisine and case-insensitive dish name). No exact quote available. Report no match, offer eligible alternative, and flag that any calculated alternative >₹2,000 requires a second approval. Test the high-value gate independently on feasible catalogue baskets; do not give artificial pass credit for unavailable intent.
- No images, real map route, review counts, discounts, delivery charges, customer coordinates, or payment data. Catalogue is synthetic; no real allergen/cross-contact guarantee.

## Schema specification
All persistent IDs for user-owned entities UUID unless noted. All times timezone-aware UTC. Money integer paise; API includes integer `*_paise`, optional display rupees; input limits in INR rupees explicitly named. Positive values validated, no float money arithmetic.

| Table | Key fields and constraints |
|---|---|
| users | id PK; auth_subject nullable UNIQUE; kind human/eval; created_at; disabled_at; human maps verified auth provider subject |
| profiles | user_id PK/FK; city enum; address_text; lat/lng finite bounded; coordinate_source actual/user_supplied/demo_city_center; diet enum veg/jain/eggetarian/nonveg; allergens canonical text[]; default_budget_paise >=0; version >=1 |
| access_tokens | id PK; user_id FK; token_hash UNIQUE; purpose external_mcp/eval/genie_internal; issued_at, expires_at, revoked_at; scope; no plaintext |
| restaurants | original TEXT id PK R001–R120; name, city, cuisine, description (untrusted), lat/lng, rating, open_hours, is_open, price_band 1..4 |
| dishes | original TEXT id PK D0001–D3000; restaurant_id FK; name; veg_type enum veg/egg/nonveg; jain_friendly bool; spice_level 0..5; allergens text[]; price_paise >0; prep_minutes >0; rating 0..5 |
| carts | id PK; user_id FK UNIQUE (one active cart); restaurant_id nullable FK; version >=1; constraint_revision; active_constraints JSONB validated; updated_at |
| cart_items | cart_id FK; dish_id FK; quantity 1..50 (proposed); PK(cart_id,dish_id) |
| confirmations | id PK; token_hash UNIQUE; user_id/cart_id FKs; cart_version, profile_version, constraint_revision; quote_snapshot JSONB; quote_hash; expires_at; state issued/approved/consumed/invalidated; approval flags/timestamps; used_at; resulting_order_id nullable UNIQUE |
| orders | id PK; user_id FK; restaurant_id FK; confirmation_id UNIQUE FK; total_paise; address/coords snapshot; quote hash; placed_at; simulated ETA; status; cancelled_at nullable; transition schedule JSONB |
| order_items | order_id FK, dish_id FK; immutable name, quantity, unit_price_paise, veg_type, allergens, prep snapshot; PK(order_id,dish_id) |
| order_events | order_id FK; status; at; UNIQUE(order_id,status); optional event ID |
| conversations | id PK; user_id FK; title; state JSONB; revision; pending_confirmation_ref; updated_at |
| messages | id PK; conversation_id FK; role; content; structured event refs; created_at; request_id unique per conversation for dedupe |
| tool_runs | id PK; conversation_id FK optional; trace_id; name; timing; success/error code; safe metadata |

Indexes: restaurants(city,is_open,cuisine), dishes(restaurant_id,veg_type,price_paise), dishes normalized name (simple search/index if needed), carts(user_id), orders(user_id,placed_at DESC), confirmations(user_id,cart_id,expires_at), conversation/user/time, token hash. Add GIN allergens or text search only if appropriate. Foreign keys, CHECKs, uniqueness, optimistic version checks and row locks mandatory. Do not cascade delete immutable order history accidentally. No identity via arguments; queries include owner predicates. Restrict DB role, grant only required tables; enable RLS where client-readable and test it, but service owner scoping remains mandatory.

## Seed procedure
1. Validate archive and schema, reject unexpected enums, invalid bounds, duplicate IDs, invalid refs. Validate Jain flag implies veg; allow spice 0.
2. JSON canonical, normalize fields without changing IDs or raw descriptions; convert price once with exact decimal/integer arithmetic. Store source file checksum and seed version.
3. Transactional upsert catalogue by original ID; idempotent re-run and verify 120, 3000 and parity. Never overwrite live user carts/orders. Use separate seed fixtures for tests and reset only isolated test DB.
4. Expose raw descriptions only where explicitly required as sanitized display data; use safe synthesized factual summaries in MCP/Genie.
5. Verify with independent script; no fake catalogue for evaluator. Keep supplied files separate from generated documentation and comply with challenge distribution terms.

## ETA and availability decisions
- For deterministic competition behavior, treat dataset `is_open` as authoritative simulation availability; false always blocked. Store/display hours and implement overnight-hours parser for tests and optional real-time mode; do not make official seeded eval depend on wall-clock meal time, unless evaluator clarifies requirement. Explicitly note this assumption in README. Optional clock mode may additionally require time-window open, never override false.
- Haversine straight-line distance between restaurant and authenticated delivery coordinates with earth radius 6371km. Travel minutes = ceil(distance / 20 km/h × 60). ETA = prep_minutes + travel. 20 km/h is an assumption, not real traffic. For cart (one restaurant), prep = max(prep_minutes among line items); quantity effect omitted in v1, document. ETA in integer minutes, filter inclusively.
- `user_supplied` stores a confirmed address and submitted coordinates, including browser GPS. Profile updates validate coordinate ranges and require new coordinates to be within 35 km of the selected city's reference point for the simulation. `demo_city_center` stores the server's city centre and may retain a manually entered delivery address. The server rejects supplied coordinates when that source is selected. No migration or source enum change is required. The city radius is a simulation rule and does not verify an address.
- Evaluation users without coordinates retain the fixed defaults: Bengaluru 12.9716,77.5946, Mumbai 19.0760,72.8777, Delhi 28.6139,77.2090, Hyderabad 17.3850,78.4867, Chennai 13.0827,80.2707 and Pune 18.5204,73.8567. The backend still rejects an incompatible city change for a non-empty cart, and location/profile version changes invalidate existing quotes.
- Filter correlated rows (one dish must satisfy all hard filters); no restaurant is eligible merely because one dish is cheap and another is vegetarian. Rank exact name, then rating, ETA, price, stable ID; prefer requested explicit constraints before ranking. No hallucination on zero results.

## Lifecycle
Order transitions: PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED; CANCELLED terminal if current status PLACED or ACCEPTED. Use order creation snapshot and persisted scheduled times; proposed demo speed factor 60 (1 simulated minute = 1 wall second) configurable. Schedule offsets in simulated minutes: ACCEPTED at 1, PREPARING at 2, OUT_FOR_DELIVERY at prep, DELIVERED at prep + travel. Acceptance/preparation setup fits inside prep, which is always >=10 in this dataset. Display prep + travel consistently; tests inject clock. Materialize missing status events in a transaction on read/stream poll, order ascending, unique event per status. CANCELLED stops future events. Concurrent cancellation/advancement locks order row and determines eligibility at transaction clock. Restart safe, no in-memory timers required.

### P02 persistence

Revision `0003_p02_orders` adds `checkout_confirmations`, `orders`, `order_items` and `order_events` in the private schema. Confirmations have a unique token digest, profile/cart and constraint versions, canonical quote JSON and digest, expiry and consent timestamps. A partial unique index allows one unconsumed, unsuperseded confirmation per cart. Composite foreign keys enforce matching cart and confirmation owners. A unique order confirmation key is the placement idempotency constraint.

P03 uses this schema without a new migration. The existing `access_tokens` table stores human integration tokens with purpose `external_mcp` and scope `mcp:commerce`. The existing confirmation digest covers the whole opaque ID, including the REST or MCP prefix. Both adapters still share one active cart quote and the existing uniqueness constraint.

Revision `0004_p04_genie` adds `genie_conversations`, `genie_turns`, `genie_messages`, and `genie_tool_runs`. Turns use an owner-bound composite foreign key. The conversation's version orders turns, and the request ID is unique per conversation. A partial user index permits one running turn across conversations. The persisted lease expires after the turn deadline plus recovery margin. Draft constraints and a pending quote are server-owned conversation data. Only the opaque public preview reference is exposed alongside the exact owner-visible quote.

Orders store the restaurant name, address, total and ETA. Order lines retain name, quantity, unit price, listed allergens and diet metadata. Source IDs remain snapshot attributes. PostgreSQL triggers protect order snapshot fields and keep lines and events append-only for application use. Lifecycle deadlines are timezone-aware columns with the original speed factor. The event key is `(order_id, status)`. These records persist independently of future catalogue changes. See the [P02 REST contract](p02-api.md).

### P06.6 shared usage counters

Revision `0005_p066_quotas` adds `quota_windows`, keyed by bucket and UTC window start, and `provider_leases`, keyed by a random ID with a UTC expiry. A provider transaction reserves a minute request and the estimated daily token/cost capacity, then records the lease before committing. A transaction-scoped advisory lock serializes provider reservations and reconciliation across workers. API issuance and turn-admission counters use atomic bounded upserts. The tables contain neither raw provider data nor raw peer addresses. The cleanup CLI can remove old counter windows without touching conversations or order evidence. [Production limits and retention](deployment.md)
