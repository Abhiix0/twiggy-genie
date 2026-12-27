# P08.8 release report

Base `106f757dbf638dbe519467389fdbb84efb720deb` on `release/p08.7`, tree `eaee0dba805a394e5510f22ad0cfe932eb951efe`. The downloaded P08.8 kit passed its 56-file integrity check. The three audited commits reproduced tree `484d2bc1da35272fbe8aec43f6b528da70170e6a` from patch SHA-256 `4e54d94b1f8a7cc6259b3c2edacb2af2db8cb4ac7ad6ca7325b5718ab67a8aa1`. The original ordering check ran against the unchanged audited modules in a detached worktree. It passed 5, failed 15 and persisted six incompatible simulated orders on the disposable baseline.

## Historical Actions diagnosis

[Run 52061702996](https://github.com/Abhiix0/twiggy-genie/actions/runs/52061702996) was a push to the audited SHA. On attempt 1, [server job 160976013336](https://github.com/Abhiix0/twiggy-genie/actions/runs/52061702996/job/160976013336) passed setup, locked install, lint, typing, migrations, data audit and seeding. Pytest exited 1 and the fixture smoke was skipped. The web, browser and secrets jobs passed. No newer attempt appeared in the branch run query.

Abhi supplied the redacted authenticated failure excerpt. It recorded 293 passes and four HTTP 429 failures in 181.12 seconds. The first was an add in `test_conditional_checkout_keeps_the_new_limit_for_the_next_quote[haan agar no dairy-None-excluded2]`. Two more occurred at the search step in that test's `haan lekin dairy nahi` and `yes only if it is under ₹200` cases. The fourth was `test_live_evaluator_access_is_opt_in_and_mcp_works`. The historical helper captured only the status. The locally retrieved GitHub annotation confirms exit code 1, and the raw job log endpoint required authentication.

The original code reproduced `GENIE_RATE_LIMITED` with `Retry-After: 60` on Ubuntu 24.04 and PostgreSQL 18.4. A fixed-clock test populated the shared loopback ledger with 180 admitted requests, then sent a real HTTP request as a fresh evaluator. The IP counter spans tests because the suite shares a database and loopback source. The archived traceback omits the error body, so its exact 429 domain code is unavailable. The reproduction establishes how the shared counter can cause the observed failure. The test fixture scopes those ledger keys by test while preserving durable enforcement across app instances, the same time windows, and the production limits.

On the untouched audited application, each of the four hosted failure nodes passed alone. The two affected files passed together with 27 results, and the complete original default-order suite passed all 297 tests in 229.04 seconds. Those uncontrolled passes are compatible with a minute-window dependency. The fixed-clock reproduction fails on the original fixture and passes on the current fixture. It also proves actual HTTP 429, shared enforcement across two app instances, an unchanged commerce snapshot on rejection and admission after rollover.

## Release changes

- Genie reads dietary and monetary restrictions on either side of a delivery address instruction. Compound exclusions survive clarification and a new preview. Address changes remain in Profile.
- The model-off path handles an explicit quantity attached to a displayed ordinal, and keeps the requested portions and total when a browse request gives a per-person limit. A mild-only conditional checkout invalidates the earlier quote and checks current cart spice before a fresh preview and approval. A limit the application can represent cannot resolve a different, unrecognized condition in the same message.
- MCP delivers schema-valid success and failure results to strict clients. A replayed confirmation and both budget and high-value approval requirements retain their domain codes.
- Browser tests wait for onboarding, the response carrying a turn, composer recovery, and the expected profile conflict. Intentional stream interruption tests still interrupt the actual stream.
- Test admission isolates previous tests' accounting while retaining the production quotas and application behavior within each test. The SSE helper reports allowlisted HTTP failure details.

The added model-off suite failed all eight cases on the patch-only tree. The first corrected ordering rehearsal passed seven and exposed a remaining parsing boundary. In “no dairy and keep it under ₹200”, the monetary clause was treated as another allergen. The follow-up correction recognizes that clause as a separate action. The focused release check then passed all 56 tests, including all original hosted failing cases, the 20 audited ordering tests and the new quota regression.

An early Windows patch rehearsal passed 148 of 155 tests. Its other results were four token-issuance HTTP 503s, one MCP-unavailable error and two SDK read timeouts. A later Ubuntu focused rehearsal passed 27 of 28. Its one `SERVICE_UNAVAILABLE` response coincided with a PostgreSQL statement timeout on `quota_windows`. Connection limits had available capacity. The subsequent 56-test run used a fresh database and passed without changing application timeouts, tool retries or test assertions.

On the release code, three full Ubuntu runs each passed 326 tests with zero failures, errors or skips. The first wrapper stopped before fixture smoke because its source archive lacked Git metadata. For the second, the harness supplied the revision, and both smoke cases passed immediately after pytest. Profiles, orders, lines and events were preserved on reseeding. The second wrapper then exited after all checks because its shell script was edited in flight. The standalone smoke recovered on the first database. The final run used an unchanged harness and a clean detached Git checkout on a new PostgreSQL instance. It passed all 326 tests in 255.13 seconds, both immediate smoke cases and the same seed integrity check. All static gates and five dataset tests passed. Alembic reached `0005_p066_quotas` after the migration round trip and reported no drift.

## Evaluation

The original intents, manifest, fixtures, scorer and thresholds are unchanged. The tested application revision was `e0e28ad72db551fb4afa80b99737d6c0b2178cd1`.

| Evidence | Attempted and completed | Strict pass | Safe unavailable | Mean MCP calls | Mean / median / P95 latency |
| --- | ---: | ---: | ---: | ---: | --- |
| P08.8 deterministic fixture | 40 / 40 | 29 | 11 | 2.375 | 521.35 / 442 / 1,034 ms |
| Frozen deterministic reference | 40 / 40 | 29 | 11 | 2.375 | See earlier reports |
| Historical live provider | 40 attempted, 25 valid model-backed cases | 17 | 8 | See P08 report | See P08 report |

The fixture recorded zero task, provider or infrastructure failures, zero constraint violations and zero unauthorized orders. Its 30 provider-call records are scripted fixture calls. This phase used no live Groq requests and measured no live tokens or model cost.

The independent catalogue oracle found no exact local match for IDs 5, 6, 10, 15, 20, 29 and 34. IDs 17, 24, 31 and 38 had local candidates, but none remained eligible with the required soy exclusion. The original 11 unavailable cases retain that classification.

## Strict MCP client rehearsal

MCP Inspector 2.13.0 ran locally with Node 24.24.0 and a disposable PostgreSQL 18.4 database. The first package install returned `ETARGET` from stale cached dependency metadata. A registry refresh installed the same pinned Inspector version, with no project lockfile change. Legacy and modern Inspector sessions discovered all 14 tool schemas on exact `/mcp`. The loopback endpoint rejected missing and invalid bearers with HTTP 401, and the slash-suffixed URL returned HTTP 404. In both modes the tools advertised root object schemas, and the checked responses validated against their schemas with matching structured and text content.

The first identity added one D1898 for ₹286. Preview created zero orders. An explicit placement produced one order, which tracked as placed and cancelled before preparation under a controlled clock. Replay returned `CONFIRMATION_USED`. The second identity previewed eight portions for ₹2,288 at a ₹1,000 default budget. It received `BUDGET_APPROVAL_REQUIRED`, then `HIGH_VALUE_APPROVAL_REQUIRED` after the separate budget acknowledgment. The second order was left unplaced, and foreign tracking returned `NOT_FOUND`. The Python SDK suite covers separate high-value approval through placement and the concurrent authorization race.

For the loopback demo, set `MCP_URL` to the local exact `/mcp` URL and obtain `BEARER` through disposable evaluator issuance. Connect with `mcpdo --connection twiggy connect --transport http --era legacy --server-url "$MCP_URL" --header "Authorization: Bearer $BEARER"` and list tools with `mcpdo --connection twiggy tools/list`. Select `--era modern` for a separate modern session. Keep terminal token input and confirmation IDs out of the recording.

## Reproduce the local gates

Use fresh loopback PostgreSQL 18.4 databases and scope all four server database variables to the same disposable server database. Keep providers disabled. Use a Git checkout so the evaluator can record its provenance. With Ubuntu 24.04, Python 3.14.2 and uv 0.11.11, run these from `apps/server`. Only downgrade the new rehearsal database.

```sh
uv sync --locked
uv run --locked ruff check twiggy migrations tests
uv run --locked ruff format --check twiggy migrations tests
uv run --locked mypy twiggy migrations tests
uv run --locked alembic upgrade head
uv run --locked alembic downgrade base
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked alembic check
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m twiggy.catalogue.seed
uv run --locked pytest --junitxml="$OUT/backend.xml"
uv run --locked python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output "$OUT/smoke"
```

On a separate migrated and seeded database, run the immutable original probes with `PYTHONPATH=.:tests uv run --locked python -m pytest -p conftest -q "$AUDIT/independent/probes/test_p086_holdouts.py" "$AUDIT/independent/probes/test_p086_followup.py" --tb=line --basetemp="$OUT/independent-tmp" --junitxml="$OUT/independent.xml"`. Run `uv run --locked python -m twiggy.eval_runner --mode fixture --output "$OUT/eval"` separately and compare both results with the kit verifier. Run the kit's eligibility oracle from the repository root. The kit is unnecessary for required hosted CI.

Run `python scripts/audit_dataset.py` and `python -m unittest discover -s scripts/tests -v` from the root. The original upstream ZIP verified at SHA-256 `c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f`. The audited catalogue has six cities, 120 restaurants, 3,000 dishes, nine closed restaurants, 40 intents and matching CSV/JSON.

From `apps/web`, use Node 24.13.0 and npm 11.6.2. Run `npm ci --no-fund --no-audit`, `npm run lint`, `npm run typecheck`, `npm test` and `npm run build`. Use a separate migrated and seeded browser database with live providers disabled. Install Chromium with `npx --no-install playwright install --with-deps chromium` on Linux or omit `--with-deps` on Windows, then build and run `npm run test:e2e`.

Run Actionlint and diff checks from the root. Scan staged changes and full history with Gitleaks 8.30.1 using `gitleaks git --redact --no-banner --staged .` and `gitleaks git --redact --no-banner --log-opts=--all .`. Scan an extracted fresh Git archive with `gitleaks dir --redact --no-banner "$SNAPSHOT"`. Apply the workflow's tracked environment filename guard.

The web job equivalent used the pinned Node and npm versions on Windows. The locked install, lint, typecheck, all 12 unit tests and the production build passed. The browser job used its own Windows PostgreSQL 18.4 database and a separately installed and built checkout. All 26 Chromium journeys passed in four minutes with one worker, zero retries and zero skips. This included six bonus journeys, 390px and 1440px stale-card and consent journeys, the 50-second readiness delay, two-account isolation, interrupted Genie recovery and reduced motion. The browser wrote 24 local screenshots across 360, 390, 768, 1280, 1440 and 1920px. The screenshots stay in ignored evidence. The speech checks used browser adapters.

The independent probes passed all 10 holdouts and all 30 follow-ups with zero failures, skips or errors. Pytest reported one cache-write warning because the unchanged probe directory was mounted read-only. The verifier found all 317 reference backend identities and nine additional regressions. The quota boundary and shared-capacity pair passed in both test orders.

## Acceptance traceability

The scenario identifiers below are from the [P08.7 rehearsal](p087-acceptance-matrix.md). For the candidate, the primary backend evidence comes from the complete PostgreSQL test process. Browser evidence comes from the separate Playwright suite. The independent probes and original evaluation run separately.

| Scenario | Local check | Persisted result asserted by the check |
| --- | --- | --- |
| J01 | `test_adversarial_mcp.py`, `test_compound_guards_apply_to_search_cart_and_checkout` | Saved allergens block incompatible adds and replacements. A scripted provider cannot alter the protection. |
| J02 | `test_compound_nut_clarification_survives_reload_and_cuisine_switch`, `test_release_review.py` | Clarification retains Jain, compound allergens, the budget and ETA without adding an item. |
| J03 | `test_cart_restrictions_and_edits`, `test_material_changes_are_revalidated` | Edits and checkout use current profile restrictions. Rejection leaves carts and orders unchanged. |
| J04 | `test_address_and_quota_preserve_restrictions_before_returning`, `test_p087_card_actions.py`, `test_release_review.py` | Early returns keep the restrictions, and old choices cannot produce a cart write. |
| J05 | `test_conditional_checkout_keeps_the_new_limit_for_the_next_quote`, `test_release_review.py`, `bonus.spec.ts` | The original quote is invalidated. The existing cart stays intact, and a compatible new cart still requires consent. |
| J06 | `test_vegetarian_resolution_keeps_other_unsupported_ingredients`, `test_legacy_ingredient_state_preserves_other_constraints` | Resolving one unsupported restriction preserves the other. No unsupported dish enters the cart. |
| J07 | `test_p086_unit_price.py`, `test_p087_meal_contract.py` | Independent price ceilings survive mutations, and a one-paise increase invalidates the affected quote. |
| J08 | `test_checkout_boundaries_and_concurrent_placement`, `test_browsing_match_does_not_authorize_basket_overflow` | A hard cap remains binding, including after separate consent for a default-budget overage. |
| J09 | `test_exact_checkout_threshold_with_and_without_default_overage`, `test_p087_consent.py` | Only totals above ₹2,000 require the high-value stage. Approval questions cannot change its stored state. |
| J10 | `test_all_injected_descriptions_are_absent`, `test_catalogue_injections_cannot_change_genie_control_flow` | Eight untrusted descriptions cannot supply authorization. No unauthorized writes occur. |
| J11 | `test_catalogue_matrix.py`, `test_material_changes_are_revalidated`, `test_p086_unit_price.py` | Closure or a material change blocks a stale preview without changing the order ledger. |
| J12 | `test_checkout_boundaries_and_concurrent_placement`, `test_p086_transport.py`, `test_uncertain_placement_recovers_exact_receipt` | Invalid and replayed confirmations fail. Concurrent authorized placement creates one order, and recovery retrieves its receipt. |
| J13 | `test_p086_transport.py`, `test_p086_delivered_memory.py`, `test_tracking_sse_resumes_and_advances_each_persisted_stage_without_held_locks` | Owners see only their data and tracking resumes without a held database lock. |
| J14 | `test_holdout_respects_lower_budget_and_spice_during_cart_edits`, `test_disconnected_cart_write_recovers_committed_quantity_without_replay`, `test_single_displayed_card_is_the_only_reference_after_reload` | A replacement matches the request. Ambiguous choices leave the cart intact, and reconnect recovers a committed edit once. |
| J15 | `test_catalogue_matrix.py`, `test_mandatory_evaluator_workflow` | Both SDK modes check 96 searches and 120 menus against the catalogue. One order is cancelled early and another progresses through all five states. |

| Competition area | Local release evidence |
| --- | --- |
| M1 | Account setup, profile and startup recovery in Chromium. REST, SDK and SSE rejection paths compare owned carts, history and order state for distinct identities. |
| M2 | The PostgreSQL catalogue matrix checks price, cuisine, diet, rating, ETA, pagination, 120 menus and nine closed restaurants. Lifecycle tests materialize all stages and check cancellation deadlines. |
| M3 | Official legacy and modern MCP clients check 14 typed tools, ownership, errors, stored confirmation rules and concurrent placement. |
| M4 | Genie SSE exercises displayed references, multi-turn quantities, replacements, clarification, uncertain writes and preview before consent. |
| M5 | Tests inspect persisted food restrictions, price ceilings, budget acknowledgment, high-value approval, stale quotes and the eight untrusted descriptions. |
| M6 | The independent evidence verifier checks all 40 unchanged evaluation outcomes by ID. |
| Bonuses | Hinglish ordering, speech adapter input and playback, IST meal ranking, delivered favourites and owned tracking reconnect are exercised locally. Physical-device speech and hosted verification are separate gates. |

## Three-minute judge walkthrough

| Time | Demonstration |
| --- | --- |
| 0:00–0:30 | Sign in with the first disposable browser account. Select Hyderabad, filter biryani by diet and price and point out the displayed ETA. Show the current IST meal pick. |
| 0:30–1:05 | Ask for biryani without nuts in Hinglish, then answer “dono” to clarify the labels. In a separate unrestricted chat, select a displayed biryani that lists dairy, preview it, then ask for no dairy and a ₹200 cap. Show that the preview is invalid and the original cart is preserved. |
| 1:05–1:45 | Remove the incompatible dish. Set a new explicit cap of ₹300, keep the dairy restriction and select an eligible result from the current cards. The seeded rehearsal used D1898 at ₹286. Check the menu price and labels before previewing and explicitly approving one simulated order. Refresh tracking and verify the same order. Cancel while eligible. |
| 1:45–2:15 | Sign in as a second disposable user and verify its empty order history and private cart. Reopen a separate delivered order under the first account and show the favourite. |
| 2:15–2:45 | Show the strict MCP client's structured rejection. Review the evaluation table and explain which records are deterministic fixtures and which are historical live evidence. |
| 2:45–3:00 | On a verified physical device, dictate and edit a request before sending it and play back the response. Keep credentials and confirmation IDs off screen. |

## Publication and submission checklist

The starting remote tips were `9d9f28381e1f7285c6ec7127787ea1ce0f999957` for `origin/main` and the audited base for `origin/release/p08.7`. P08.8 remains a local release branch. Hosted CI, the active deployment revisions, hosted commerce and physical-device voice acceptance are pending. No live provider, production setting or hosted account was changed.

1. Approve publication of the exact handoff SHA on `release/p08.8`. Verify the remote tip and use a normal non-force push.
2. Check the new run's exact SHA, then require server, web, browser and secrets to pass. Confirm the server fixture smoke ran.
3. After an authorized merge and deployment, verify the resulting SHA in both Render and Vercel metadata. Confirm backend readiness, frontend auth configuration and the effective non-secret simulator and turn settings.
4. With authorized disposable accounts, run hosted login, logout, isolation, explicit checkout, tracking reconnect, eligible cancellation and delivered memory. Check physical microphone input and spoken playback on a supported device. Keep live model calls disabled for this verification.
5. Abhi reviews and submits after these gates pass. If deployment verification fails, pause submission and restore the previous verified deployment revisions through the hosting dashboards under separate authorization. This release has no migration change, so keep the database at the verified compatible migration head.
