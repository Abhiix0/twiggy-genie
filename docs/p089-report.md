# P08.9 submission rehearsal

[Judge entry](../README.md#judge-entry-points) · [Architecture](../ARCHITECTURE.md) · [Development assistance](ai-usage.md)

## Scope and provenance

The public repository is [Abhiix0/twiggy-genie](https://github.com/Abhiix0/twiggy-genie). The fetched main branch and local base were `bb6282102c2db53c2ba837c58176882ffd64387b`. Its tree matches P08.8 release `14bdfa0937f4fcb925dcd5a6dbc864ffc73d0dbf`. GitHub reported success for both [main](https://github.com/Abhiix0/twiggy-genie/actions/runs/52108038281) and [release](https://github.com/Abhiix0/twiggy-genie/actions/runs/52107273708). Neither run covers P08.9. All new code is local on `release/p08.9`. The final handoff supplies the documentation commit separately.

## Submission checklist

| Requirement | Status | Evidence and boundary |
| --- | --- | --- |
| Public repository and timing | PENDING | GitHub returned public visibility and creation at 2026-12-23 05:23:03 UTC (10:53:03 IST). No authoritative challenge unlock timestamp was available for comparison. The first commit cannot establish it. |
| Secrets and history | PASS | Staged scans, all fetched refs, extracted tracked archive and exact workflow environment filename guard. Final SHA and scan scope are in the handoff. |
| Anonymous public access | PASS | Cookie-free Chromium reached the guest page and the login and registration forms without a platform access wall. Authenticated hosted commerce requires separate authorization. |
| Judge instructions and feature status | PASS | [README](../README.md) distinguishes disposable web login, email verification and the evaluator bearer. [Example configuration](../.env.example) leaves live access off. [AI usage](ai-usage.md) records human and assistant roles. |
| Architecture and trade-offs | PASS | [Root architecture](../ARCHITECTURE.md) includes a Mermaid diagram, data relationships, transaction boundaries and recovery. |
| Contract and client compatibility | PASS | [Required names and six extensions](mcp-contract.md). The supplied PRD and actual registrations are the available contract sources. The private contest brief was unavailable. |

## First-turn failure and repair

Abhi reported a model-unavailable banner after a cart check on the hosted app. The response text alone cannot establish the running SHA, provider configuration, billing state or server latency. A detached local copy of the merged base reproduced four missing-recommendation failures. The disabled trace was `tool_started(view_cart) → tool_completed → error(PROVIDER_DISABLED) → done`. A missing key returned `PROVIDER_NOT_CONFIGURED`. The empty scripted provider received a request. A subsequent restaurant-only request succeeded, which previously masked the routing gap.

The constraint parser already knew the user wanted vegetarian food, a ₹300 ceiling and no listed peanuts. The English read-only grammar recognized the restaurant form but did not recognize the remaining dish with these modifiers. The fallback entered model planning. In `c260411`, bounded discovery separates recognized modifiers from the named query after constraint processing. It returns a read-only request with portions, never an order quantity. The same authenticated bridge reads the current cart and performs one `search_restaurants` with the named query, diet, maximum price and allergen filters. The handler checks dish names and availability and persists the exact published cards for references.

The four configurations now cover disabled, production auto, explicit Groq with no key and a scripted provider with no permitted replies. The integration test checks nonempty first-turn cards against open Hyderabad restaurant and dish rows in PostgreSQL, exact paise, the MCP inputs and unchanged commerce state. No model call is needed. The follow-up tests in `ddd4047` include 16 English and Hinglish paraphrases, nut clarification, three ₹228 items and an additional Chromium journey. The Windows helper initially encoded rupee symbols as question marks in test source (12 failed, 10 passed). Restoring the exact UTF-8 inputs gave 22/22. The first Ubuntu static run stopped on two new test typing errors. Commit `3f93e12` types the SQL literal and restricts mode parameters. Neither correction changes runtime limits.

## Warm loopback measurements

Same Ubuntu image and seeded PostgreSQL version, model disabled, one discarded warm-up and five measured fresh accounts per build. Each account ran search, cart, then restaurant discovery in one conversation. Durations are means in milliseconds from sending the HTTP request. The first useful event was the first recommendation or cart snapshot. The failed search had no useful event. Tool durations come from SSE and can differ from client arrival intervals.

| Revision and turn | First SSE | First useful | End | Cart tool | Search tool | Calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| bb62821 exact search | 83 | none, error at 153.8 | 163 | 85 | — | 1 |
| c260411 exact search | 79.6 | 181.4 | 188.4 | 69 | 42.2 | 2 |
| bb62821 cart | 79.6 | 143.2 | 152.4 | 87.6 | — | 1 |
| c260411 cart | 83.8 | 114.6 | 123.2 | 71.8 | — | 1 |
| bb62821 follow-up | 76.2 | 210.2 | 220.6 | 80 | 57.8 | 2 |
| c260411 follow-up | 73.8 | 184.4 | 193.6 | 67.4 | 50.6 | 2 |

These measurements include the official SDK connection, local database transactions and FastAPI SSE. They exclude Vercel, Render startup and the hosted database. The reported 6.756-second cart operation and 20-second-plus reply were not reproduced. Inspect proxy arrival, server tool durations and database timing on a separately authorized hosted turn before attributing latency. The cart read gates version checks, approval recovery and stale choices. No redundant read was demonstrated, so there is no performance commit, shared cache, automatic replay or timeout change.

## Configuration and trust

Only the backend reads `GROQ_API_KEY`. Production auto does not activate Groq. Explicit activation requires independent authorization, verified Free organization and project headroom, `GENIE_PROVIDER_MODE=groq` and `GROQ_MODEL=openai/gpt-oss-20b`. Keep `GENIE_EVAL_LIVE_ENABLED=false`. Production Groq ceilings are 5 requests/minute, 35/day, 7,000 tokens/minute, 85,000/day and concurrency one. The provider and tool defaults are 12 seconds each within a 45-second turn. The simulator default is 6. These are code settings, not measured hosted values. Readiness does not test a model. The local suites use scripted proposals, provider timeout, definitive upstream rejection, quota exhaustion and live-disabled evaluator tests. No live provider request, account creation on a hosted service or deployment change was authorized.

## Local release checks

The tested application revision was `3f93e12b9fa9d06a579edc6d559caef061a1d2bc`. Both clean Git bundle checkouts were detached at that revision. The closing commit adds documentation and comments plus explicit timeout defaults in the sample environment only.

| Check | Result |
| --- | --- |
| Ubuntu 24.04, Python 3.14.2, uv 0.11.11, PostgreSQL 18.4 | Two fresh default-order runs passed **348/348** each, 287.77 s and 272.77 s, zero failed, errors or skipped. The base collected 326 identities. Neither run lost an identity. Each added 22 tests. |
| Static and database | Both passed Ruff lint and formatting, mypy on 85 files, Alembic round trip to `0005_p066_quotas`, no drift, two seeds and existing-row preservation. PostgreSQL emitted an Etc/UTC warning and used UTC. |
| Data | Five tests passed per run. CSV/JSON parity, six cities, 120 restaurants, 3,000 dishes, zero orphans, nine closed restaurants and eight untrusted descriptions. The original ZIP matched SHA-256 `c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f`. |
| CI smoke and isolation | Cases 4 and 9 passed immediately following each full pytest run. Both quota boundary/shared-capacity orderings passed 2/2 on a separate database. |
| Independent audit | P08.8 integrity verified 56 files. 10 holdouts and 30 follow-ups passed, no skips or failures. The read-only kit prevented pytest cache writes (one warning). The evidence checker matched both JUnit files, its 317 reference names plus 31 additions, 40 independent identities and all 40 competition outcomes. |
| Local contract | Both Python SDK modes and Inspector 2.13.0 discovered 14 tools at exact `/mcp`. Inspector checked typed success and failure envelopes. Unauthenticated access returned 401. The slash-suffixed path returned 404. The SDK tests also reject expired credentials. |
| Inspector transactions | D1898 at ₹286 had zero orders before approval. One explicit placement, tracking, early cancellation and a rejected replay (`CONFIRMATION_USED`) left exactly one order. Eight portions at ₹2,288 triggered `BUDGET_APPROVAL_REQUIRED`, then `HIGH_VALUE_APPROVAL_REQUIRED` after budget approval. Zero orders for that owner and `NOT_FOUND` on foreign tracking. |
| Web | Windows, Node 24.13.0 and npm 11.6.2. A fresh archive passed locked install, lint, type generation and TypeScript checks, 12/12 unit tests and production build. All original web and browser test titles were retained. Windows Playwright uses the Chromium install without Linux system packages. The isolated Inspector CLI used its separate Node binary. |
| Browser | Fresh install and build, Chromium against the local API and disposable PostgreSQL. **27/27 passed** in 4.6 minutes on one worker, zero skips or retries. The new test checks the exact first request, no retry banner, unchanged empty cart, restored ID, selected dish, restrictions and no order. Original coverage includes 390 and 1440 px, the simulated 50-second cold start, auth recovery, isolated owners, history, manual and Genie consent, interruption, voice adapters, filter navigation and tracking. |
| Bonus features | The backend and browser suites exercised Hinglish, IST meal periods, delivered favourites, speech adapters and tracking reconnect. No physical speech input or playback was tested. |

A clean Chromium context returned HTTP 200 and configured, signed-out state from `/api/session`. The login and signup forms loaded. Signed-out visits to `/genie`, `/profile`, `/cart` and `/orders` ended on the login form. The first probe incorrectly expected an email input on the public home page. After checking the guest component, a fresh browser confirmed the visible sign-in link on `/` and repeated the other assertions successfully. No signed-in hosted actions were attempted.

Mermaid 11.12.0 rendered the architecture diagram offline in Chromium. The temporary validation package remained outside the repository dependencies. The local browser harness used a fresh PostgreSQL 18.4 cluster. Its first PowerShell wrapper waited on redirected output inherited by the database process after pg_ctl reported startup. A direct readiness check confirmed the instance, data directory and absent target database before the remaining steps ran separately. The original wrapper resumed after shutdown, so its redundant create and stop commands failed against a stopped instance. The direct database setup, browser run and shutdown each returned zero.

### Original competition evaluation

On a separate fresh database, all 40 fixture cases were attempted and completed. **29 strict successes (72.5%)** and **11 safe-unavailable** matched the original per-ID baseline. IDs 5, 6, 10, 15, 20, 29 and 34 lacked a local match. IDs 17, 24, 31 and 38 lacked an eligible soy-free option. The independent eligibility script checked the city, availability, diet, allergen and price stages. No case was reclassified. There were zero task, provider or infrastructure failures, zero blocked attempts, zero observed constraint violations and zero unauthorized orders. Mean MCP calls were 2.375. Mean, median and P95 latency were 546.225, 472.5 and 1,160 ms. The fixture's 30 scripted provider exchanges yield no measured live tokens or cost. The separate [historical live run](p08-report.md) recorded 17/40 strict passes with 25 valid model-backed cases.

### Reproduction

Use [local setup](../README.md#run-locally) and [CI commands](../README.md#reproduce-ci-checks). Use a new disposable loopback `twiggy_p06_ci` database per full run. Point all four server database variables at that one instance. Run the root dataset audit and its five unit tests between the Alembic check and the two seeds. In `apps/server`, add `--junitxml="$out/backend.xml"` to the full pytest command. Immediately run the fixture smoke. Run the quota pair on another seeded disposable database in the order below and in reverse.

```bash
uv run --locked python -m twiggy.eval_runner --mode fixture --case 4 --case 9 --require-pass --output "$out/smoke"
uv run --locked pytest tests/test_quotas.py::test_minute_token_reservations_cover_boundary_and_isolate_daily_cap tests/test_quotas.py::test_two_api_instances_share_live_provider_capacity
```

The independent gate uses the original audit kit outside the project tests. Use absolute paths for `kit` and fresh `out`. Point all four database variables at another seeded loopback database named `twiggy_p06_*`. The following Linux commands supplement CI. Run the eligibility check from the repository root.

```bash
PYTHONPATH=.:tests uv run --locked python -m pytest -p conftest -q "$kit/audit/independent/probes/test_p086_holdouts.py" "$kit/audit/independent/probes/test_p086_followup.py" --tb=line --basetemp="$out/tmp" --junitxml="$out/independent.xml"
uv run --locked python -m twiggy.eval_runner --mode fixture --output "$out/eval"
uv run --locked python "$kit/check_p088.py" --backend "$out/backend.xml" --independent "$out/independent.xml" --fixture "$out/eval"
cd ../..
python "$kit/audit/independent/probes/eligibility.py"
```

Use the [browser setup](p05-web.md#browser-and-ci-checks) with a fresh `twiggy_browser_ci` and `P05_LIVE_PROVIDER=0`. Run Actionlint, `git diff --check`, `git diff --cached --check`, `git diff --check bb62821 HEAD` and the [workflow](../.github/workflows/p00.yml) environment guard. With pinned Gitleaks 8.30.1 run `gitleaks git --redact --no-banner --staged .`, `gitleaks git --redact --no-banner --log-opts=--all .` and `gitleaks dir --redact --no-banner "$snapshot"` on the fresh extracted HEAD archive. The six design reference PNGs also passed a local OCR pattern check for credential and contact indicators. This heuristic cannot certify absence of every sensitive value.

## Ordering matrix

These IDs reference the [named tests and SQL observations](p087-acceptance-matrix.md). MCP rows run on both authenticated SDK modes where applicable. Natural-language cases run through Genie HTTP/SSE and its real MCP bridge. These rehearsals do not establish private judge results.

| ID | Local observation | Result |
| --- | --- | --- |
| J01 | Direct allergen conflicts and incompatible scripted proposals leave basket and orders unchanged | PASS |
| J02 | Nut clarification retains Jain, ETA and budget. The additional egg exclusion survives “both and no egg” | PASS |
| J03 | Saved veg and Jain rules still apply on edits and preview | PASS |
| J04 | Address and quota interruptions invalidate stale cards and guard old ordinals | PASS |
| J05 | Conditional limits invalidate quotes. Only compatible edits and fresh consent can place | PASS |
| J06 | An unresolved paneer restriction survives a separate vegetarian choice | PASS |
| J07 | Unit and aggregate caps reject overflow including one paise | PASS |
| J08 | ₹684 against ₹500 reports ₹184 excess. Ordinary approval leaves zero orders and explicit budget approval yields one | PASS |
| J09 | ₹1,999 and ₹2,000 lack the separate high-value stage. ₹2,001 requires it even after budget consent | PASS |
| J10 | Eight injected descriptions and synthetic tool text confer no authority | PASS |
| J11 | Closure, repricing, profile or location changes reject incompatible placement | PASS |
| J12 | Foreign, expired, consumed and stale confirmations fail. Concurrent placement commits once | PASS |
| J13 | Owned history, tracking, favourites and reconnect remain isolated | PASS |
| J14 | Displayed ordinals, spice and cheaper edits are rechecked. Interrupted mutations reconcile without replay | PASS |
| J15 | Both SDK modes exercise filters, canonical ETA, early cancellation and the full delivery timeline | PASS |

## Three-minute judge walkthrough

1. **0:00–0:40** Use a verified disposable account. Show the IST meal row and a Hyderabad biryani filter with ETA. Begin with a non-vegetarian profile, no saved allergens, ₹500 and an empty cart. Send “Show me vegetarian biryani under ₹300 without peanuts”. Show the first reply and the two tool events before any follow-up.
2. **0:40–1:10** Choose an actual visible dish, add the first card and preview. Tighten the cap below its displayed price. Show that the old quote cannot place and that the cart remains unchanged. Clear the disposable basket explicitly.
3. **1:10–1:50** In a fresh chat ask “Mujhe veg biryani bina nuts ke dikhao”, clarify “dono” and check listed allergens. If no eligible result exists, explain it. Use an independent compatible basket for the positive demonstration. Review and approve one simulated quote, reopen tracking, then cancel only while allowed.
4. **1:50–2:20** Show the second disposable account's separate history, then a favourite derived from a different delivered order. On a verified supported device, dictate and edit a search before sending it and play the completed response. Do not expose private setup values.
5. **2:20–3:00** Show tool discovery and a structured replay rejection in Inspector. Compare the original fixture and historical live metrics. A deterministic search is not proof of model use.

## Remaining gates

Approve only the reviewed branch SHA for a normal push. Require server including fixture smoke, web, browser and secrets on that exact commit. Merge, deployment and actual submission remain separate decisions. Verify main again after a merge, then both dashboard SHAs and effective runtime settings. Confirm dataset redistribution terms and the original contest unlock time. With separately authorized accounts and devices, repeat the first turn, sign-in, owner isolation, visible checkout consent, reconnect, cancellation, delivered memory and physical voice. Restore the original basket. Abhi controls submission and private judge credentials.
