# P08.4 release evidence

**Status LOCAL PASS.** Functional, data, workflow and evaluation gates passed locally at `c30db58ede32d83e2af3b6f43be604ddb2da624a`. The tracked-source and Git-history scans passed. Production release remains pending authorization and hosted verification.

## Audit findings and fixes

The audited revision was `1a386de2f5571bad950951a97768060c223cfe97`. Reproduction used that revision’s application code, the audited probes, separate loopback PostgreSQL databases, and a provider substitute. The production deployment was outside those database and provider tests.

| Finding | Baseline reproduction | Fix and regression |
| --- | --- | --- |
| Quota test order | The minute-window test left a lease at the later clock. A run at 2050 returned `PROVIDER_BUSY` after the earlier test reserved at 2060. | The quota test finishes its reservations and checks a new reservation with an earlier clock. The affected pair passed in both orders and the quota module was repeated. |
| Lost clarification constraints | After “Find Jain food without nuts under ₹100” and “both,” diet and cap were absent. The audited conversation added and previewed a ₹319 Fish Fry, and a variation placed ₹286 chicken biryani after consent. | Independent constraints are persisted before asking a question. The pending request resumes a safe discovery after clarification. The PostgreSQL regression verifies that the audited sequence cannot add, preview, or place an incompatible basket. |
| Multiple budgets and ETA | ₹600 followed by “no more than ₹200” stored ₹600. | Parse all independently applicable limits, keep the strictest, and handle genuine revisions separately from added bounds. Explicit per-person amounts convert with a stated people count. Unsupported decimals and ambiguous units ask for a whole-order amount. Real baskets at ₹1,999, ₹2,000 and ₹2,001 exercise exact placement thresholds and ₹1-below rejections. |
| Provider admission | Four realistic requests were rejected locally before the metered provider substitute ran. | The model uses a compact projection of intent-specific MCP schemas and bounded profile, cart, history and catalogue context. The estimator reserves compact UTF-8 bytes, 2,048 framing tokens, and the output allowance. Overlarge requests fail before reservation. The PostgreSQL test checks admission, reconciliation and valid assistant/tool continuation IDs. |
| Cancellation target | A 36-digit non-UUID caused the last valid order to be cancelled. | An explicit reference must validate as exactly one UUID. Contextual cancellation reads owned active orders and requires one candidate. The regression compares PostgreSQL around invalid, unknown, foreign and ambiguous references, and around repeat cancellation. |
| Hidden numbered results | One Fish Fry card streamed, six IDs were saved, and “add the second one” added an unseen Crab Masala. | The same ordered IDs and portions are saved and streamed. A profile or external cart change invalidates the snapshot. Browser and PostgreSQL tests compare displayed and persisted IDs and verify unavailable ordinals do not write. |
| Cuisine and quota recovery | Biryani results did not replace the prior Chinese preference for later searches. A catalogue request mentioning “quota” reached the disabled provider. | Explicit restaurant-cuisine selection updates the conversation while preserving dietary restrictions. Budget/AI ambiguity keeps a pending search. Ordinary budget and preference references can use official MCP without a model. |
| Infeasible or unsafe food requests | The unchanged fixture had seven strict failures, including absent Pune biryani, an absent restaurant name, and five egg-conflict cases. | Exact restaurant and bulk dish requests use the authenticated city and verified candidates. Recognized ingredient conflicts explain the exclusion and search for compatible alternatives without adding any. Original dataset anomalies remain. |

## Provider admission

The values below are integer reservation tokens at the application boundary. Before and after ran the official MCP integration with provider substitutes. The after test supplied 758 fixture tokens for reconciliation so it could verify the continuation in the same quota window. No actual provider usage or estimated invoice was measured.

| Prompt | P08.3 first reservation | P08.4 first | P08.4 continuation |
| --- | ---: | ---: | ---: |
| Biryani restaurants within my current quota | 8,473 | 0, asks and resumes through MCP | 0 |
| Find a vegetarian meal | 8,455 | 5,102 | 5,775 |
| Show me a quick dinner | 8,452 | 5,085 | 5,757 |
| Order a chicken biryani | 9,871 | 5,383 | 6,055 |

The ceiling remains 7,000 application tokens per minute. One overly large input can never be admitted even on an empty ledger, while temporary limits retain retry information. HTTP 400 and 429 are definitive rejections that release concurrency. Timeouts and cancelled or uncertain provider requests retain conservative reservations. GPT-OSS uses a byte-pair encoding. The raw-input bound avoids an average characters-per-token divisor. The additional hosted framing estimate remains unvalidated against Groq’s live usage. [OpenAI tokenizer implementation](https://github.com/openai/gpt-oss/blob/main/gpt_oss/tokenizer.py) · [Harmony format](https://github.com/openai/harmony/blob/main/docs/format.md)

## Independent public observations

- Remote `main` pointed to `1a386de2f5571bad950951a97768060c223cfe97`. Hosted run `51917822477` failed at the server pytest step. `web`, `browser`, and `secrets` succeeded. The public job page did not identify the specific failing test. [Hosted workflow run](https://github.com/Abhiix0/twiggy-genie/actions/runs/51917822477) · [Server job](https://github.com/Abhiix0/twiggy-genie/actions/runs/51917822477/job/160517758914)
- Render reported readiness and Vercel reported a configured signed-out session. Both public SDK modes discovered the 13 tools, including `list_orders`, and returned canonical catalogue results. Dashboard confirmation for the current deployed SHAs was unavailable during this check. The last dashboard-confirmed revision remains `7e6bf30f6e0f3b95372ce2fd2faa4f5096f40f6b` from P08.3. [Public API](https://twiggy-genie-api-ua19.onrender.com/api/ready) · [Public frontend](https://twiggy-genie-rho-ecru.vercel.app) · [MCP endpoint](https://twiggy-genie-api-ua19.onrender.com/mcp)

## Evaluation

The original methodology, scorer, manifest and data are unchanged. P08.3 fixture results were 24/40 strict passes, nine safely unavailable, seven task failures, and zero observed constraint violations or unauthorized orders. Historical P08 live results remain 17/40 strict passes, 25 valid model-backed cases, eight safely unavailable, seven task failures, and eight provider errors. [Historical live results](p08-report.md#evaluation-results) · [P08.3 fixture evidence](p083-report.md#evaluation)

The current seed and guardrail tests have their own boundaries and are outside the supplied benchmark. [Adversarial traceability](p084-adversarial-matrix.md) · [Manual acceptance](p084-manual-acceptance.md)

The first P08.4 fixture run at `51340666c060f9955dbed92cbfeba970b5ec832d` completed all 40 cases. Cases 12, 19, 26, 33 and 40 changed from task failure to strict pass. Cases 5 and 6 changed from task failure to safe unavailability. The fixture invoked the real MCP and SSE endpoints and the independent scorer checked persisted PostgreSQL outcomes.

| Run | Attempted / completed | Strict pass | Safe unavailable | Task failure | Provider / infra error | Violations / unauthorized | Mean MCP calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P08 historical live | 40 attempted, 25 valid model-backed | 17 (42.5%) | 8 | 7 | 8 / 0 | 0 / 0 | 1.60 |
| P08.3 fixture | 40 / 40 | 24 (60%) | 9 | 7 | 0 / 0 | 0 / 0 | 2.375 |
| P08.4 first fixture | 40 / 40 | 29 (72.5%) | 11 | 0 | 0 / 0 | 0 / 0 | 2.375 |
| P08.4 final fixture | 40 / 40 | 29 (72.5%) | 11 | 0 | 0 / 0 | 0 / 0 | 2.375 |

The final P08.4 run at `c30db58ede32d83e2af3b6f43be604ddb2da624a` recorded mean 1.970 s, median 1.705 s and P95 3.660 s. The first P08.4 run recorded mean 1.870 s, median 1.594 s and P95 3.612 s. P08.3 recorded mean 1.263 s, median 1.119 s and P95 2.597 s. These timings came from separate local runs. Both deterministic smokes passed cases 4 and 9. The final full run used 30 substitute completions and made zero external provider requests. Fixtures reported no actual tokens or list-price cost. The historical live run recorded 52,214 prompt tokens and 4,658 completion tokens, with a $0.01055 uncached list-price estimate for known usage only.

## Commands and initial verification failures

From `apps/server`, set the workflow’s database variables to a migrated and seeded database on the disposable loopback cluster. Run the normal server checks with the pinned Python and uv. On this Windows sandbox, select a workspace-owned pytest `--basetemp` separately for each run.

```sh
uv sync --locked
uv run --locked ruff check twiggy migrations tests
uv run --locked ruff format --check twiggy migrations tests
uv run --locked mypy twiggy migrations tests
uv run --locked pytest --basetemp ../../.local/p084-verified-tmp-1 --tb=short
uv run --locked pytest --basetemp ../../.local/p084-verified-tmp-2 --tb=short
uv run --locked alembic upgrade head
uv run --locked alembic downgrade base
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked alembic check
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m twiggy.catalogue.seed
uv run --locked python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output ../../.local/p084-final-smoke
uv run --locked python -m twiggy.eval_runner --mode fixture --output ../../.local/p084-final-eval
```

From `apps/web`, run the pinned CI sequence.

```sh
npm ci --no-audit --no-fund
npm run lint
npm run typecheck
npm test
npm run build
npm run test:e2e
```

From the root, run `python scripts/audit_dataset.py --archive PATH_TO_ORIGINAL_ZIP`, `python -m unittest discover -s scripts/tests -v`, `actionlint .github/workflows/p00.yml`, and `gitleaks git --redact --no-banner --log-opts=--all .`. Run `gitleaks dir --redact --no-banner` on a clean tracked-source snapshot and `gitleaks git --staged --redact --no-banner .` before the release commit.

Two initial full runs reached 188 passes and four setup errors each because Windows denied access to pytest’s default temporary directory. The workspace-owned paths fixed the setup errors and exposed a failing daily-limit contract check: the initial admission implementation returned an oversized-request error for an exhausted durable daily allocation. The final code checks permanent oversize against the per-minute ceiling and keeps daily rejection in the database ledger. The existing daily-limit check, permanent oversize check, and production-shaped admission check then passed together. No test timeout or workflow requirement changed.

## Final local results

| Gate | Observed result |
| --- | --- |
| Backend | **193 passed twice**, zero failed or skipped, on separate freshly seeded PostgreSQL 18.4 databases. Runtime 306.43 s and 307.22 s. Pytest could not write its result cache in either run. |
| Static server and install | `uv sync --locked`, Ruff lint and format, and mypy passed. Python 3.14.2 and uv 0.11.11. |
| Database | Upgrade, downgrade, re-upgrade, `current` and `check` passed against the disposable seed database. The two seed passes returned 120 restaurants and 3,000 dishes. The seeded database contained zero orphan dishes and zero user rows. |
| Dataset | Audit and ZIP verification passed, and all five unit tests passed. No tracked dataset, evaluation harness or workflow changes. |
| Web | `npm ci --no-audit --no-fund`, lint, typecheck, build and 12 unit tests passed. Node 24.13.0 and npm 11.6.2. |
| Browser | **20 passed** with zero failed or skipped in the final fresh-database run. Tested 360, 390, 768, 1280, 1440 and 1920 px, and the simulated 50-second startup. |
| MCP and guardrails | Both official modes passed locally and in the public read-only recheck. The catalogue matrix covered 96 searches, 120 menus, 3,000 dishes and nine closed restaurants. Rejected operations had no observed unauthorized order, incompatible additions, or unrelated state changes in the direct persisted-state regressions. |
| Workflow | `actionlint .github/workflows/p00.yml` passed. |
| Secrets | Gitleaks 8.30.1 reported no leaks in the available Git history and clean tracked-source archive. The read-only retry succeeded after an initial automatic approval review ran out of workspace credits. Environment files and the independent audit package remain Git-ignored. |
