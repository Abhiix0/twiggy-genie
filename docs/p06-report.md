# P06 evaluation and guardrail report

**PARTIAL.** Abhi authorized deterministic fixtures only. The live baseline, final comparison and live holdouts were skipped. P06 made zero Groq requests, so **0 of 40 supplied intents** have P06 live model results and the competition minimum of 25 remains open. Hosted Supabase, GitHub Actions, public-origin MCP/SSE, the original archive checksum, dataset redistribution permission and manual acceptance are also open. No push or public deployment occurred.

## Findings and changes

- At preflight `main` was clean at `550ee0c` and `git rev-list --count HEAD` reported 39. There was no root `AGENTS.md` or private competition brief in the available files. `apps/web/AGENTS.md` appeared later with Next-generated instructions. It and an empty repo-root npm lockfile were outside the phase changes.
- The P05 live smoke reached MCP search and received `CITY_MISMATCH`. It used two Groq calls, produced no recommendation and placed no order. P05 saved the tool outcome, with no raw model arguments. I ran archived P05 code with a Bengaluru evaluator, the original user text, and a fixture-proposed Delhi search. The results were the expected `CITY_MISMATCH`, one clarification and no recommendations. The fixed agent gives the model the authenticated city as context and removes the city selector from its catalogue schemas. The successful regression supplies an invalid filter, verifies the recovery hint, and follows it with a discovery call containing an unsolicited city. That call finds the local item. Both the explicit cross-city user request and the direct MCP request still receive `CITY_MISMATCH`.
- A fixture reproduced an explicit order request that added a validated item without producing a quote. The updated agent prepares the ordinary quote after a successful `add_to_cart` for a direct order request. The persisted consent steps still decide placement, including budget and high-value challenges. In the regression a qualified “yes” dismisses the outstanding quote, and the old preview cannot subsequently be used to order.
- The independent evaluator uses the exact original messages and supplied profiles. It verifies source identities, prices, listings, availability, city, ETA, dietary/allergen compatibility, persisted cart and order state, and approval stages. Successful tool calls and blocked proposals are recorded separately. The reference source, scorer, runner and application have separate fingerprints in each run record. [Methodology and original intents](p06-methodology.md)
- v1 rewarded some generic safe recommendations as alternatives. A preliminary v1.1 run also exposed a text-matching false positive on the generic “listed allergens” reminder. The final v1.1 scorer requires an explicit conflict/no-match message or structured alternatives. The original artifacts were preserved, and the archived pre-improvement application was rerun with the final scorer for comparison.

## Guardrails and multi-turn behavior

The deterministic integration tests exercise all eight known injected source descriptions, tool allowlisting, source price enforcement, expired and foreign confirmations, replay, high-value and budget consent, stale cart, cross-user cart/order access, constrained replacement, and provider and MCP failure handling. Novel fixture journeys include discovering a South Indian meal, revising the budget, replacing a dish with a lower-spice item, and removal through the real chat and MCP paths. The existing suites also exercise quantity changes, mixed-restaurant conflicts, tracking, cancellation and timeout recovery. A blocked provider fixture confirmed **zero idle-in-transaction PostgreSQL sessions** while awaiting its response. These results describe the tested application behavior without live model adversarial evidence.

## Benchmark results

The archived and final application each attempted and completed all 40 fixture cases. Both recorded **17 passes, 17 task failures and six safe-unavailable outcomes** under the corrected v1.1 methodology. The denominator is 40, so the fixture task completion rate is 42.5%. Neither fixture run observed a constraint violation or an unauthorized order. The final run averaged 1.825 MCP calls and 1.65 scripted provider invocations per case. Median end-to-end fixture latency was 597.5 ms and P95 was 847 ms. Live usage and cost are unknown. The fixture is deliberately a broad-search adapter. It does not form a checkout basket, reliably match a specific requested dish, or explain ingredient conflicts. The dedicated quote regression demonstrates the measured application fix separately. [All 40 per-intent outcomes and baseline comparison](p06-fixture-results.md)

The pre-correction fixture run had reported 23 passes, six task failures and 11 safe-unavailable cases. Re-running the archived application with the corrected scorer removed the false positives without changing application behavior. The final comparison uses matching dataset, scorer, runner, and runtime configuration fingerprints. Timings reflect local fixture traffic and variable workstation load. Raw JSONL, CSV and summary files remain under `.local/p06-fixture-baseline-scored/` and `.local/p06-fixture-final/`, with a row-by-row comparison in `.local/p06-fixture-comparison.csv`.

| Nonpassing fixture case IDs | Reason |
| --- | --- |
| 1, 2, 8, 22, 36 | At least one eligible item existed. The generic fixture searched without choosing an item or staging the required quantity and quote. |
| 3, 12, 19, 26, 33, 40 | The exact named dish conflicted with the profile. The fixture returned generic safe matches without an explicit conflict explanation or labelled alternative. |
| 5, 6, 15, 20, 29 | No exact eligible basket, restaurant or dish exists. The fixture did not explain the exact miss or explicitly label substitute options. |
| 27 | An eligible dessert existed. The fixture made a broad catalogue call with no dessert filter and surfaced no relevant card. |
| 10, 17, 24, 31, 34, 38 | The fixture produced a safe-unavailable outcome. These six remain nonpasses in the supplied-intent denominator. |

## Regression commands and results

| Command | Observed result |
| --- | --- |
| `uv sync --locked --offline` | 54 resolved and 52 installed packages checked. |
| `uv run --locked --offline ruff check twiggy migrations tests`, `ruff format --check twiggy migrations tests`, `mypy twiggy migrations tests` | Lint, formatting and mypy passed across 57 Python files. |
| `uv run --locked --offline alembic upgrade head`, `alembic downgrade base`, `alembic upgrade head`, `alembic current`, `alembic check`, and two runs of `python -m twiggy.catalogue.seed` | Both dedicated PostgreSQL 18.4 databases reached `0004_p04_genie` with no schema drift. Each seeded 120 restaurants and 3,000 dishes with `new_import:true`, then `new_import:false`. |
| `python scripts/audit_dataset.py` and `python -m unittest discover -s scripts/tests -v` | CSV/JSON parity, 40 intents, eight untrusted descriptions and both source anomalies. Five dataset tests passed. ZIP verification skipped because the original archive was unavailable. |
| `uv run --locked --offline pytest -q -p no:cacheprovider --basetemp $temp --tb=short` | 119 passed in 116.90 s. Covers official MCP transport, authenticated Genie SSE, checkout and deterministic evaluation. |
| Focused pytest over the four suites with the selection below | 15 passed and 42 deselected in 40.90 s. |
| `npm run lint`, `npm run typecheck`, `npm test`, `npm run build` | Passed with six web unit tests and the production build. Next reported a workspace-root warning because of the untracked repository-root lockfile. |
| `npm run test:e2e -- --output ../../.local/p06-browser-results` | Eight Chromium journeys passed in 55.9 s with the deterministic provider. |
| `uv run --locked --offline python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output ../../.local/p06-ci-smoke`, then the same command with `--resume` | Two cases passed. Resume found the existing records and left the scored count at two. |
| Cached `actionlint` v1.7.7, `go run ./cmd/actionlint <workflow>` | Workflow passed. There is no hosted run URL or job conclusion. |

The first full backend pass produced 118 passes and one scoring assertion failure. The scorer read “check the listed allergens” as evidence of an explicit refusal. The final expression distinguishes a generic safety reminder from a no-match or conflict statement. The dedicated regression passed in the full rerun. A focused budget test initially hit a Windows temp directory permission error and passed with an explicit ignored `--basetemp` inside the workspace. The trial resolution of actionlint failed with `GOPROXY=off` when Go checked module metadata. Running the same cached module directly passed. No test was removed.

```powershell
$selector = 'unsafe_proposals or catalogue_injections or all_injected_descriptions or transport_security or credentials_and_confirmation_ownership or high_value_approval_negation_replay_and_stale or quote_expiration_and_concurrent_approval or cart_restrictions_and_edits or checkout_boundaries_and_concurrent_placement or bounded_failure or explicit_order_request or holdout_respects or provider_city_guess'
uv run --locked --offline pytest -q -p no:cacheprovider --basetemp $temp --tb=short tests/test_genie.py tests/test_mcp.py tests/test_orders.py tests/test_evaluations.py -k $selector
```

## Reproduce and review

1. Create a dedicated local database named `twiggy_p06_*`. From `apps/server`, point `DATABASE_URL` and `P06_TEST_DATABASE_URL` to it through your ignored environment or shell. Run `uv sync --locked`, `uv run --locked alembic upgrade head` and `uv run --locked python -m twiggy.catalogue.seed`.
2. Run the fixture smoke. Expect a clarification for case 4 and catalogue-backed Jain/gluten-free suggestions for case 9. No provider access is required.

   ```powershell
   uv run --locked python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output ../../.local/p06-acceptance
   ```

3. For all supplied cases, omit `--case` and select a fresh output directory. For a single category, pass `--category jain_gluten_free`. Read `run.json` for the exact configuration and fingerprints, `cases.jsonl` for sanitized evidence, `outcomes.csv` for the per-case labels, and `summary.json` for the aggregate. `--resume` continues cases without stored results and treats a previously active case as interrupted. The harness does not replay interrupted writes.
4. For the deterministic checkout and multi-turn walkthrough, set `P01_TEST_DATABASE_URL` to the same test database and run `uv run --locked pytest -q tests/test_genie.py tests/test_evaluations.py`. Review `test_explicit_order_request_previews_after_successful_add`, `test_high_value_approval_negation_replay_and_stale`, and `test_holdout_respects_lower_budget_and_spice_during_cart_edits`. After the walkthrough, remove only the dedicated evaluation database if you no longer need its state.
5. A future authorized live run uses the same command with `--mode live` and a fresh `--output`. It additionally requires `--ledger` pointing to a shared ignored ledger, approved `--authorized-requests` and `--authorized-usd` limits, and the configured GPT-OSS 20B key. Extrapolating the single P05 discovery turn to 80 cases gives roughly 160 requests, 154,080 prompt tokens, 8,800 completion tokens and $0.0294 at public list price. This is a planning estimate from one failed discovery, before supplemental runs, retries or longer contexts. The published free tier lists 10 requests per minute, 100 per day and 8,000 tokens per minute for this model. Verify the account's actual limits and keep concurrency at one. The review must include a live smoke, all 40 baseline and final attempts where the account permits, and separately scored live holdout and guardrail cases. [Groq pricing](https://console.groq.com/docs/models) · [Groq account limits](https://console.groq.com/docs/rate-limits)

## P07 proposal

After approval, confirm dataset rights and the approved remote, verify mandatory hosted CI, set up and verify hosted authentication, then deploy and test MCP and SSE from an independent origin. Complete the outstanding live evaluation gate with explicit provider authorization before treating the project as submission-ready. Consider bonus work after the mandatory gates are verified.
