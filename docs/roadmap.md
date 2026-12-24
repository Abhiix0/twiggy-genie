# Implementation roadmap — Twiggy Genie
**Planning date:** 23 Dec 2026 IST. Deadline previously discussed: 27 Dec 11:59 PM IST; verify the actual portal deadline and availability window before starting. Target submit 27 Dec by 8 PM IST. No phases implemented yet.

## Operating rules
- P00 → P08 gates; Codex may implement only approved phase. No giant one-shot generated repo. Each phase: explain design, implement, test, independently review, manual smoke, atomic commits, phase report and explicit human acceptance.
- User should understand architecture and be able to explain every trust boundary; code reviews include diff and run actual product, not just accept AI completion claims.
- Prioritize 100 base rubric points before bonuses; target free infrastructure without assuming free hosting works. If behind schedule cut voice, memory, time suggestions, fancy animation, not safety/evals.
- Public GitHub repo created after brief unlocks; verify challenge submission rules, ensure no secrets, no live private user data, no dataset redistribution violation. No external push/deploy without user authorization.
- Every phase report: commit SHA(s), files changed, command and output summary, actual failing/passing tests, manual steps, screenshots/logs where useful, limitations, decisions/ADRs and next gate. Use atomic logical commits; do not fake timestamps or pass results.

## Day-by-day phases
| Phase | Target | Deliverables | Gate / learning |
|---|---|---|---|
| P00 Foundation & risk spike | Dec 23 AM | repo scaffold, docs/assets, pinned versions, config, CI, DB connectivity, seed audit, deployment and MCP/SSE hello spike | run clean setup; verify provider tool calling and actual hosted streaming feasibility; learn app lifespan and auth transport |
| P01 Commerce + identity | Dec 23 PM | migrations, seed, profile auth, eval token, catalogue filters/ETA, cart services, REST, safety rules | fresh two users; 120/3000 parity; invalid additions fail; version/race tests; explain relational design |
| P02 Checkout & simulator | Dec 24 AM | quote, confirmation transaction, explicit cap/default/high-value protocol, immutable orders, durable timeline/cancel, REST | stale/expired/replay/foreign/race tests; single order under concurrent calls; restart-safe simulated lifecycle |
| P03 MCP | Dec 24 PM | official SDK, exact /mcp, 8 tools, extensions, bearer, typed result/error schema, Inspector/client setup | real deployed or local transport and auth; deployed smoke; explain protocol vs REST, human consent boundary |
| P04 Genie agent | Dec 25 AM | bounded loop, provider adapter, conversation state, real MCP client, ask/act, approval gates, SSE and tool traces | genuine natural-language scenarios, one clarification, no placement before yes, second confirmation; trace real |
| P05 Responsive frontend | Dec 25 PM – Dec 26 AM | design tokens & UI shell, all primary and utility routes, real commerce, Genie, cart, tracking, connect | desktop/mobile manual + Playwright, errors and streams; image references not fake data |
| P06 Evaluation and adversarial | Dec 26 | all 40 initial evals, metrics/JSONL, independent constraints, failure fix and rerun, real MCP/agent tests | >=25 attempted mandatory, aim 40; zero safety violations, honest results, no untested claims |
| P06.6 Production hardening | Before P07 | Compound allergen handling, grounded Genie responses, shared PostgreSQL usage limits, secure startup and deployment rehearsal | Local regressions and deterministic evaluation evidence. Hosted and live gates remain separate. |
| P07 Selected bonuses & production | Dec 26 PM – Dec 27 AM | G2/G3 if not done, Hinglish, time suggestions, optional voice, production deploy/docs and responsive polish | each bonus real demonstration, otherwise cut; full deployed smoke |
| P08 Submission + walkthrough | Dec 27 before 8 PM | clean public repo, links, README/ARCHITECTURE, eval outputs, demo and walkthrough notes | checklist, cold external verification, no blockers, actual portal submission by user |

## P00 detail
- Inventory repo/current branch and data licence rules; do not overwrite unrelated files.
- Adopt docs; scaffold web/server with tested versions; .gitignore, .env.example, config validation; minimal tests.
- Establish local Postgres (Docker or managed sandbox), test migrations plan. Audit data, checksum; seed validation script with exact IDs/types/parity/anomalies; no production writes.
- Verify official SDK transport mounted at exact /mcp using a temporary non-commerce hello tool only in dev; real client initialize/list/call with auth mock/scoped dev token. Remove prototype tool before P03. Test SSE warm and cold through candidate hosting and provider model tool call with minimal synthetic payload, measure actual availability; don't deploy without authorization or claim production.
- Decision log: exact SDK/dependency versions; hosting region/quotas/cold start/timeout; provider/model tested; database and auth approach; whether fixed project deadline/availability differs from plan.
- Gate: all skeleton checks, test-local DB, verified data count/checksum, documented hosting/provider risk with fallback; no invented paid commitment. See P00 prompt.

## P01 tasks
- Migrations and seed, profile/auth/eval token, normalization, owner-scoped repositories, catalog query and ETA service, cart add/set/remove/replace + version constraints, endpoints, golden data fixtures.
- Automated tests exact dataset ID lookup, no matching query, all diet/allergen combinations, correlations, prices, city, open flag, transaction failures, default overage draft, explicit total hard cap.
- Manual exercise: two users, signup, profile edit, search, safe add, allergen blocked and closed blocked; inspect DB.
 
## P02 tasks
- Commit checkout schema with quote snapshot and expiration, repeated preview invalidation, locks and uniqueness, approval/extra flags, no LLM direct access, simulated transitions and cancellation.
- Test missing/fake/expired/stale/foreign/used IDs, price/profile/availability changes, two concurrent placements, boundary exactly ₹2,000 and above, default-budget override, explicit cap. Restart with fake clock; SSE status polling logic.
 
## P03 tasks
- Mount verified SDK, authenticate all requests, register 8 required tool definitions, output schemas and business codes; add extension tools. Real official SDK client over actual HTTP endpoint; test list and all calls, no redirect/route collisions, bearer rejection. Include curl for evaluator token, tested client config (no real token). Confirm external trust boundary.
 
## P04 tasks
- Provider-neutral adapter structured tool calls; persist conversation, current constraints, bounded loop. Actual MCP transport; no direct service shortcuts. Direct human consent gate outside LLM. Streaming typed events; trace and metric hooks; tests for invalid JSON, timeout, unknown tool, two-turn edit/ambiguity, multiple simultaneous turns, approvals and injection.
 
## P05 tasks
- Implement token theme, route shell, source UI assets as references, responsive navigation, auth/onboard/profile, home/menu, chat and cart, checkout/tracking/settings. Use canonical API and state cache; handle loading/empty/errors/stale/disconnect. Playwright real backend and fixture test modes clearly distinguished.
 
## P06 tasks
- Implement [evals](evals.md), run all original intents using real provider, supplemental adversarial suite, report measured success/violations/tool calls/latency/cost. Investigate and document real failure, fix and rerun without gaming dataset. Block release on safety violations.
 
## P07 tasks
- Live status SSE and order memory if feasible, Hinglish test coverage and suggestions from actual available data, voice only if core gates all pass; keyboard/text fallback. Full deploy with user permission and smoke at public origin. Check provider spending, logs, cold start/availability and secrets. Remove dead feature controls and dev hello tool.
 
## P08 acceptance checklist
- [ ] Public repo created after brief unlock; clean history/secret scan.
- [ ] Actual deployed web URL and /mcp endpoint accessible externally; documented tested MCP client.
- [ ] /api/eval/token valid exact JSON shape creates isolated fresh profile and token.
- [ ] All required eight tools discoverable, valid schemas, confirmation protocol.
- [ ] Genie natural language + multi-turn + clarification + explicit approval.
- [ ] Safety negative suite and concurrency zero violations; no known critical issue.
- [ ] All catalogue data and IDs intact; closed blocked; simulator restart-safe.
- [ ] Desktop/mobile manual and browser tests complete; all empty/error states.
- [ ] >=25 sample intents attempted E2E and honest measured report (target all 40).
- [ ] README (setup, architecture, links, token curl, evals, limitations), root ARCHITECTURE.md.
- [ ] Demo covers one normal order, one allergen trap, one ambiguity, one high budget, one injection, real MCP, one real eval failure/fix.
- [ ] User verifies submission date/status and service stays available for required window.

## Walkthrough rehearsal
1. Why confirmation ID lives in deterministic backend, not prompt: replay, tampering, version and transaction, external client trust limitation.
2. Ask vs act: explicit intent, referenced cart context, missing ambiguity, direct approvals and bounded tool loop.
3. Actual eval failure and change: show initial artifact, root cause, patch and rerun. Do not choose hypothetical failure as measured.
4. Explain MCP message flow, token scope, route mounting, why agent uses same tools, transactions/ETA assumptions, free-hosting risk.
