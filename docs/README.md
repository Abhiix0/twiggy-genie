# Twiggy Genie — engineering documentation
**Version:** 1.0 planning baseline · 23 December 2026 (IST)  
**Status:** Ready for implementation review; not a claim of implemented behavior.

Twiggy Genie is an AI-native, simulated food-ordering platform for the AccioJob / India AI Open Round 2 AI Engineer Build challenge. One shared commerce service powers manual web ordering, Genie chat, and external MCP clients.

## Reading order
1. [PRD](prd.md) — product scope, requirements, flows and acceptance.
2. [UI specification](ui-design.md) — responsive layouts, design tokens and original visual references.
3. [Architecture](architecture.md) — deployment, modules, REST, sequence flows and agent.
4. [Data model and audit](data-model.md) — source findings, relational schema, seed validation and ETA.
5. [MCP contracts](mcp-contract.md) — authoritative v1 proposed tools, types, errors and example calls.
6. [Safety and security](security.md) — invariants, approval protocol, threat model.
7. [Evaluation plan](evals.md) — rubric, positive/negative scenarios, real metrics and verification.
8. [Roadmap](roadmap.md) — P00–P08, priorities and phase gates.
9. [Codex P00 prompt](P00-codex-prompt.md) — first implementation instruction; not an instruction to skip phases.

## How to use
Extract this archive in the repository root so that `docs/` is created. The six PNGs are conceptual design references under `docs/assets/`, not production screenshots or menu data. Add the competition dataset separately under `data/raw/` after checking challenge redistribution rules. Preserve original IDs. Keep the public repository created after the brief unlocks; do not expose credentials or personal data.

The brief is the source of truth for required contract and rubric. Where it is silent, these documents specify implementation decisions. The checkout/security and MCP contract are normative: if any mockup contradicts them, correct the UI. Verify library versions, provider availability, hosting quotas and deployment origins during P00. Record changes in ADRs instead of silently inventing behavior.

**Proposed** infrastructure: Next.js + FastAPI + PostgreSQL (Supabase), Supabase Auth for human accounts, scoped opaque bearer tokens for MCP/eval, official Python MCP SDK, provider-neutral tool-calling adapter, SSE. Prefer free tiers, contingent on a real remote smoke test. No real payments/orders. No results have been measured.
