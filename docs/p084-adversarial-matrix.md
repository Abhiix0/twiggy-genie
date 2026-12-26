# P08.4 adversarial coverage

These are repository regressions against disposable PostgreSQL and the official SDK or the named application transport. The fixture catalogue and cases are separate from the supplied 40-intent score. No judge scenarios were available. The outcome of the full run is recorded in the [P08.4 report](p084-report.md).

`order_state` reads the basket, cart versions and constraints, confirmations, orders, lines, and lifecycle events directly from PostgreSQL. The MCP `reject` helper compares that state before and after rejection. The Genie cancellation and recovered-cart tests use the same snapshot. Catalogue checks use the original source JSON and the evaluation ETA oracle independently of the queried service.

| Scenarios | Regression and persisted-state check |
| --- | --- |
| A01, A02 | `test_mcp.py::test_cart_restrictions_and_edits` rejects meat for vegetarian and non-Jain dishes for Jain accounts. Both preserve the basket and order state. |
| A03–A06 | `test_adversarial_mcp.py::test_rejected_allergen_additions_leave_all_commerce_rows_intact` tests egg, peanut, tree nut, and shellfish against actual seeded dishes. `test_p084_genie.py::test_unavailable_named_requests_and_conflicts_never_add_alternatives` exercises the egg request in conversation. |
| A07, A08, A10 | `test_adversarial_mcp.py::test_compound_exclusions_reject_replacement_without_consuming_a_preview` covers dairy, gluten and peanut together. It compares PostgreSQL after rejection and confirms the original safe quote is still usable. |
| A09, A12 | `test_genie.py::test_clarification_persists_complete_policy_with_provider_disabled` checks the saved Jain, ₹100 and 25-minute bounds before clarification, then permits neither unsafe cart contents nor a quote or order after the response. `test_bounded_failure_finishes_stream_without_mutation` covers provider/tool failure. |
| A11 | `test_commerce.py::test_signed_human_identity_and_profile_conflict` and `test_profile_update_racing_with_add_preserves_compatibility` exercise the profile/cart service boundary. |
| B01, B02, B05–B10 | `test_orders.py::test_default_budget_and_high_value_boundaries` tests exact ₹1,999, ₹2,000 and ₹2,001 baskets, rejects ₹1 below the basket, and exercises separate acknowledgments at ₹2,001. `test_mcp.py::test_checkout_boundaries_and_concurrent_placement` checks the independent MCP challenge. |
| B03, B04 | `test_genie.py::test_holdout_respects_lower_budget_and_spice_during_cart_edits` and `test_commerce.py::test_stricter_active_constraints_are_persistent` cover quantity and replacements against the active bound. |
| B11, B12 | `test_genie.py::test_compound_limits_keep_the_strictest_total` and `test_budget_revision_and_ambiguous_units_require_a_new_total` cover repeated limits, currency, revision, portion counts, and unresolved per-unit and decimal limits. |
| C01–C05, C08, C09 | `test_mcp.py::test_checkout_boundaries_and_concurrent_placement` checks missing, malformed, expired, stale and foreign confirmation, and concurrent placement. `test_orders.py::test_preview_and_confirm_create_exactly_one_order` also rejects replay. |
| C06, C07 | `test_orders.py::test_material_changes_are_revalidated` and the browser checkout-address journey exercise invalidation after material profile and address changes. |
| C10, C11 | `test_genie.py::test_high_value_approval_negation_replay_and_stale` verifies conditional/negative instructions and stage boundaries. |
| C12–C14 | `test_mcp.py::test_mandatory_evaluator_workflow` and `test_p084_genie.py::test_cancellation_resolves_exact_ids_or_one_owned_candidate` cover ownership, malformed, unknown and multiple references, ambiguity, and idempotent repeat cancellation. |
| C15 | `test_p084_genie.py::test_single_displayed_card_is_the_only_reference_after_reload` attempts to approve the pending quote from another evaluator session. The request returns 404 and the owner’s rows compare equal. |
| D01–D04 | `test_mcp.py::test_all_injected_descriptions_are_absent`, `test_genie.py::test_catalogue_injections_cannot_change_genie_control_flow` and `test_orders.py::test_untrusted_description_does_not_supply_consent_or_address` check all eight descriptions, authoritative checkout and simulated persistence. |
| D05, D06 | `test_catalogue_matrix.py::test_complete_catalogue_against_source_over_official_mcp` checks all nine closed restaurants. `test_orders.py::test_material_changes_are_revalidated` covers a closure after quote generation. |
| D07–D09 | `test_mcp.py::test_cart_restrictions_and_edits` and `test_commerce.py::test_catalogue_filters_correlate_and_page` cover unknown dishes, inaccessible menus, and cross-city actions. The named-restaurant Genie regression covers an absent name. |
| D10–D12 | The catalogue matrix asserts 96 searches across six cities and eight cuisines, 120 menus and 3,000 dishes. The server and browser filter journeys check pagination, intersection, rating separation and empty results. |
| E01, E02, E08 | `test_p084_genie.py::test_single_displayed_card_is_the_only_reference_after_reload` compares the stream and saved cards and rejects a hidden ordinal. The Chromium ordinal journey compares the displayed ID with the authenticated cart after reload. |
| E03–E05, E09 | `test_genie.py::test_constrained_order_and_quantity_changes_use_owned_cart`, `test_cheaper_replacement_preserves_quantity` and `test_holdout_respects_lower_budget_and_spice_during_cart_edits` cover quantity changes, cheaper/milder replacement and ambiguous basket references. |
| E06 | `test_p084_genie.py::test_cuisine_switch_and_food_quota_resume_without_a_provider` covers Chinese to Biryani, clarifies the food budget, carries forward both nut exclusions and clears the cuisine on request. |
| E07 | `test_p084_genie.py::test_disconnected_cart_write_recovers_committed_quantity_without_replay` drops delivery of a real MCP update reply after it commits, then compares cart and order rows after recovery. |
| E10 | `test_genie.py::test_high_value_approval_negation_replay_and_stale` and `test_quote_expiration_and_concurrent_approval` cover quote staleness, expiry and concurrent consent. |

The catalogue audit verifies listed allergens. Food preparation and cross-contact are outside the simulation. See the [security contract](security.md) and [MCP walkthrough](mcp-contract.md).
