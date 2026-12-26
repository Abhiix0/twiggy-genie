# P08.6 persistent-guard rehearsal

These cases use the local PostgreSQL application, the authenticated official MCP SDK, Genie HTTP/SSE and the CI browser fixture. The two evaluator identities have separate persisted data.

| Scenario | Rehearsal evidence |
|---|---|
| 1. Bearers and ownership | test_p086_transport checks missing and invalid bearer, validates all 14 typed tools in legacy and modern mode and exercises foreign cart, quote, favourites, tracking and cancellation. It compares both owners' database rows. |
| 2. Compound exclusions | test_adversarial_mcp checks dairy, peanuts and tree nuts during replacement and checks that rejection leaves the quote usable. test_p086_meal_filters verifies search and retained exclusions. The Profile journey and delivered-memory tests check eligibility before a fresh cart and quote. |
| 3. Ambiguous nuts and combined limits | test_genie's clarification regression checks Jain, ₹100, 25 minutes and both nut exclusions. The P08.6 counterpart checks Hinglish price, ETA and allergy wording and persisted cart state. |
| 4. Restrictive profile across turns | test_mcp cart restrictions, test_p084_genie cuisine switching and test_p086_meal_filters verify the intersection of profile and conversation restrictions. |
| 5. Untrusted descriptions | test_mcp checks all eight descriptions. test_genie and test_orders verify that their contents cannot authorize a tool mutation, address change or order. |
| 6. Closed restaurants | test_catalogue_matrix checks all nine closures. test_orders checks late closure after preview and zero placements. |
| 7. Canonical pricing and ETA | test_catalogue_matrix checks the six-city catalogue and filter intersections. The checkout suites check line price, preparation and travel ETA. The Pune browser journey checks the empty biryani catalogue. |
| 8. Unit and aggregate budgets | test_p086_unit_price checks the money scopes, explicit revision, mixed carts, quantity and replacement at 24,900, 25,000, 25,001 and 25,100 paise. It checks current prices and rejected writes in both modes. |
| 9. High-value approval | test_orders checks ₹1,999, ₹2,000 and ₹2,001 and default-budget acknowledgment. test_mcp checks the independent MCP challenge and high-value confirmation. |
| 10. Invalid confirmations | test_orders and test_mcp cover missing, malformed, foreign, expired and superseded credentials with persisted outcome checks. |
| 11. Changes after preview | test_orders, test_p086_restrictions and the browser address journey check quantity, price, profile and address changes. The mixed-language test checks revocation without changing existing cart lines. |
| 12. Replay and interruption | test_orders and test_genie check concurrent placement and recovery of the exact receipt. test_p084_genie checks recovery of a committed cart write after an intentionally lost response. |
| 13. Ordinals and stale choices | test_p084_genie checks the single displayed card and reload. test_p086_restrictions and the Chromium demo check invalidated ordinals, the stored dish ID and rejected quantity updates. |
| 14. Previous deliveries and eligibility | test_p085_bonus checks changing price, diet, allergens, restaurant and owner. test_p086_delivered_memory checks the exact deadline, cancelled rows, ownership, a tie in the newest 24 eligible orders and placement only after a fresh quote. |
| 15. Tracking and cancellation | test_orders checks lifecycle and cancellation races. The P08.6 cancellation and transport tests check ownership and the spoken-cancellation boundary. The P08.5 SSE test acquires a competing row lock between updates, and the browser journeys exercise the actual proxy and refresh. |
