# P06.5 visual polish and location QA

**PASS for the local P06.5 gates.** The verified build resolves the full supplied catalogue and passes the location, checkout, streaming and responsive regression checks. Abhi's visual acceptance and the external project gates remain open.

P06.5 keeps the existing commerce, authorization and Genie architecture. The original dataset and approval contracts are intact. Verification here uses a disposable PostgreSQL 18.4 instance and the existing auth and provider browser fixtures.

## Catalogue imagery

The supplied manifest maps all 3,000 dish IDs, 120 restaurant IDs and eight cuisine labels to local WebP files. It has 47 dish photographs including the generic thali, seven additional cuisine covers, 120 typographic restaurant badges and two illustrations. The Biryani cuisine reuses an existing dish photo. Chicken, mutton, paneer, egg and vegetable biryanis use five distinct images, including across serving-size variants.

`apps/web/lib/catalogue-images.ts` validates the manifest version and allowable public paths, and resolves canonical IDs. `CatalogueImage` uses Next.js responsive sizes, lazy loading for nonessential images, fixed display proportions and a neutral fallback for missing or failed artwork. The menu and Genie share the dish component, and cart, checkout, history, tracking and reorder all use the same dish lookup. The badges are illustrative and the cuisine photos represent food. Prices, diet, listed allergens, availability, ETAs and statuses come from the existing APIs. Photos convey neither ingredients nor cross-contact safety. [Asset guide](../apps/web/public/README-ASSETS.md)

## Delivery workflow and privacy

Customers choose a supported city and can enter or edit an ordinary street address. Use my current location requests browser permission only after a click. The form rejects readings with reported accuracy worse than 1 km, retains editable address fields on failure, and offers the approximate city centre. The server checks submitted GPS coordinates are within 35 km of the selected city's reference point for the delivery simulation. It never changes the selected city. With the city-centre option, the entered address is stored while ETA is computed using the server's approximate point. No address is reverse-geocoded. Coordinates do not enter provider messages or external image requests.

The profile update continues to validate incompatible carts transactionally. Changing a saved location advances the profile version and invalidates prior checkout previews. The implementation reuses `demo_city_center` and `user_supplied`, so the database schema needed no migration. Browser geolocation and failure scenarios use mocks. GPS accuracy and keyboard behavior on physical devices remain manual checks. [Data model](data-model.md) · [Security and privacy](security.md) · [Browser geolocation documentation](https://developer.mozilla.org/en-US/docs/Web/API/Geolocation/getCurrentPosition)

## Screen changes

| Screen | P06.5 change |
| --- | --- |
| Login and signup | Retained the split card and Genie mascot, adjusted the header to fit tablet and mobile navigation. |
| Onboarding | Purple welcome canvas, white preference form, vegetable artwork, grouped allergens and explicit diet selection. |
| Home | Same hero and food-plan sidebar, aligned grid and imagery from the supplied eight cuisine covers. |
| Restaurant | Existing hero and menu layout, representative restaurant cover and monogram, dish-specific photos and clearer search focus. |
| Genie | Lavender workspace, white conversation area, decorated empty state and matching recommendation images. SSE and consent use the existing flows. |
| Cart and checkout | Mapped thumbnails, compact checkout and an edit-delivery link. Amber budget warnings state that further approval is required. Diet, listed allergens and any active request limit are distinct checks. |
| Orders | Mapped order and reorder thumbnails, delivery scooter in tracking, persistent status and cancellation eligibility. |
| Profile and MCP connection | Grouped preferences, saved location, account and integration actions with responsive navigation. |

## Visual and browser evidence

The ignored `.local/p065-screens/before/` contains 28 baseline PNGs at 390 and 1440 px, captured before editing the app. It shows that the legacy image paths were already missing after the new pack was extracted. The `.local/p065-screens/after/` folder contains 86 PNGs. The six after widths are 360, 390, 768, 1280, 1440 and 1920 px, with cart sheets at 360 and 390 px. Examples include `before/restaurant-1440.png`, `after/restaurant-1440.png`, `after/onboarding-390.png`, `after/genie-390.png`, `after/checkout-360.png`, and `after/tracking-1920.png`. Contact sheets `before-contact-1.png` through `before-contact-5.png` and `after-contact-1.png` through `after-contact-5.png` group the screen states. The capture verified document width and loaded visible images. Browser journeys separately checked Escape, a focused mobile composer at reduced viewport height, route navigation, and real authenticated data.

`TWIGGY_BROWSER_SCREENSHOTS=../../.local/p065-screens/e2e` places the 14 automated journey PNGs in the same ignored evidence tree. Visual evidence uses synthetic address and account data with blank credential forms, and captures the connection settings before token issuance. The contact sheets were inspected alongside full-size onboarding, menu, Genie and checkout captures.

## Local commands and results

The backend used a disposable PostgreSQL instance on port 55439, with separate databases for browser and backend regression tests. Set `DATABASE_URL`, `P00_TEST_DATABASE_URL` and `P01_TEST_DATABASE_URL` to the disposable backend DSN. Use a separate seeded DSN in `P05_TEST_DATABASE_URL` for browser testing. No credentials are needed in command arguments, screenshot paths or reports.

| Command | Result |
| --- | --- |
| `uv run --locked ruff check twiggy migrations tests`, `uv run --locked ruff format --check twiggy migrations tests`, `uv run --locked mypy twiggy migrations tests` | Passed. |
| `uv run --locked alembic upgrade head`, `uv run --locked alembic downgrade base`, `uv run --locked alembic upgrade head`, `uv run --locked alembic current`, `uv run --locked alembic check` | Passed on PostgreSQL 18.4. Head `0004_p04_genie`, no schema drift. |
| `uv run --locked python -m twiggy.catalogue.seed` twice | 120 restaurants and 3,000 dishes each run. `new_import` was `true`, then `false`. |
| `uv run --locked pytest -q --basetemp <ignored scratch path>` | 120 passed, zero failed or skipped. Includes official Python MCP transport, Genie SSE and deterministic evaluations. |
| `.venv/Scripts/python.exe -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output ../../.local/p065-eval-smoke` | Both CI smoke cases passed in a newly seeded disposable PostgreSQL database. |
| `python scripts/audit_dataset.py`, `python -m unittest discover -s scripts/tests -v` from repository root | Audit passed with JSON/CSV parity, five tests passed. Original ZIP checksum skipped because the ZIP was unavailable. |
| `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd test`, `npm.cmd run build` in `apps/web` | ESLint, Next type generation, TypeScript, all nine unit tests and the production build passed. Three unit tests cover the manifest, biryani variants and the fallback. |
| `npm.cmd run test:e2e -- --output ../../.local/p065-browser-results` in `apps/web` | 11 passed, zero failed or skipped. Uses Chromium, real Next.js, FastAPI and PostgreSQL, plus the deterministic provider and local auth fixture. |
| `node .local/p065-capture.cjs before` and `node .local/p065-capture.cjs after` with the seeded browser DSN | Local sanitized before and after captures. `node .local/p065-contact.cjs` composes the review sheets. |
| `go run ./cmd/actionlint <repo>/.github/workflows/p00.yml`, using cached actionlint 1.7.7 | Workflow syntax and policy check passed locally. Required hosted jobs are unchanged. |
| `gitleaks git --staged --redact --no-banner .`, `gitleaks git --redact --no-banner --log-opts=--all .`, `gitleaks dir --redact --no-banner <tracked source archive>` | Secret scans cover staged changes, all local refs and an extracted Git archive. |

The dataset and six approved reference PNGs are unchanged. The working tree preserves the unrelated root lockfile and generated Next.js `AGENTS.md`. The original Genie mascot was restored from the repository after the supplied archive extraction. The old generic food thumbnails were superseded by the new pack.

### Local implementation commits

- `8c14fd7` feat(location): simplify address entry with consent-based geolocation
- `dc25cd8` feat(ui): integrate catalogue imagery and refine commerce screens
- `21d99b6` fix(ui): prevent the mobile Genie cart action clipping
- `27a289e` test(e2e): verify visual polish location workflows and commerce regressions

### Failures found and fixed

- The first disposable PostgreSQL startup target, port 55432, was already occupied. Verification used a separate server on 55439, without changing the existing service.
- ESLint initially flagged the `URL` global in the new Next.js config. The config now imports `URL` from `node:url`. The app uses its own package root for Turbopack and output tracing. This removes the duplicate-lockfile warning while preserving the unrelated root `package-lock.json` and Next-generated `apps/web/AGENTS.md` as untracked files. [Next.js Turbopack root documentation](https://nextjs.org/docs/app/api-reference/config/next-config-js/turbopack)
- The initial screenshot and Playwright runs exposed an unstable diet select label. The city and diet controls now reference their visible labels explicitly. The browser suite was rerun from the start.
- The full-size mobile Genie capture exposed a duplicate cart action at the navigation edge. Phones now use the header Cart action for the same sheet, and Playwright exercises closing it and returning to the composer.

## Abhi's manual acceptance

Use the local setup in the [P05 web guide](p05-web.md) and a disposable account. For live auth testing, use the configured hosted Supabase project and keep account details out of screenshots. Abhi previously observed hosted signup and basic catalogue, cart, checkout and tracking. The fixture runs here verify a local repeatable workflow.

1. Resize to 360 or 390 px, open signup and log in. Check Home, Genie, Orders and Profile remain reachable. Repeat at 768 px and at desktop width. Tab through the navigation and use Escape to close the cart sheet.
2. In onboarding or Profile, enter an address, pick a city and leave location approximate. Save, reload and verify the address persists and the ETA is labelled approximate. Repeat by explicitly choosing Use my current location. Try denying permission and check that you can still edit and save the address. Use a supported city if testing the simulated city radius.
3. From Home, open a cuisine and menu. Compare representative imagery across dish cards and cart. Check that the badge and cover are distinct assets and that allergens come from the catalogue labels.
4. Add an eligible dish and use the quantity controls to pass the default budget. Check that the amber warning describes the overage and that a separate approval is required. Open the preview and go back to edit delivery details before approving. A fresh preview should show the new address. Complete the required separate budget and high-value interactions with a disposable account, then inspect the resulting order.
5. Track a placed order and cancel it while eligible. Open Genie, check streamed recommendations and the shared cart, and reload to restore the conversation. Use a second disposable account to check that the first account's order is inaccessible.

## External gates and next scope

GitHub-hosted CI, public-origin MCP and SSE, final deployment, dataset redistribution permission and the original ZIP checksum remain open. Hosted signup was observed by Abhi. Wider hosted authentication coverage and final manual visual approval are pending. P06.5 sends zero live Groq requests and does not close the P06 minimum of 25 live evaluated intents. An authorized live P06 run and evaluation report should precede P07 publication and deployment, with dataset rights and hosted CI resolved before a push.
