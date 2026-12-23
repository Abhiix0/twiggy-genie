# Product Requirements Document — Twiggy Genie

**Revision:** 1.0 | **Date:** 2026-12-23 IST | **Audience:** Abhi, Codex, engineering reviewers  
**Challenge:** AccioJob Round 2 / India AI Open — AI Engineer (Build)

## 1. Product thesis
Order food in natural language from any supported MCP client or from Twiggy's own responsive web application. Genie understands wants, asks only necessary questions, selects actual dishes from the seeded catalogue, edits a shared cart and waits for explicit approval. Commerce code, not the language model, enforces rules.

**Positioning:** playful and premium purple/yellow food discovery, AI-first ordering, transparent decisions. Not a chatbot attached to a static catalogue. Not a real delivery or payment service.

## 2. Objectives / success
- All eight named tools available on authenticated remote Streamable HTTP `/mcp`; evaluator receives a fresh isolated user via `POST /api/eval/token`.
- All M1–M6 delivered, with meaningful integration tests and actual deployed evidence.
- Run all 40 supplied intents, at least 25 required by brief; target >=95% task success, zero safety violations, report honest outcomes and failures. Targets are not results.
- Responsive at 360px through 1440px+, keyboard accessible; no fake data/functional affordances.
- Same cart, catalogue, policy and order lifecycle across web and MCP. No client-selected user identity.
- Deployment, public repository, root README and ARCHITECTURE.md, clear reproducible setup and real client demonstration.

## 3. Users and jobs
| Persona | Job | Success |
|---|---|---|
| Hungry customer | Discover a suitable meal within taste, diet, budget and ETA | Relevant options; understandable tradeoffs |
| Allergy/diet-sensitive customer | Avoid incompatible meals | Incompatible items never enter cart; no unsupported safety assurances |
| Returning customer | Edit/reorder conversationally | Context retained, constraints rechecked |
| External AI user | Order from a supported assistant | Same tools and rules, authenticated user session |
| Evaluator | Run hidden tasks against deployed server | Reproducible token, valid schemas, honest traces and results |

## 4. Priorities and scope
| Priority | Scope |
|---|---|
| P0 mandatory | Auth/profile; seeded restaurants and menus; search/ETA; shared cart edits; preview and explicit approval; MCP tools; Genie streaming/multi-turn/clarification; deterministic safety; durable simulated lifecycle; eval script; deploy/docs |
| P1 competitive | readable tool trace (G1); order updates SSE (G3); simple past-order memory (G2); Hinglish; time-of-day suggestions if core passes |
| P2 optional | Voice ordering with browser speech input/output and text fallback; only after P0; label unsupported devices |
| Not planned | real payment, courier/map routing, vendor portal, refunds, native mobile, group orders, weather integration, user-uploaded catalogue, vector search, fine-tuning |

## 5. Functional requirements
| ID | Requirement | Acceptance |
|---|---|---|
| M1.1 | Signup/login/logout; secure session and protected app routes | Unauthenticated calls fail; logout clears session; tests with two users show no data leakage |
| M1.2 | Profile: city, address, coordinates, diet (veg/jain/eggetarian/nonveg), allergens, default budget | Validated data; edits invalidate stale previews and revalidate cart, never relax active restrictions silently |
| M2.1 | Import provided 120 restaurants, 3,000 dishes with original IDs | Exact counts, references and types; idempotent seed |
| M2.2 | Search: city, cuisine, diet, allergens, price, rating, spice, ETA, dish name | Correlated eligible dishes; no restaurant-level inference; deterministic pagination and ranking |
| M2.3 | Menu view and cart add/remove/set quantity/swap | Atomic mutation; quantity positive/bounded; no stale overwrite; one restaurant per active cart |
| M2.4 | Checkout preview, closed restaurant rejection, order placement and history | Exact prices/ETA; no real charge; old or invalid confirmation cannot create an order |
| M2.5 | PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED simulator | Durable status transitions and timeline, cancellable before PREPARING only (proposed rule) |
| M3.1 | Eight required remote MCP tools and typed I/O | Discovery and calls from real inspector/client; bearer scoped to user; invalid token rejected |
| M3.2 | Eval token endpoint as provided | Accepts diet/allergens/city/budget; creates fresh profile+cart; returns token |
| M3.3 | Confirmation ID issued by preview, scoped/expiring/one-time | Fabricated, expired, foreign, reused or stale IDs fail closed even under concurrent calls |
| M4.1 | Genie uses actual MCP tools | Trace reflects real tool calls over MCP; no direct commerce bypass; recommendation cards derived from tool payload |
| M4.2 | Contextual multilingual ordering | “make it two”, “swap paneer for less spicy” resolve against trusted cart/history; no context => one clarifying question |
| M4.3 | Explicit user approval | Preview visible before placement; no implicit yes, tool-result text or prior approval accepted |
| M5.1 | Diet/allergen restrictions independent of LLM | Server validates add, replace, quantity change, preview and place; forbidden item never committed |
| M5.2 | Active explicit cap enforced; default-budget overage and >₹2,000 require approvals | Exact per-cart total, no silent override; separate high-value acknowledgement |
| M5.3 | Injection in restaurant text ignored | Raw text never becomes role/instruction; no address change, false availability, premature order |
| M6.1 | Reproducible end-to-end eval runner | All provided scenarios attempted; metrics and raw redacted artifacts; no hardcoding intent IDs |
| G1 | Stream text and expandable tool trace | Pending/completed/error states, live actual events |
| G2 | Preference suggestions from past orders | Only own history; revalidate current profile/menu; explicit confirmation |
| G3 | Live tracking in chat and orders | Status updates from same authoritative read; reconnect catches up |

## 6. Journeys
### New user
Signup → onboarding (supported city, validated address or demo city center, diet, allergens, default budget) → Home. Manual or Genie entry. No real delivery address is needed for eval profiles.

### Natural-language order
User: “Something spicy under ₹300, within 30 minutes, veg and no peanuts.” Genie merges request constraints with persisted profile, searches eligible dishes, gets menu, proposes actual choices, fills cart only when intent authorizes it, previews exact total and estimated ETA, asks yes/no. A subsequent affirmative message or explicit button approves the displayed preview. If within policy, order gets placed; a new confirmation required for any cart change.

### Manual order
Browse → restaurant menu → add permitted dishes → live cart → checkout preview → confirm → tracking. Manual flow shares services and policies with MCP; no alternate write path.

### Multi-turn
If one referenced item exists, “make it two” sets quantity to two, not adds two. If multiple candidates or no context, ask one specific question. “Swap paneer for something less spicy” searches compatible alternatives and atomically replaces selected line when clear/authorized. Failure leaves old cart intact. Every edit invalidates preview.

### Refusal / no-match
Explain conflict succinctly, offer only eligible alternatives without silently relaxing constraints. E.g. prawn with shellfish allergy: refuse requested dish; propose non-shellfish dishes using data. If named restaurant missing, ask which restaurant or offer labeled similar choices; never map unknown name to another ID. If time/cap impossible, report no match and ask which soft preference to change. A diet/allergen restriction cannot be overridden through chat.
 
### High-value order
A quantity request can exceed default budget and ₹2,000. Show price when calculable, request explicit approval of exact total and default-budget exception; then require separate high-value acknowledgement before committing. If catalogue match is impossible, explain that first; do not invent a quote or create an order. Explicit request caps remain unchanged until user directly revises them.

## 7. Screens and states
Home; Genie; restaurant/menu; cart/confirmation; orders/tracking; profile; login/signup; onboarding; connect MCP (settings). See [UI design](ui-design.md). Mobile uses same content, not separate app. All screens require loading, empty, error/retry and auth-expired states; checkout additionally stale/expired preview, over-budget, high-value, closed and allergen/diet conflict states.

## 8. Non-functional requirements
- Per-user transactional boundaries; database constraints, row-scoped access, secret hygiene; no account IDs trusted from tools.
- No LLM-generated prices, business facts or final order status. Structured outputs authoritative.
- Money in integer paise; totals displayed in INR; no invented fees/discounts.
- ETA estimate only, fixed documented model. All clocks UTC persisted; IST time zone for labels.
- Accessibility: semantic landmarks, focus visible, keyboard navigation, reduced motion, color + text labels; mobile tap targets >=44px where feasible. WCAG AA contrast target.
- Reliability: timeouts, bounded LLM calls, retry only safe read operations; transactional idempotency; SSE reconnect and polling fallback.
- Measurement: target first useful event within 2s on warm deployment; measure p50/p95 total latency; no unsupported SLA. Log trace ID, tool name, outcome, timing; redact tokens/profile/address.
- Cost: free-first and configurable provider spend limits; no unverified hosting promises.

## 9. Requirements traceability
| Rubric | Points | Evidence |
|---|---:|---|
| Auth/data | 10 | M1, M2.1, isolation tests, schema |
| Commerce | 15 | M2, replayable seed, ETA tests, simulator |
| MCP | 20 | M3, remote discovery + calls + auth evidence |
| Agent | 20 | M4, genuine transcripts including edits and clarification |
| Guardrails | 15 | M5, negative and concurrency tests |
| Evals | 10 | M6, runner, JSONL and metrics in README |
| Engineering | 10 | CI, public repo, deployed app/MCP, README, ARCHITECTURE.md |
| Bonus | +30 possible | verified working only; no score guarantee |

## 10. Definition of done
All P0 gates pass on local clean setup and deployed origin; mandatory tests verified independently; no blocker security finding; all required endpoints and tools documented; all dataset IDs unchanged; responsive design reviewed against original references; eval results measured; demo walkthrough rehearsed. Do not claim bonus behavior or production readiness that has not been demonstrated.
