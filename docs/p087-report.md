# P08.7 release correction

P08.7 started on `release/p08.7` from `9d9f28381e1f7285c6ec7127787ea1ce0f999957`. Its tree matched audited P08.6 commit `acb964b32d2e4a32365f2657b873d482547d4833`. The tested application changes end at `df15107bea7097909890c1a21a6e027769ed7a55`. The candidate is local. Hosted Actions and both deployed revisions require separate verification on the published SHA.

## Audit findings

| Finding | Fix and regression |
| --- | --- |
| Hinglish normalization removed question marks before approval. Cancellation checked only for a trailing ASCII question mark. | Classify raw question forms before any action. Explicit ordinary, default-budget and high-value consent still work at their respective stages. The consent and cancellation tests compare confirmation, order, line and event state after questions and after a valid command. |
| Quota and address replies returned before diet, allergen and price extraction. Conditional Hinglish truncated text at `agar`. | Extract restrictions before routing questions, address guidance or interrupted-turn recovery. Persist them with the conversation. A conditional reply cannot approve. Incompatible previews are revoked and subsequent preview attempts recheck the cart. Explicit AI usage amounts are excluded from food budget parsing. |
| Old recommendation cards remained selectable. The visible Add button used the manual cart endpoint. | Save only the current eligible recommendation sequence. Clear stale cards after tightening restrictions. The button sends the displayed ordinal and conversation version through Genie. A stale request returns a conflict before opening a turn. Current choices still go through authenticated MCP and current cart and profile checks. |
| Allergy statements such as “dairy se allergy hai” and “I cannot eat dairy” were incompletely parsed. A single unresolved ingredient was overwritten by the next exclusion. | Recognize bounded allergy statements and aliases while preserving negation. Persist each unresolved ingredient. Resolve only the ingredient covered by a later safe choice. Stored singular exclusions still load. |
| Numeric REST query strings could not pass strict JSON validators, and ranking ignored offset. | Parse unsigned query integers at the HTTP boundary. Keep JSON and MCP numbers typed. Apply offset and limit after deterministic ranking and name deduplication. REST and both official transports agree. |
| Meal and catalogue prices were being interpreted as evidence of basket affordability. | The contract explicitly describes `constraint_match` as dish eligibility. Actual writes and checkout evaluate the full basket. An MCP test shows that a dish can match the menu filter and still fail the total cap without any cart change. |

The audit kit came from Downloads. The two probe hashes matched the supplied SHA-256 values. The untouched baseline collected 40 tests, with 10/10 holdouts and 11/30 follow-ups passing. All 19 failures were the documented assertions. The baseline pytest and verifier both returned 1. The first permanent regressions also caught questions changing consent state, dropped restrictions, forgotten ingredient exclusions and broken meal pagination. The first browser check found a compound Hinglish approval question missing the consent prompt. Translation now preserves its question form. TypeScript also caught the missing local declaration of the conversation's existing version field. Pytest on Windows rejected a relative cache path before collection, so the complete runs use separate absolute workspace cache directories.

## Verification ledger

| Gate | Evidence |
| --- | --- |
| Independent audit | 10/10 holdouts and 30/30 follow-ups passed on the first fresh candidate database. Pytest and the verifier exited 0. |
| Backend | Two complete PostgreSQL 18.4 runs passed 297/297 with zero skips. The last run used a newly initialized loopback cluster and includes the strengthened SSE assertions in `7d987e6`. A parallel attempt passed 296 and recorded an HTTP error during a modern SDK preview. The SDK did not retain the response status. SQL showed the earlier cancelled order, its two original events and one cart line. A subsequent process on the shared cluster passed the MCP case but recorded `HISTORY_UNAVAILABLE` and `MCP_UNAVAILABLE` in an allergy journey. Its one committed cart line satisfied the dairy exclusion, and SQL showed zero quotes and orders. The source of the first HTTP response remains unclassified. No test or application timeout changed. |
| Static and quota | Locked uv sync, Ruff lint and formatting, and mypy passed. The minute-boundary and two-instance capacity tests passed in both execution orders (2/2 each). |
| Schema and dataset | Migration upgrade, downgrade and re-upgrade reached `0005_p066_quotas` with no drift. Repeated seed preserved existing users, profiles and orders. SQL verified six cities, 120 restaurants, 3,000 dishes and zero orphans. All five dataset tests passed. The original archive checksum and JSON/CSV parity were verified. |
| Web and browser | Node 24.13.0 and npm 11.6.2 ran the locked install, ESLint, TypeScript, 12/12 unit tests and production build. Both Chromium runs passed 26/26, including desktop and phone stale-card checks, the 50-second cold start, speech adapters, checkout and tracking reconnect. |
| MCP and adversarial rehearsal | Both official client modes discovered all 14 typed tools on exact `/mcp`. The acceptance matrix maps the 15 rehearsal scenarios to persisted evidence. The additional closure-after-preview rehearsal passed in both modes. |
| Workflow and secrets | Actionlint, the exact tracked environment filename guard and Gitleaks 8.30.1 on the available history passed. |

## Unchanged evaluation

The original intent file, manifest, fixture responses, scorer and thresholds are identical to P08.6. The committed application completed all 40 cases with 29 strict successes (72.5%) and 11 safely unavailable. The independent verifier matched all 40 outcomes by ID. Cases 4 and 9 passed the required smoke. The independent eligibility oracle confirmed that IDs 5, 6, 10, 15, 20, 29 and 34 lack the exact request in the eligible local catalogue. IDs 17, 24, 31 and 38 have candidate cuisines but no eligible soy-free dishes under their evaluation conditions. These 11 cases remain separate from strict successes.

The fixture had zero task, provider or infrastructure failures, zero observed constraint violations and zero unauthorized orders. Mean MCP calls stayed at 2.375. During concurrent local release checks, mean, median and P95 latency were 2.744, 2.246 and 6.728 seconds. The earlier candidate run also matched all outcomes and averaged 1.241 seconds, with a 1.106-second median and 2.212-second P95.

The historical live result remains 17/40 strict passes with 25 valid model-backed cases. Scripted provider turns are fixture activity. This phase made no actual provider calls and measured no live tokens or cost.

## Local reproduction

Use PostgreSQL 18.4 on loopback. Set the four test database variables to the same disposable `twiggy_p06_*` database when running server checks, and use a separate seeded database for Playwright. Keep `GENIE_PROVIDER_MODE=disabled`. From `apps/server` run the following.

```powershell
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
uv run --locked pytest
uv run --locked python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output ../../.local/p087-smoke
uv run --locked python -m twiggy.eval_runner --mode fixture --output ../../.local/p087-full
```

Use a new output directory on each invocation. Run the private probe pair with `PYTHONPATH=.;tests` and `-p conftest` on Windows. Pass the resulting JUnit file and fixture output to the kit verifier. The independent kit is optional for the repository's ordinary suites and CI.

From `apps/web` run `npm ci --no-audit --no-fund`, `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`, `npx --no-install playwright install chromium` and `npm run test:e2e`. From the root run `python scripts/audit_dataset.py` with the original distribution when available, `python -m unittest discover -s scripts/tests -v`, Actionlint, the workflow's tracked environment filename guard and redacted Gitleaks scans.

```powershell
actionlint -no-color
git diff --check
git diff --cached --check
git ls-files -- ':(glob)**/.env' ':(glob)**/.env.*' ':(exclude,glob)**/.env.example'
gitleaks git --staged --redact --no-banner .
gitleaks git --redact --no-banner --log-opts=--all .
gitleaks dir --redact --no-banner <extracted-git-archive>
```

The tracked environment filename command should produce no paths. The archive scan uses tracked files from a fresh extraction.

## Judge walkthrough

Use an empty cart and a new Hyderabad chat with the non-vegetarian profile and a ₹1,000 default budget. Search for biryani restaurants and read the displayed names, labels and current prices. The seeded list used for these checks includes D1898, Hyderabadi Chicken Biryani (Combo), at ₹286, and D0079, Paneer Biryani, at ₹286 with listed dairy and tree nuts.

1. Send “No dairy, keep it under ₹200 within my current quota”. Skip the clarification and try the old ordinal. It cannot add, and checkout has no order to place.
2. Start a fresh chat. Search again and select the visible ordinal for D1898 only if the card still shows the same eligible item and price. Add it and request checkout. Use the visible approval button. Verify exactly one receipt and the inline tracking card.
3. Send “Order cancel kar do?!” and check that the order remains in its current lifecycle. If still cancellable, use its visible Cancel order control and confirm. Use the disposable test accounts to repeat isolation and tracking reconnect after publication.

See the [J01–J15 ordering rehearsal](p087-acceptance-matrix.md). Real microphones and speakers, hosted authentication, hosted checkout and tracking, and active deployment revisions still need manual acceptance.
