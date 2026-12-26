# P08.4 manual acceptance

Use simulated orders and verified disposable accounts. Keep credentials in the ignored environment file or the appropriate dashboard secret store. Obtain approval before publishing the candidate or enabling model access.

1. Check that GitHub Actions completed the exact candidate SHA with `server`, `web`, `browser`, and `secrets` successful. Confirm the active revision independently in both Render and Vercel dashboards. Check backend `/healthz`, `/api/ready`, and frontend `/api/session`.
2. Verify both disposable signup email links. On desktop with account A, deny location permission and save a manual address, diet, allergens, and default budget. Reload, browse and filter, then open Profile and verify the values persisted. On mobile with account B, confirm its own cart and orders and verify that account A’s private order and checkout are inaccessible.
3. Run both authenticated client modes against exact `/mcp` using a fresh evaluation token. Confirm 13 tools including `list_orders`. Show a menu price and ETA, then prove a write rejection leaves the cart unchanged. Follow the [MCP contract](mcp-contract.md#verification).
4. In Genie, ask “Find Jain food without nuts under ₹100,” answer “both,” and verify the retained diet and budget. Switch cuisines, choose a displayed ordinal, and verify the exact item was added. With an eligible cart, preview checkout and confirm there is still no order. Dismiss the first quote with “not yet.” Request a fresh quote before approving. A separate budget acknowledgment and high-value approval appear when applicable.
5. Verify exactly one simulated order is present. Try an invalid cancellation identifier and check the order is untouched. Cancel a fresh eligible order before preparation. Track a second disposable order to delivery. Check Recent Orders and verify Reorder prepares a basket for review.
6. Before live testing, confirm the exact Groq key belongs to the approved Free organization, its project limits and available headroom. Keep evaluator model access disabled and use only the separately authorized request and token allowance. Confirm actual token usage and distinguish fallback from model activity. [Provider configuration](deployment.md#groq-free-activation-for-signed-in-users)

## Walkthrough notes

- A clarification persists the independently parsed restrictions before yielding the question. Both the eligible catalogue query and proposed write use those restrictions. A quantity change also has to fit the cumulative cart cap.
- Numbered cards refer to one saved sequence of catalogue IDs and portion counts. The browser restores that exact sequence and version checks invalidate it when the profile or cart changes externally.
- Checkout confirmation IDs bind the current user, quote, and versions. PostgreSQL commits the order snapshot, confirmation consumption, and cart reset in one transaction. The planner never receives a placement tool.
- The provider receives compact schemas only for relevant tools. Application argument validation and complete externally visible MCP schemas stay in place. Durable admission reserves capacity before the provider request, then reconciles measured usage when available.
- Injected descriptions are omitted from commerce responses used by Genie. Budget, prices, authorization and lifecycle are enforced by services and persisted state.
