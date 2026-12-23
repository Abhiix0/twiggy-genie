# P01 commerce and identity report

**PASS for the required local P01 gates.** A clean backend environment and real PostgreSQL database passed the migration, seed, security, concurrency and REST checks. Abhi’s P01 review and the external checks below remain open.

## Delivery

P01 adds the PostgreSQL commerce schema, repeatable source import, verified human identity, isolated evaluator identity, profile policies, catalogue discovery and transactional carts. The [REST inventory and acceptance walkthrough](p01-api.md) include the exact methods, input units and example requests. Existing web routes still provide the shell, and the gated P00 MCP SDK route still provides the hello spike.

The initial checkout matched all four approved P00 commits and had a clean worktree. The canonical dataset and all six UI references are unchanged. The private challenge brief and original ZIP were unavailable. The existing public-rules conflict on the due date still needs the portal’s answer, as recorded in the [P00 report](p00-report.md).

## Architecture and decisions

- **Schema.** Alembic adds `0002_p01_commerce` after the P00 baseline. The private `twiggy` schema contains `users`, `profiles`, `access_tokens`, `restaurants`, `dishes`, `carts`, `cart_items` and `catalogue_seeds`. UUIDs identify owned rows. The original IDs identify catalogue rows. Composite cart-line foreign keys bind each line to the restaurant on both the dish and cart. The unique owner key allows one cart per profile. Alembic keeps its revision table in `public`. Readiness uses that revision plus the seed record and both catalogue counts.
- **Seed.** The original audit now shares validated canonical JSON with the importer. One transaction takes a PostgreSQL advisory lock, inserts missing IDs and checks the full stored values. A changed canonical JSON digest for an existing version or mismatched stored values aborts the transaction. The provenance row preserves the input file digests and original import timestamp. Reseeding leaves customer rows and the original untrusted descriptions intact. Pune has no biryani, and Spice House 7 is absent. Safe REST summaries omit all eight instructional descriptions.
- **Identity.** PyJWT verifies Supabase ES256 or RS256 signatures against the configured project JWKS, with issuer, audience, expiry, issued-at, UUID subject and authenticated role checks. The key set is cached for 60 seconds. First valid profile provisioning commits the provider mapping, profile and cart together. Local signed-key fixtures exercised the verifier. Each evaluator request creates a different user, simulation profile and cart and returns a 256-bit random bearer. Only its SHA-256 hash, scope, ownership and expiry/revocation state are stored. Evaluator scope allows its own profile reads and commerce and restricts profile edits to verified human users. The public issuance limit is per peer and process. [Supabase token verification](https://supabase.com/docs/guides/auth/jwts)
- **Policy and discovery.** The strictest applicable diet and union of known allergen exclusions apply to a dish. Discovery applies all filters to each candidate dish, then groups and paginates the matches. Same-city candidate selection and explicit sort tie-breaks keep results deterministic. ETA uses clamped Haversine distance and ceiling-rounded travel minutes at 20 km/h. The cart uses the longest dish prep time. Opening hours are parsed for overnight coverage, and the seeded `is_open` flag determines simulation availability.
- **Cart transactions.** A request owns one SQLAlchemy transaction that commits before the success response. A cart or profile write locks the profile row first and cart row second. The service checks `expected_version` after locking, validates the entire candidate basket and then persists its lines. Profile edits run the same basket check and require an explicit cart resolution for an incompatible edit. The cart and profile versions both advance after a successful profile edit. Rejected writes roll back. Hard limits tighten across mutations and persist until explicit clear. Prices, totals, default budgets and persisted request caps are integer paise. The default-budget and strictly-above-₹2,000 flags describe a draft.

## Verification

Backend verification used a fresh locked virtual environment, isolated native PostgreSQL 18.4 databases and actual loopback HTTP through Uvicorn. The frontend commands used the existing clean P00 check copy, whose tracked files were hash-compared with the current worktree.

| Command or check | Evidence |
|---|---|
| `uv sync --offline --locked` | Installed 52 packages into the fresh environment from the existing cache. |
| `uv run --offline --locked ruff check twiggy migrations tests` and `ruff format --check twiggy migrations tests` | All checks passed and 32 files were formatted. |
| `uv run --offline --locked mypy twiggy migrations tests` | No issues in 32 source files. |
| `uv run --offline --locked alembic upgrade head`, `downgrade base`, `upgrade head`, `check`, `current` | Migration round trip on an isolated DB, no schema drift, `0002_p01_commerce (head)`. Readiness returned 503 before seeding. |
| `uv run --offline --locked python -m twiggy.catalogue.seed` twice | 120 restaurants and 3,000 dishes on both runs. First run reported a new import and the second reused it. SQL checks independently verified counts, relationships, six cities and the D0001 paise conversion. |
| `uv run --offline --locked pytest -q` with both PostgreSQL test URLs | **63 passed, zero skipped in 50.97s.** Includes the real Uvicorn REST smoke, signed-token fixture tests, PostgreSQL constraints, failed-write snapshots and races, and the P00 real MCP transport regression. |
| `python scripts/audit_dataset.py` and `python -m unittest discover -s scripts/tests -v` | Extract parity passed. Five audit tests passed. ZIP check skipped because the original archive was unavailable. |
| `npm run lint`, `npm run typecheck`, `npm test`, `npm run build` | All passed. Three frontend tests passed and Next.js completed the optimized build. |
| `gitleaks git --staged --redact --no-banner .` | The implementation and test commits passed their staged secret scans. |

The backend suite’s authority and adversarial coverage includes both human and evaluator principals, expiry, scoped revocation, denied ownership and user-ID inputs, all four diets and seven allergens, strict aliases and request intersections, closed and foreign-city items, exact arithmetic, missing dishes, quantity bounds, concurrent writes, stale versions, persistent caps and ETA, failed replacements, profile changes and original untrusted descriptions. Failed mutations are checked against independently read database state. The live-loopback REST test uses two evaluator bearers and separate carts. The P00 regressions also exercise a real SDK transport over loopback.

Initial review found an Alembic reflection mismatch. PostgreSQL put the role-named `twiggy` schema first on later connections, so an explicit migration search path and public version-table schema restored drift checking. The first adversarial run finished with 59 passes and two failures caused by assuming that the supplied Bengaluru subset had an open shellfish dish and a price/diet counterexample. Tests now select real counterpart dishes across the supplied cities. The next runs finished with 62 passes and one failure when FastAPI treated repeated allergen query values as a scalar. Exposing the list annotation directly corrected the extraction. Early lint and type errors were corrected. The frontend EPERM on previously generated files was resolved by using the same native account that created the clean build copy.

## Local commits

| Commit | Change |
|---|---|
| `486e62e` | `feat(db): implement commerce and identity schema with migrations` |
| `789ead0` | `feat(catalogue): implement validated idempotent dataset seeding` |
| `1a734d6` | `feat(auth): implement scoped identity and evaluator token issuance` |
| `2c4d31b` | `feat(safety): implement profile restrictions and deterministic commerce policies` |
| `73aa4f4` | `feat(catalogue): implement constrained restaurant search and ETA calculation` |
| `a9a47f7` | `feat(cart): implement transactional user-scoped cart operations` |
| `27f7404` | `feat(api): expose authenticated commerce and cart endpoints` |
| `3047be5` | `test(commerce): verify security invariants and integration regressions` |

The final `docs(p01): record commerce implementation and verification evidence` commit contains this report, the API walkthrough and root setup updates. All P01 commits are local.

## Open verification and next phase

- **P00 carry-forward.** Live provider tool calling and public-origin MCP/SSE are still unverified. GitHub-hosted CI has not run. The archive checksum needs the original ZIP, and dataset redistribution permission still needs confirmation. The original P00 manual walkthrough is outstanding despite approval to progress.
- **P01 external risks.** Real hosted Supabase login, signing-key rotation at the deployed origin, managed DB permissions, and multi-instance ingress rate limiting need staging verification. The local limiter fits single-worker testing, and the application expects the Supabase asymmetric signing-key mode. This report contains no agent or competition evaluation results.
- **Abhi’s acceptance.** Run the [walkthrough](p01-api.md#try-the-evaluator-path) against a seeded local database. Verify the two evaluator carts, a stale add, the fixed-cap flag and an explicit clear. With a project access token, repeat profile provisioning and test that changing to an incompatible diet asks you to resolve the existing basket.
- **Proposed P02.** Add checkout previews and confirmation records bound to profile/cart versions and policy, exact budget and high-value acknowledgement, atomic simulated order placement, and durable order status and cancellation. P02 requires separate approval.
