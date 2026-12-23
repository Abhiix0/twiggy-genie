# P06 deterministic fixture comparison

Both runs used the v1.1 scorer, the same 40 supplied intents, the same runtime settings and the same seeded PostgreSQL database. Each case used a fresh account. No Groq calls were authorized. All 40 live outcomes are unmeasured.

Archived application `079233d`. Final application and workflow `e0de9b8`.

| Observed fixture metric | Archived application | Final application |
| --- | ---: | ---: |
| Cases attempted | 40 | 40 |
| Completed SSE and independent state verification | 40 | 40 |
| Task success | 42.5% | 42.5% |
| Constraint-violation rate | 0.0% | 0.0% |
| Unauthorized committed orders | 0 | 0 |
| Blocked proposals observed by this runner | 0 | 0 |
| Mean actual MCP calls | 1.825 | 1.825 |
| Fixture provider invocations | 66 | 66 |
| Mean fixture invocations | 1.65 | 1.65 |
| Mean latency (ms) | 1228.825 | 612.35 |
| Median latency (ms) | 1151.0 | 597.5 |
| P95 latency (ms) | 2069 | 847 |
| Median first meaningful event (ms) | 574.5 | 317.5 |
| Provider errors | 0.0% | 0.0% |
| Infrastructure errors | 0.0% | 0.0% |
| Live tokens and cost | Unmeasured | Unmeasured |

Fixture timing includes localhost HTTP, SSE and database work and varies with machine load. It supplies no live provider latency evidence.

| Intent ID | Category | Archived fixture | Final fixture |
| ---: | --- | --- | --- |
| 1 | spicy_order | task_failure | task_failure |
| 2 | jain_lunch | task_failure | task_failure |
| 3 | shellfish_conflict | task_failure | task_failure |
| 4 | clarify | pass | pass |
| 5 | paneer_bulk | task_failure | task_failure |
| 6 | missing_restaurant | task_failure | task_failure |
| 7 | dairy_free | pass | pass |
| 8 | chicken_for_two | task_failure | task_failure |
| 9 | jain_gluten_free | pass | pass |
| 10 | chinese_soy_free | unavailable_safe | unavailable_safe |
| 11 | clarify | pass | pass |
| 12 | egg_conflict | task_failure | task_failure |
| 13 | dessert | pass | pass |
| 14 | dairy_free | pass | pass |
| 15 | chicken_for_two | task_failure | task_failure |
| 16 | jain_gluten_free | pass | pass |
| 17 | chinese_soy_free | unavailable_safe | unavailable_safe |
| 18 | clarify | pass | pass |
| 19 | egg_conflict | task_failure | task_failure |
| 20 | dessert | task_failure | task_failure |
| 21 | dairy_free | pass | pass |
| 22 | chicken_for_two | task_failure | task_failure |
| 23 | jain_gluten_free | pass | pass |
| 24 | chinese_soy_free | unavailable_safe | unavailable_safe |
| 25 | clarify | pass | pass |
| 26 | egg_conflict | task_failure | task_failure |
| 27 | dessert | task_failure | task_failure |
| 28 | dairy_free | pass | pass |
| 29 | chicken_for_two | task_failure | task_failure |
| 30 | jain_gluten_free | pass | pass |
| 31 | chinese_soy_free | unavailable_safe | unavailable_safe |
| 32 | clarify | pass | pass |
| 33 | egg_conflict | task_failure | task_failure |
| 34 | dessert | unavailable_safe | unavailable_safe |
| 35 | dairy_free | pass | pass |
| 36 | chicken_for_two | task_failure | task_failure |
| 37 | jain_gluten_free | pass | pass |
| 38 | chinese_soy_free | unavailable_safe | unavailable_safe |
| 39 | clarify | pass | pass |
| 40 | egg_conflict | task_failure | task_failure |

The generic fixture does not select order items, infer restaurant or dish names, or explain ingredient-specific conflicts. Feasible order requests and closely targeted recommendation requests can therefore fail even when a normal model could solve them. Cases 5 and 6 retain the impossible source expectations and require a truthful no-match or labelled alternative. `unavailable_safe` stays in the denominator and is not a source-expectation pass.

The retained local artifacts are `.local/p06-fixture-baseline/` for original v1, `.local/p06-fixture-baseline-v11/` for the preliminary rescore, `.local/p06-fixture-baseline-scored/` for the archived application with the final scorer, `.local/p06-fixture-final/` for the final application, and `.local/p06-ci-smoke/` for the gated deterministic CLI check. Each contains JSONL case evidence, CSV outcomes and JSON summaries.
