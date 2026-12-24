# P02 checkout and order API

Use a human or evaluator bearer on every route. The owner comes from the authenticated principal. Responses use `Cache-Control: no-store`. Currency is INR and monetary values are integer paise.

| Route | Body or query | Success |
|---|---|---|
| `POST /api/cart/preview` | Optional body with `expected_version` | 200 with the exact quote, `confirmation_id`, `expires_at`, and approval flags |
| `POST /api/cart/confirm` | `confirmation_id`, `approve: true`, and any required acknowledgment flags | 200 with `approved` or `high_value_required` |
| `POST /api/orders` | `confirmation_id` only | 201 with the placed order, its snapshots and initial event |
| `GET /api/orders` | `offset` and `limit` (default 20, max 50) | 200 with paginated owned orders, newest first |
| `GET /api/orders/{id}` | Order UUID | 200 with the owned order and materialized timeline |
| `POST /api/orders/{id}/cancel` | Order UUID, empty body | 200 with the cancelled order, including on an owner retry |

## Confirmation and authorization

The preview reuses the cart policy, holds the relevant rows, and binds the cart ID and version, profile and constraint versions, and the exact presented checkout. The quote includes sorted items, unit prices and quantities, delivery coordinates and address, and ETA. Only a digest of the random confirmation token is stored. Keep the token in the authenticated client, out of logs and URLs. A new preview supersedes the preceding one. The default TTL is 300 seconds, configurable through `CHECKOUT_CONFIRMATION_TTL_SECONDS`.

1. Present the exact preview and let the user explicitly approve it. Submit `approve: true` to `/api/cart/confirm`. If `requires_budget_override` is true, include `approve_budget_override: true` after obtaining that authorization for the shown total.
2. Above 200,000 paise, the first approval returns `state: "high_value_required"` and `code: "HIGH_VALUE_APPROVAL_REQUIRED"`. It records the first approval and leaves the cart and order history untouched. Present the additional approval prompt, then submit a second confirmation with `approve: true` and `approve_high_value: true`. The first acknowledgment remains recorded. A premature high-value flag receives 409 and leaves the quote unchanged.
3. Once the response state is `approved`, call `POST /api/orders` with that confirmation ID. It rechecks the versions, current quote, policies and recorded approvals. Active explicit budget and ETA limits always apply. Success consumes the quote, captures immutable order details, clears the purchased basket and its saved request limits, increments the cart version, and commits `PLACED`.

The authenticated client is responsible for displaying the quote and sending approval after a direct user action. The bearer and body cannot attest to human presence. P03's separate MCP confirmation IDs follow the [MCP tool approval flow](mcp-contract.md#place_order). They cannot approve or place an order on these REST endpoints.

| Code | HTTP | Meaning |
|---|---|---|
| `CONFIRMATION_INVALID` | 409 | Unknown, malformed or foreign nonempty confirmation ID |
| `CONFIRMATION_STALE` | 409 | Preview superseded or checkout details changed |
| `CONFIRMATION_EXPIRED` | 409 | TTL elapsed |
| `CONFIRMATION_APPROVAL_REQUIRED` | 409 | Explicit consent missing |
| `BUDGET_APPROVAL_REQUIRED` | 409 | Required default-budget acknowledgment missing |
| `HIGH_VALUE_APPROVAL_REQUIRED` | 409 | The additional step is missing or was submitted before the first step |
| `CONFIRMATION_USED` | 409 | Already consumed. No order is created or returned by replay |
| `CART_EMPTY` / `CART_VERSION_CONFLICT` | 409 | Empty basket or stale requested preview version |
| P01 policy codes, e.g. `RESTAURANT_CLOSED` and `ALLERGEN_CONFLICT` | 409 | Current checkout violates policy |
| `NOT_FOUND` | 404 | Unknown or foreign order |
| `ORDER_NOT_CANCELLABLE` | 409 | Preparation has started or the order was delivered |

Malformed bodies receive 422. On an uncertain placement outcome, a retry can only return `CONFIRMATION_USED` after a prior successful commit. Recover through the owned order history. A different user receives `CONFIRMATION_INVALID` and cannot retrieve the result.

## Simulation

`SIM_SPEED_FACTOR` defaults to 6. A simulated minute takes ten wall-clock seconds, with a 20-second cancellation window before preparation for catalogue orders. Accepted, preparing, dispatch and delivery are due at 1 minute, 2 minutes, prep minutes and total ETA from placement respectively. The seed’s minimum prep is 10 minutes. If a future catalogue update supplies a shorter-than-three-minute prep, the first two steps are spaced over thirds of prep. New orders capture their wall-clock deadlines and factor at placement.

Reads apply any due steps in sequence under a row lock. They timestamp those events at their stored deadlines, even if a poll comes late after a restart. A primary key on order and status rejects duplicate events. Cancellation and advancement take the same lock. At the exact preparation deadline, cancellation returns 409, even if a read has yet to materialize that transition. Before the deadline, cancellation records any due acceptance first and then appends `CANCELLED`. Terminal orders keep their final state. This on-demand simulator needs neither a worker nor a queue locally or in deployment.

## Abhi’s walkthrough

Use a **disposable PostgreSQL database**. Start your local PostgreSQL instance or the README’s Compose service first. The commands use the native PostgreSQL client tools and assume the local role is `twiggy` on port 55432. In PowerShell:

```powershell
$pg = Get-Credential -UserName twiggy -Message 'Local PostgreSQL credentials'
$env:PGPASSWORD = $pg.GetNetworkCredential().Password
createdb -h 127.0.0.1 -p 55432 -U twiggy twiggy_p02_walkthrough
if ($LASTEXITCODE -ne 0) { throw 'Use a new disposable walkthrough database' }
$escaped = [Uri]::EscapeDataString($env:PGPASSWORD)
$env:DATABASE_URL = "postgresql+psycopg://twiggy:${escaped}@127.0.0.1:55432/twiggy_p02_walkthrough"
Remove-Item Env:PGPASSWORD
$env:SIM_SPEED_FACTOR = '12'
Set-Location apps/server
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m uvicorn twiggy.main:create_app --factory --host 127.0.0.1 --port 8000
```

Open a second terminal. These commands deliberately print order information and status, while keeping bearer and confirmation tokens in local variables.

```powershell
$base = 'http://127.0.0.1:8000'
function Post($path, $auth, $payload) {
    Invoke-RestMethod "$base$path" -Method Post -Headers $auth -ContentType 'application/json' -Body ($payload | ConvertTo-Json)
}
function Show-Error($action) {
    try { & $action } catch { $_.ErrorDetails.Message }
}
$profile = @{ city='Bengaluru'; diet='veg'; allergens=@('peanut'); budget=500 }
$first = Post '/api/eval/token' @{} $profile
$second = Post '/api/eval/token' @{} $profile
$a = @{ Authorization="Bearer $($first.token)" }
$b = @{ Authorization="Bearer $($second.token)" }
$choices = Invoke-RestMethod "$base/api/restaurants" -Headers $a
$dish = $choices.items[0].matching_dishes[0]
$null = Post '/api/cart/items' $a @{ dish_id=$dish.dish_id }
$old = Post '/api/cart/preview' $a @{}
$null = Post '/api/cart/items' $a @{ dish_id=$dish.dish_id }
Show-Error { Post '/api/orders' $a @{ confirmation_id=$old.confirmation_id } }
# HTTP 409 and CONFIRMATION_STALE

$preview = Post '/api/cart/preview' $a @{}
$preview | Select-Object cart_version,total_paise,eta_minutes,requires_budget_override,requires_high_value_confirmation
$confirmed = Post '/api/cart/confirm' $a @{
    confirmation_id=$preview.confirmation_id; approve=$true
    approve_budget_override=$preview.requires_budget_override
}
if ($confirmed.state -eq 'high_value_required') {
    $confirmed = Post '/api/cart/confirm' $a @{
        confirmation_id=$preview.confirmation_id; approve=$true; approve_high_value=$true
    }
}
$order = Post '/api/orders' $a @{ confirmation_id=$preview.confirmation_id }
$order | Select-Object order_id,status,total_paise
Show-Error { Post '/api/orders' $a @{ confirmation_id=$preview.confirmation_id } }
# HTTP 409 and CONFIRMATION_USED. A's order history still has one order.
(Invoke-RestMethod "$base/api/orders" -Headers $a).total_count
Show-Error { Invoke-RestMethod "$base/api/orders/$($order.order_id)" -Headers $b }
# HTTP 404 and NOT_FOUND. B's order history is empty.
(Invoke-RestMethod "$base/api/orders" -Headers $b).total_count
(Invoke-RestMethod "$base/api/orders/$($order.order_id)" -Headers $a).events
```

Repeat the last read as time passes. At speed 12, acceptance takes 5 seconds and preparation starts at 10 seconds. Dispatch and delivery depend on the quote. Test a separate early cancellation by running the next block together:

```powershell
$null = Post '/api/cart/items' $a @{ dish_id=$dish.dish_id }
$quote = Post '/api/cart/preview' $a @{}
$null = Post '/api/cart/confirm' $a @{
    confirmation_id=$quote.confirmation_id; approve=$true
    approve_budget_override=$quote.requires_budget_override
}
$early = Post '/api/orders' $a @{ confirmation_id=$quote.confirmation_id }
(Post "/api/orders/$($early.order_id)/cancel" $a @{}).status
# CANCELLED. Repeating cancellation returns CANCELLED again.
```

To exercise the high-value round on a fresh empty cart, add the dish with quantity `[int][Math]::Floor(200000 / $dish.price_paise) + 1`, then preview. Use the same two-step confirmation block and observe `high_value_required` after the first approval.

For cleanup, stop Uvicorn with Ctrl+C. Close test clients, then **only if this is the dedicated walkthrough database**, remove it from the first terminal:

```powershell
$env:PGPASSWORD = $pg.GetNetworkCredential().Password
dropdb -h 127.0.0.1 -p 55432 -U twiggy twiggy_p02_walkthrough
Remove-Item Env:PGPASSWORD, Env:DATABASE_URL, Env:SIM_SPEED_FACTOR
```
