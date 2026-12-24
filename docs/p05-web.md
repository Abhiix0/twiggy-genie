# P05 web application and acceptance

For the current location form, canonical imagery and responsive browser evidence, see [P06.5 visual polish and acceptance](p065-report.md).

## Configure a local installation

Start FastAPI and seed a dedicated PostgreSQL database as described in the [root README](../README.md). Supabase human authentication requires an email-enabled project with asymmetric JWT signing keys. Configure `SUPABASE_URL` in the ignored root `.env`. Use the same HTTPS project URL, plus its publishable key, in the ignored `apps/web/.env.local`.

```dotenv
TWIGGY_SUPABASE_URL=https://YOUR_PROJECT.supabase.co
TWIGGY_SUPABASE_PUBLISHABLE_KEY=YOUR_PUBLISHABLE_KEY
TWIGGY_WEB_ORIGIN=http://127.0.0.1:3000
TWIGGY_BACKEND_ORIGIN=http://127.0.0.1:8000
TWIGGY_PUBLIC_MCP_URL=http://127.0.0.1:8000/mcp
```

Add `http://127.0.0.1:3000/auth/callback` to the project's redirect allowlist and launch `npm run dev` from `apps/web`. Use the same browser origin throughout a test. Hosted signup may ask the user to open a confirmation email. Test with disposable accounts. Set the canonical HTTPS web origin in production so the mutation-origin check and Secure cookies agree with the reverse proxy. Groq and database credentials belong only in the backend environment.

## Route and API inventory

| Web route | Actions and API use |
| --- | --- |
| `/login`, `/signup`, `/auth/callback` | Sign in, create an account, and exchange the email callback code using Supabase SSR. `GET /api/session` restores the session. `POST /api/session` handles login, signup and logout. |
| `/onboarding`, `/profile` | `GET/PATCH /api/profile` read and save the city, diet, allergens, default budget and optional address with coordinates. Simulated city centres and user-supplied coordinates are labelled. A rejected profile change points to the existing cart for resolution. |
| `/` | `GET /api/restaurants` queries cuisine, restaurant or dish name, diet, price, rating and ETA with pagination. A current order summary comes from `GET /api/orders`. |
| `/restaurants/[id]` | `GET /api/restaurants/{id}/menu` returns the real menu. Filter controls add dish name, diet, price, rating, ETA and spice range. Add controls call `POST /api/cart/items`. |
| `/cart` and cart sheet | `GET /api/cart`, `PATCH/DELETE /api/cart/items/{id}`, and `DELETE /api/cart` read, change and explicitly clear the cart. Manual checkout uses `POST /api/cart/preview`, `/api/cart/confirm`, and `/api/orders`. |
| `/genie` | `GET/POST /api/genie/conversations` list and create. The conversation detail GET restores messages, tool traces and pending consent. `POST .../messages` or `POST .../approve` opens a stream. `POST .../turns/{id}/cancel` requests cancellation. |
| `/orders`, `/orders/[id]` | `GET /api/orders` and `/api/orders/{id}` power history and tracking. `POST /api/orders/{id}/cancel` requests cancellation. Reorder starts from an empty cart and adds each line through current menu/cart validation. If a line fails, the interface points to the cart to review any lines already added. |
| `/settings/connect` | MCP URL, Streamable HTTP setup, tool list, placeholder client configuration and human-scoped token issue/revoke via `POST /api/mcp/tokens` and `DELETE /api/mcp/tokens/{id}`. Copy a newly issued token to the client once and store it securely. Keep its token ID for later revocation. |

Browser commerce requests use `/api/commerce/...` at the Next web origin. The route handler matches the verb and path against an allowlist, reads the server-held Supabase session and passes its access token only to the configured FastAPI origin. FastAPI checks the JWT and authorizes all reads and writes. The cart provider uses the latest server version for writes and refreshes state on version conflicts or transport failures. A restaurant conflict offers an explicit clear action and leaves the next add up to the user.

The Genie stream parser buffers incomplete frames and UTF-8 sequences, rejects mismatched conversation or turn IDs, and validates event payloads. UI state handles typed text, tool progress, recommendation, cart, consent, order, error and completion events. On cancellation, disconnect or switching conversations, it aborts the request and reloads authoritative state. Recommendation cards reflect live tool results. Saved conversation history restores messages, tool traces, pending consent and the latest order link.

Manual checkout displays a version-bound quote, records ordinary consent, prompts explicitly for over-budget consent where required and presents the separate high-value stage above ₹2,000. The frontend places the order after the server confirms the required stages. Genie buttons send actions such as `approve_budget` with the public pending preview ID. Genie owns the associated authorization and placement. Both paths rely on server-side checks for changed carts, changed profiles, expiry and replay. An uncertain manual submit refreshes the cart and attempts to show the most recent order for reconciliation.

## Desktop and mobile acceptance

1. At `http://127.0.0.1:3000`, create a disposable account. Complete email confirmation if required, sign in, select Bengaluru and vegetarian, exclude peanuts and save a default budget. Reload and open Profile to verify the session and preferences were restored. Sign out and revisit `/orders` to check that it asks you to sign in.
2. Sign back in. Open Home, select **North Indian** and set a price or ETA filter. Open a returned menu. Check that menu cards show listed allergens and match your dietary choices. A closed restaurant disables additions. Add a compatible dish and increase then decrease its cart quantity. Verify the server-returned total changes.
3. Open **Review order** and request the quote. Check the delivery address, ETA and expiry. Dismiss the first quote and verify Orders is unchanged. Review again and explicitly approve. Lowering the default budget ahead of the next test exercises the separate budget prompt. A qualifying total above ₹2,000 requires the additional confirmation. Cancel an eligible order from its details and check the timeline updates.
4. Open Genie, start a new chat, and request a vegetarian dish under ₹500 with no peanuts. Expand **Tool activity** and check the recommended name, price and listed allergens. With a configured provider, ask Genie to add the suggested item and then change the quantity. Ask to checkout and approve only the visible quote. Reload the conversation and check its order link and transcript. In a separate browser profile, sign in as another disposable user and try the first account's order URL. Expect an unavailable order.
5. At 360px and 390px, exercise Home, Genie, Orders and Profile from the bottom navigation. Add a dish, use **View cart** to open the sheet, then close it with Escape or its close button. Check that the Genie composer stays accessible after a long conversation. At tablet and desktop widths, check the order timeline, form focus and cart sidebar.
6. Open **Profile → Connect MCP**. Verify the placeholder configuration points to the intended exact `/mcp` endpoint. Only create a token for a client you control. Revoke it after testing and verify that client can no longer authenticate.

## Browser and CI checks

From `apps/server`, point `DATABASE_URL` to a fresh test database, run `uv sync --locked`, `uv run --locked alembic upgrade head` and `uv run --locked python -m twiggy.catalogue.seed`. Share that URL with the web test process through `P05_TEST_DATABASE_URL`. Keep the database separate from customer or development data.

```powershell
Set-Location apps/web
npm.cmd ci --no-audit --no-fund
npx.cmd --no-install playwright install chromium
npm.cmd run build
npm.cmd run test:e2e
```

The runner waits for API readiness and starts Next on `127.0.0.1:3120` and Uvicorn on `127.0.0.1:18220`. Set `P05_WEB_PORT` or `P05_BACKEND_PORT` if either port is occupied. To use a locally installed Chrome, set `P05_CHROME_CHANNEL=chrome`. The fixture uses a loopback-only Auth service with disposable accounts and real signed JWTs. It runs the actual Next, FastAPI, PostgreSQL and MCP code. The deterministic provider exchanges synthetic tool intents with the real backend. For a manual fixture session, start `tests.browser_fixture` explicitly with `P05_BROWSER_FIXTURE=1`, set Next's Supabase/API origins to `http://127.0.0.1:18220`, set the publishable fixture key to `sb_publishable_browser_fixture_only`, and register any disposable `example.invalid` address with a generated 12-character password. Stop both processes and drop only the isolated database when finished.

Screenshots from the deterministic journeys are under the ignored [local browser captures directory](../.local/p05-screens/). Browser trace, video and failure screenshot capture are disabled. Hosted CI has required `server`, `web`, `browser` and `secrets` jobs. The server and browser jobs each seed a dedicated PostgreSQL service using the existing exact dataset. Dataset redistribution is unresolved. Before publication, confirm the repository remote, timing, visibility and dataset rights. If the dataset cannot be tracked publicly, configure authorized exact-source acquisition for CI before publishing and keep the audit and seed jobs mandatory.

`P05_LIVE_PROVIDER=1` selects one separately authorized provider smoke and allows a maximum of three provider requests in its single turn. The normal browser run uses the deterministic provider and requires no Groq key. The fixture and public routes have separate verification status in the [phase report](p05-report.md).
