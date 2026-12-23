# P05 phase report

**Overall status is PARTIAL.** Hosted Supabase authentication and GitHub Actions on the final commit are required gates. No public push or deployment was authorized. Dataset redistribution permission remains open. Abhi’s desktop and mobile acceptance is pending.

The local implementation gate passed with 112 backend tests, five dataset tests, six web unit tests and eight Chromium browser journeys on real PostgreSQL. The optional live meal-discovery smoke has a separate failure described below.

## Implementation

The responsive Next.js application covers Home, Menu, Cart and Checkout, Genie, Orders and Profile. Sign-in, signup, onboarding, email callback and MCP connection settings complete the route structure. The layout uses the six approved references, local Fredoka and Plus Jakarta Sans fonts, Lucide icons, purple and yellow accent colors and representative food illustrations. The canonical dataset and reference assets were preserved. See the [route and API inventory](p05-web.md#route-and-api-inventory).

Next manages Supabase sessions in HttpOnly cookies and forwards authenticated requests through exact, allowlisted server-side paths. FastAPI validates identity and owns prices, dietary constraints, mutable state and order lifecycle. Cart writes use server versions. Manual checkout uses REST consent for the displayed quote. Genie sends stage-specific actions tied to its pending preview. The SSE parser handles partial frames and reconnects the view to server state after interruption. The app polls order details with backoff and refreshes the cart and profile when the window regains focus.

The existing GitHub Actions workflow now has four required jobs. `server` runs lockfile-based install, lint, format, types, the PostgreSQL migration round trip, schema drift, dataset audit/seed, and backend regressions. `web` runs the npm-locked install, static checks, tests and production build. `browser` installs Chromium and runs the production web build against a separately seeded PostgreSQL instance and the loopback fixture. `secrets` scans Git history and the clean checkout and checks that no private environment files are tracked. The browser job uses deterministic auth and provider data with no external service calls.

The initial backend suite returned 110 passes and one failure. A new PostgreSQL connection timed out in the SSE heartbeat’s cancellation check while the turn was previewing a high-value cart. The SSE response had already started, so FastAPI’s regular error handler could no longer return a JSON error. Connection snapshots showed no accumulation of idle-in-transaction sessions. Development and test now reuse five connections with up to two overflow connections, with transactions still scoped to each operation. Production retains the deployment’s external pooling configuration. An SSE regression injects a database connection failure into the heartbeat and checks for a safe error and completion event. Existing connect, statement and turn timeouts remain in effect.

## Live provider smoke

`P05_LIVE_PROVIDER=1 npm run test:e2e` ran one authorized browser discovery turn and failed its recommendation assertion. Groq `openai/gpt-oss-20b` returned two model responses. `view_cart` succeeded. The model’s `search_restaurants` proposal failed with `CITY_MISMATCH`, and the browser displayed the rejection and a clarification. No recommendation was displayed and the account had zero orders. The recorded turn completed in 3,312 ms with its first meaningful event at 2,643 ms. Groq reported 1,926 prompt tokens and 110 completion tokens. The recorded uncached list-price estimate was $0.00036702. This run verifies real provider and MCP traffic through the browser and leaves successful live meal discovery and the 40-intent evaluation open.

## Local verification

| Command | Observed result |
| --- | --- |
| `uv sync --locked --offline` | Resolved 54 packages and checked 52 installed packages. |
| `uv run --locked --offline ruff check twiggy migrations tests` and `ruff format --check twiggy migrations tests` | Lint passed and 53 Python files were formatted. |
| `uv run --locked --offline mypy twiggy migrations tests` | Passed across 53 files. |
| `uv run --locked --offline alembic upgrade head`, `alembic downgrade base`, `alembic upgrade head`, `alembic current`, `alembic check` | PostgreSQL 18.4 completed the round trip to `0004_p04_genie`. No schema drift detected. |
| Two runs of `uv run --locked --offline python -m twiggy.catalogue.seed` | Recorded 120 restaurants and 3,000 dishes, first `new_import:true`, then `new_import:false`. |
| `uv run --locked --offline pytest -p no:cacheprovider --basetemp $testTemp -q --tb=short` | 112 passed in 123.25 s on a freshly migrated, seeded PostgreSQL 18.4 database. Includes official MCP HTTP, authentication, checkout and Genie SSE regression tests. |
| `python scripts/audit_dataset.py` and `python -m unittest discover -s scripts/tests -v` | CSV/JSON parity, six cities with 20 restaurants and 500 dishes each, 40 intents, eight untrusted descriptions and two known anomalies. Five tests passed. ZIP checksum skipped. |
| `npm ci --no-audit --no-fund`, `npm run lint`, `npm run typecheck`, `npm test`, `npm run build` | Locked npm installation, lint, types, six web unit tests and production build passed. |
| `npm run test:e2e` with the deterministic fixture and PostgreSQL | Eight browser journeys passed in 43.0 s. Trial runs are described below. |
| `P05_LIVE_PROVIDER=1 npm run test:e2e` | One failure on the live recommendation assertion. Two authorized provider requests, no order placed. |
| `go run github.com/rhysd/actionlint/cmd/actionlint@v1.7.7 .github/workflows/p00.yml` | Passed local GitHub Actions workflow validation. |
| `gitleaks git --redact --no-banner --log-opts=--all .` and staged secret scans | No leaks detected. The initial sandbox denied launching the installed Gitleaks binary, so the scan ran with local execution approval. |

The browser journeys cover signup, onboarding, preference changes, login and logout, discovery, menus, cart edits, manual checkout, separate budget and high-value consent, cancellation, reorder, streamed Genie and consent, transcript restoration, duplicate placement prevention, two-user isolation, dietary and closed-store rejection, network recovery, mobile sheet keyboard dismissal, token management, cookie-loss recovery, and interruption of an active SSE turn. Browser login used the loopback fixture. The signed-in state was restored across reload and the browser did not have JavaScript access to auth cookies.

The first browser attempt could not bind the default Windows port because the OS reserved that range. The fixture now uses 18220. The first run on an available port passed one journey and failed five. The tests switched to an actual Bengaluru cuisine with compatible records, scoped alerts away from Next’s route announcer, and waited for chat creation. CSS was corrected for tablet overflow. Subsequent six-test runs reported 4 passed/2 failed, then 5 passed/1 failed. The checkout locator was made exact to target the acknowledgment button, and logout was changed to a single full navigation so immediate re-login no longer raced a second router redirect. Browser semantics added after those trial runs were verified in the final eight-test run.

## Visual evidence

The Playwright viewport captures were rendered from the production Next build on local Chrome and inspected against the six original mockups. Home was checked at 360, 390, 768, 1280 and 1440 pixels. Menu and Genie were checked on desktop and mobile, and the mobile cart sheet, desktop checkout and desktop tracking were also inspected. Changes from the first render include constraining the hero illustration at tablet width, fixing the mobile sheet’s width, and replacing passed checkout error-code labels with affirmative copy. The walkthrough links the local screenshot directory and reproduces the checks. The images are ignored and stay local.

Captures in `.local/p05-screens/` include `home-{360,390,768,1280,1440}.png`, `menu-{390,1440}.png`, `genie-{390,1440}.png`, `cart-sheet-390.png`, `checkout-1440.png`, `tracking-1440.png`, and `connect-1440.png`. The connection capture was taken before token issuance and shows a placeholder credential.

## Local commits

- `097d4cd` feat(ui) builds the responsive authenticated commerce and Genie UI.
- `cfb8950` test(e2e) adds the full-stack browser journeys and the loopback fixtures.
- `21223f4` fix(genie) bounds local database connections and handles SSE storage failures.
- `24608d8` ci adds the reproducible browser job and security checks.
- The commit containing this report adds the P05 documentation and acceptance walkthrough.

## Outstanding verification

- GitHub Actions has no run URL or hosted conclusions for the P05 commit. Publication requires validation of the remote, branch, visibility, creation timing, exact dataset rights and Abhi’s explicit authorization.
- Hosted Supabase signup, email callback, JWTs, session expiry and ownership still need live verification. The fixture exercises signed-token verification and customer application behavior in isolation.
- Public-origin MCP and SSE remain unverified. The original archive SHA-256 remains unavailable. The source-file hashes and dataset parity were verified by the audit.
- Browser evidence uses Chromium and simulated food and order data backed by real PostgreSQL. The hosted smoke and manual acceptance are separate gates.

## Acceptance and proposed P06 scope

Use the [desktop and mobile walkthrough](p05-web.md#desktop-and-mobile-acceptance) to exercise the authenticated ordering paths with disposable accounts. P06 is the phase for the real 40-intent evaluation, adversarial scenarios, analysis of failures, and reporting measured latency, token usage and cost. P05 does not assert competition-wide task success.
