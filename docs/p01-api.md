# P01 commerce API and acceptance walkthrough

## Routes

| Method and path | Credentials | Behavior |
|---|---|---|
| `POST /api/eval/token` | Public, rate-limited | Accepts `diet`, `allergens`, `city`, and optional integer `budget` in rupees, default 500. Returns HTTP 201 with `{"token":"…"}`. Every call starts a fresh profile and empty cart. |
| `GET /api/profile` | Human or evaluator | Return the caller’s delivery location, preferences and profile version. |
| `PATCH /api/profile` | Human | Provision or update the caller’s profile. Optionally checks `expected_version` against the profile version. Revalidates the current cart before committing. |
| `GET /api/restaurants` | Human or evaluator | Search open restaurants in the profile city with correlated dish filters. |
| `GET /api/restaurants/{id}/menu` | Human or evaluator | Return the same-city menu for an original restaurant ID. Eligible items in closed menus have `available: false`. |
| `GET /api/cart` | Human or evaluator | Return the caller’s cart, constraint checks and draft flags. |
| `POST /api/cart/items` | Human or evaluator | Add `dish_id` with `quantity` default 1. Adding again increments. |
| `PATCH /api/cart/items/{dish_id}` | Human or evaluator | Set an existing line to absolute `quantity`. |
| `DELETE /api/cart/items/{dish_id}` | Human or evaluator | Remove one line. Accepts `expected_version` as a query parameter. |
| `POST /api/cart/replace` | Human or evaluator | Replace `old_dish_id` with `new_dish_id` from the same restaurant. Omitted quantity uses the old line’s quantity. If the destination already has a line, the replacement quantity is added to it. |
| `DELETE /api/cart` | Human or evaluator | Explicitly clear the cart and reset request constraints. Accepts `expected_version` as a query parameter. |

The commerce routes use the standard bearer header. Errors retain `error.code`, `error.message`, `error.details` and `trace_id`. Authentication failures are 401, evaluator profile edits are 403, validation failures are 422, and valid requests conflicting with cart policy return 409. Exact IDs outside the caller’s visibility return 404. Responses use `Cache-Control: no-store`.

## Request and response details

- Search and menu accept `city`, `query` for name or original ID, `cuisine`, `diet`, `veg_only`, repeated `exclude_allergens`, `max_price` in rupees, `min_rating`, `min_dish_rating`, `min_spice_level`, `max_spice_level`, `max_eta_minutes`, `limit` and `offset`. They apply every dish filter to the same dish and sort with stable ID tie-breaking. Existing cart diet, allergen and ETA constraints also tighten discovery. The basket cap is evaluated over the cart, while `max_price` filters individual dishes.
- Add, set and replace accept `expected_version` plus optional `max_total` in rupees, `max_eta_minutes`, `diet` and `exclude_allergens`. Constraints can only become more restrictive on these operations and persist even after removing the final line. An explicit clear resets the constraints. Per-line quantities are 1–50, with a total cap of 100 units.
- Money fields in responses are integer paise. `budget_remaining_paise` uses the active hard cap when one exists and otherwise uses the profile default. Default-budget overage and totals strictly above 200,000 paise are informational draft flags for P02. The ETA uses the maximum line prep time plus travel at a simulated 20 km/h. Availability follows the catalogue’s `is_open` flag.
- The first human profile PATCH requires `city`, `diet` and `coordinate_source`. With `user_supplied`, send `address_text`, `lat` and `lng` together. With `demo_city_center`, the server supplies coordinates and labels them as a simulation. `allergens` and integer `default_budget` in rupees are optional. An incompatible profile change returns `PROFILE_CART_CONFLICT` with the policy reason.

## Try the evaluator path

Start the migrated and seeded server using the root README. In PowerShell:

```powershell
$base = 'http://127.0.0.1:8000'
$inputProfile = @{ city='Bengaluru'; diet='veg'; allergens=@('peanut'); budget=500 }
$evalRequest = @{ Method='Post'; Uri="$base/api/eval/token"; ContentType='application/json'; Body=($inputProfile | ConvertTo-Json) }
$first = Invoke-RestMethod @evalRequest
$second = Invoke-RestMethod @evalRequest
$auth = @{ Authorization="Bearer $($first.token)" }
$otherAuth = @{ Authorization="Bearer $($second.token)" }
$results = Invoke-RestMethod "$base/api/restaurants?limit=5" -Headers $auth
$firstCart = Invoke-RestMethod "$base/api/cart" -Headers $auth
$selected = $results.items[0].matching_dishes[0]
$request = @{ dish_id=$selected.dish_id; quantity=1; expected_version=$firstCart.version }
$added = Invoke-RestMethod "$base/api/cart/items" -Method Post -Headers $auth -ContentType 'application/json' -Body ($request | ConvertTo-Json)
$otherCart = Invoke-RestMethod "$base/api/cart" -Headers $otherAuth
$added | Select-Object cart_id,version,total_paise,eta_minutes
$otherCart | Select-Object cart_id,version,items
```

Verify distinct cart IDs and an empty second cart. Replay the first add with its original `expected_version` to see 409 `CART_VERSION_CONFLICT`. Use `DELETE /api/cart?expected_version=…` with the latest version for an explicit reset. Searching for `Spice House 7` returns no restaurants. Look for the simulation label in `GET /api/profile`.

For a human check, set `SUPABASE_URL` and use a short-lived authenticated access token issued by that project using asymmetric signing keys. Keep the token in a local shell variable. A successful valid PATCH creates the internal user mapping, profile and cart together. Test the same endpoint with an evaluator bearer to verify the 403 response.

For backend integration tests, point both `P00_TEST_DATABASE_URL` and `P01_TEST_DATABASE_URL` at the same isolated, migrated, seeded PostgreSQL DB. Run `uv run --locked pytest` from `apps/server`.
