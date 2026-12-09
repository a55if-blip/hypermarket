# Tool comparison — REA vs reverse-api-engineer vs Replica (researched 2026-12-09)

Sources: github.com/github/replica (MIT, 532★), github.com/kalil0321/reverse-api-engineer
(MIT, v0.17.0), reverseapi.dev docs, REA local install (rea 6.10.1).

| | REA (`rea`) | rae (`reverse-api-engineer`) | Replica (`github/replica`) |
| --- | --- | --- | --- |
| Purpose | Evidence-bounded reverse engineering of shipped binaries/packages/JS apps/bundles/captures | Website traffic → typed API client in 10 languages | Guidance → interactive prototype with your design system |
| Input | Local binary, ASAR/JS tree, HAR/SAZ, APK/IPA… | URL + data goal; browser capture | Design guidance docs, components, starters |
| Output | Evidence records (digests, inventories, pseudocode) + explicit unknowns | Client script + README per run; HAR retained locally | Running local prototype; optional Hub publishing/comments |
| Local/$0 path | `rea analyze-javascript-application <path> --json` — no provider, no model, no network | `sdk: opencode` free model (`opencode/big-pickle`) or Ollama local; `sdk: hermes` needs no rae API key. `usage.total_cost_usd` proves it | Local prototyping needs no server/Hub. Canvas workflow documented via Copilot app (paid plan) **or** own provider in preview — that provider's costs apply |
| Paid trap | Deep native providers need local engines you already have (Ghidra etc.) — install is your machine, not a bill | Default Claude SDK bills per token (vendor demo: $0.11/run). Fresh OpenCode configs default to the free model | Copilot subscription; Hub hosting is your server/domain cost |
| Retention/privacy | Evidence stays local; retained references by digest | Runs in `~/.reverse-api/runs`; HAR contains cookies/tokens — redact before sharing | Hub records activity events 90 days; export to Segment/Mixpanel/custom endpoint is opt-in config |
| Re-run without redo | Re-query retained Evidence | `engineer <run_id>` re-generates from saved HAR (needs `auto`/manual/agent-browser capture, not chrome-mcp) | Re-describe change against same guidance in Copilot canvas |
| Hard limit | Coverage limits per format; unresolved ≠ absent | chrome-mcp keeps no HAR; agent needs the site's ToS respected | Prototype ≠ production; guidance gaps reproduce faster |

## Combined routing rule

1. Counterparty-supplied docs/sandbox exist → use them (none of the three
   substitutes for a bank's own spec or approval).
2. Shipped artifact on disk → REA.
3. Live website behaviour → rae (`auto` provider so a HAR survives).
4. Flow/UX understanding → Replica-style prototype from guidance.
5. All three feed one evidence bundle per gate (SKILL.md workflow).
