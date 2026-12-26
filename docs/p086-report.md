# P08.6 release correction evidence

The independent audit and origin/main both identified 0a5d2e4f196aa7ebe606e74a54885b84b630620c at the start of this phase. Work took place on the local release/p08.6 branch. GitHub confirmed that server, web, browser and secrets succeeded on the audit base. The correction needs its own hosted run and deployment verification after publication approval. [Audit base Actions run](https://github.com/Abhiix0/twiggy-genie/actions/runs/51978368392)

## Findings and corrections

| Audit finding | Correction and evidence |
|---|---|
| Hinglish contrast lost a price limit, ETA or exclusion and kept stale ordinals | Normalize applicable restrictions before deciding whether a turn can act. Clear the selected ID, recommendation snapshot and portion context before clarification. Revoke a pending Genie quote when restrictions change. New tests exercise all three reported sequences, inspect stored restrictions and verify an existing cart stays intact. |
| Dinner ranking dropped exclusions or ignored the named dish | Normalize both common “without” forms and negative variants. Ask about ambiguous nuts and retain the meal request. Block unsupported ingredient exclusions until the user chooses an applicable supported policy. Pass a dish-only query to the typed meal tool before meal ranking. The first new lunch test exposed the overlap between a dish name and a cuisine name. A separate follow-up probe then reproduced paneer cards after “paneer nahi”. The final regression preserves that unverified exclusion until the user explicitly clears it and checks that subsequent search, ordinal and checkout preserve database state. |
| Per-item wording became an aggregate limit only | Bind price to its scope and persist both unit and whole-cart limits. Validate against current canonical paise amounts through discovery, cart, preview and placement. Legacy checkout snapshots omit the new field when unset. |
| Cancellation questions and speech immediately cancelled orders | A typed question asks for clarification. A spoken command opens the owned tracking card and directs the user to its existing explicit control. At action time the cancel endpoint checks ownership and the preparation deadline. The typed imperative and authenticated MCP command retain their contracts. |
| Favourites depended on first opening order detail | Use the saved delivery deadline and injected clock to read effective delivery. Cancelled orders remain excluded, and recommendation reads leave lifecycle rows intact. A 25-order test confirms that older orders cannot influence a tie in the most recent 24 eligible deliveries. |
| The demo picked a second card that exceeded ₹900 when doubled | The final disposable Hyderabad rehearsal returned D0997 as the first displayed card at ₹399. Two portions totalled ₹798. A third was rejected with REQUEST_BUDGET_EXCEEDED, and the same REST cart version and lines remained. The browser journey also checks the visible voice cancellation confirmation. |

The unchanged external audit reproduced **nine failures and one pass** before the changes, then returned **ten passes**. Diagnostic source and traces remain outside the tracked tree. The [acceptance matrix](p086-acceptance-matrix.md) maps the 15 rehearsal scenarios to the tests. The dedicated regression selection passed 69 cases, and both orders of the quota pair passed.

An early restriction implementation treated a hypothetical voice-approval amount as an operative cap. The existing voice test caught the unintended quote change. Constraint extraction now keeps applicable restrictions in contrast clauses and excludes the hypothetical clause from policy changes. A first standalone demo check also compared the SDK result shape with the REST result shape. The recorded demo compares two authenticated REST cart reads around the rejected edit.

## Disconnect recovery and public probes

The intentional post-commit disconnect test passed in the server rehearsal and on a separate repeat. It recovered the persisted cart quantity and version on the next turn and verified that the next turn did not duplicate the mutation. The Chromium interrupt journey passed during the full run and in three deliberate repetitions. The disposable servers released their listener ports afterward. The audit's SDK BrokenResourceError did not recur in the captured runs. The pinned SDK source documents that cancellation can close its receive stream while forwarding an SSE event, which its handler may log as a parse error. SDK code and logging configuration remain intact.

The public session, health and readiness probes returned HTTP 200. The frontend reported configured authentication with a signed-out session. The Render health request took about 22.9 seconds and the following readiness request took about 3.7 seconds. The active deployment revisions, authenticated hosted flows and physical microphones or speakers remain unverified for P08.6.

## Original evaluation

The case 4 and 9 smoke passed. The final full fixture evaluation completed all 40 cases and matched the P08.5 outcome for every case ID. It recorded 29 strict passes, 11 safe-unavailable cases, zero task, provider and infrastructure failures, zero observed constraint violations and zero unauthorized orders. Mean tool calls were 2.375. Mean, median and P95 latency were 2,194.15 ms, 1,859.5 ms and 5,056 ms. Other verification jobs shared the local machine during this run. The 30 provider calls were fixture responses. There was zero live model usage and no measured token consumption or cost. The historical live baseline remains 17 strict passes out of 40 and 25 valid model-backed cases.

The independent catalogue check reproduced seven city/meal combinations with no exact candidate (5, 6, 10, 15, 20, 29 and 34). Soy excluded every otherwise-eligible open vegetarian Chinese candidate in cases 17, 24, 31 and 38, with 85, 17, 51 and 16 candidates respectively. The data, manifest, fixtures and scorer remain unchanged.

## Local release checks

| Check | Result |
|---|---|
| Backend | 253 passed, 0 failed and 0 skipped on each of two fresh PostgreSQL 18.4 databases. The runs took 436.78 and 432.56 seconds using pinned Python 3.14.2. The only warning in each full run was the local Windows pytest cache write warning. |
| Independent audit | 10 passed, 0 failed, 0 skipped on the final code. |
| Web unit suite | 12 passed, 0 failed, 0 skipped. Locked install, ESLint, TypeScript and the production build passed. |
| Chromium | 24 passed, 0 failed, 0 skipped on pinned Chromium 161.0.8219.4. The suite included responsive widths from 360 to 1920 px, keyboard navigation, reduced motion, browser speech test doubles and the simulated 50-second cold start. |
| Catalogue tests | 5 passed, 0 failed, 0 skipped. The source and the original distribution archive checksum were verified. |
| Authenticated MCP | Both official modes discovered 14 tools at exact /mcp, including list_orders and meal_recommendations. The independent owner checks and typed-schema checks passed in both modes. |
| Static checks | Ruff lint and format check, mypy, Actionlint and staged diff checks passed. |

Windows Git matched the tracked root .env.example as private under the workflow's original exclusion pathspec. The explicit recursive glob now exempts only files named .env.example. The corrected check was exercised with root and nested public examples and private environment filenames before being committed.

## Reproduce the verification

Use the [locked workflow commands](../README.md#reproduce-ci-checks) with disposable loopback PostgreSQL. On Windows set a distinct workspace-owned pytest temporary directory for each run.

From apps/server, set DATABASE_URL and the workflow's P00_TEST_DATABASE_URL, P01_TEST_DATABASE_URL and P06_TEST_DATABASE_URL to the intended isolated database.

```powershell
uv sync --locked
uv run --locked ruff check twiggy migrations tests
uv run --locked ruff format --check twiggy migrations tests
uv run --locked mypy twiggy migrations tests
uv run --locked pytest --basetemp ../../.local/p086-final1-tmp --tb=short
uv run --locked alembic upgrade head
uv run --locked alembic downgrade base
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked alembic check
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output ../../.local/p086-final-fixture-smoke
uv run --locked python -m twiggy.eval_runner --mode fixture --output ../../.local/p086-final-fixture-full
```

Use fresh paths for each rerun. Run the full suite against a second fresh database with a second temporary directory. Run the quota minute-boundary and shared-capacity tests in both argument orders.

From apps/web, set P05_TEST_DATABASE_URL to a separate seeded database and use the existing Playwright configuration.

```powershell
npm.cmd ci --no-audit --no-fund
npm.cmd run lint
npm.cmd run typecheck
npm.cmd test
npx.cmd --no-install playwright install chromium
npm.cmd run build
npm.cmd run test:e2e
```

From the repository root, run the data and release checks. The archived-source scan takes a path extracted from git archive of the release revision.

```powershell
python scripts/audit_dataset.py --archive <original-distribution-zip>
python -m unittest discover -s scripts/tests -v
actionlint -no-color
gitleaks git --redact --no-banner --log-opts=--all .
gitleaks dir --redact --no-banner <archived-tracked-source>
git diff --check
```

The disposable database round trip ended at Alembic head 0005_p066_quotas without drift. Two seeds on the populated evaluator database preserved existing user, profile and order rows. The fixture catalogue contains six cities, 120 restaurants, 3,000 dishes and no orphan dishes. The supplied distribution ZIP matched SHA-256 c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f.

Use the [judge walkthrough](p085-demo-walkthrough.md) with a disposable vegetarian Hyderabad account at ₹900. After an approved publication, verify the exact Actions revision and both deployment dashboards. Check two-user isolation, real desktop and mobile sign-in, physical speech permission, explicitly approved simulated checkout, tracking reconnect, deliberate cancellation and delivered favourites.
