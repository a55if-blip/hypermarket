---
name: zero-cost-reverse-replica
description: Use when reverse-engineering a third-party API or site, prototyping a flow from guidance, or advancing an external-approval gate (payments, banking, regulatory) at zero cost. Triggers on reverse-api-engineer/rae, REA evidence, HAR capture, github/replica prototyping, "zero cost", BML/MIB/bank API, readiness-evidence gates, durable-storage blockers. Combines REA + rae + Replica-style guidance prototyping into one evidence bundle whose engineering side is proven locally while every external gate stays explicitly pending.
---

# Zero-Cost Reverse + Replica

**Core principle:** official docs and sandbox access first; reverse-engineering
(REA/rae) and guidance-prototyping (Replica-style) only fill evidence gaps,
locally and at $0, and no agent self-satisfies an external-approval gate.

## Safety lines (non-negotiable)

- **Writes:** HAR files and captures never enter git or chat. Redact first
  (`python3 scripts/redact_har.py <in.har> <out.har>`), commit only the
  redacted artifact's hash/counts, and verify with `git status` + a secret
  grep before committing anything else.
- **Data leaving the machine:** a paid model call sends captured traffic to a
  provider. Zero-cost routing means the model never leaves localhost:
  `opencode/big-pickle` (free), a local Ollama model, or Hermes — check the
  run's `usage.total_cost_usd`; if it is non-zero or the model is a paid
  Claude/GPT route, stop and re-route before continuing.
- **Paid spend:** REA (`rea analyze-javascript-application`, local engines)
  and rae capture are $0 on this machine; Replica local prototyping is $0
  with your own/free provider. Any step quoting a price is a stop sign, not a
  todo — record it as a pending external gate instead.

## Route first (official before reverse)

| Need | Route | Cost proof |
| --- | --- | --- |
| Behavior of a shipped JS/binary/app you own or may inspect | REA evidence (`analyze_javascript_application`, HAR/SAZ inspect) | local CLI, no model |
| Website's undocumented data API → typed client | `reverse-api-engineer`: `agent --dry-run` → capture (`auto` provider keeps HAR) → `engineer <run_id>` | free OpenCode/Ollama model; `total_cost_usd` = 0 |
| Interactive prototype of a flow from design guidance | Replica-style: guidance docs + your components → local prototype; own/free provider only (Copilot app is a paid plan; "own provider" costs follow that provider) | local, no Hub required |
| Bank/PSP/regulatory integration | Bank-supplied docs + sandbox + written approval **first**; rae/REA only against public docs pages or a bank-issued sandbox, never a production merchant session | $0 until the bank quotes fees in writing |

Full command sequences live in the `reverse-api-engineer`,
`reverse-engineer-anything`, and `derive-client` skills — load the one you
route to; do not reinvent its flags here. Replica's specifics (MIT, local
starters, optional self-hosted Hub with 90-day activity retention) are in
`references/tool-compare.md`.

## Workflow

1. **Name the gate.** Copy the row from the project's readiness ledger
   (e.g. `docs/payments/readiness-evidence.md`: Banking approval, Durable
   database, Regulatory classification, Shariah review, E2E pilot). The
   deliverable is an evidence bundle for that row — never a status flip.
2. **Official-first check.** Record what the counterparty has supplied
   (docs URL + access date, sandbox offer, contact/date). If supplied, use
   it; reverse-engineering fills only named gaps.
3. **Zero-cost capture/evidence.** Run the routed tool. For rae: preflight
   with `--dry-run`, background the capture, require the result line's
   `usage.total_cost_usd` to be `0` (or absent on a free/local model), then
   redact the HAR with `scripts/redact_har.py` before reading balances,
   sessions, or any credential-shaped field into notes.
4. **Prototype the flow from guidance** (Replica pattern): approved
   guidance = the counterparty spec sections + your design system + the
   captured endpoint shapes. Local prototype proves UX/flow only; label it
   "prototype — not production behavior" in its README.
5. **Assemble the evidence bundle** using the template in
   `references/gate-evidence-template.md` — route+cost proof, evidence ids/
   hashes, prototype path, unknowns, and 99-gap features exercised (see
   `references/99-feature-gaps.md`).
6. **Update the gate ledger row, status stays PENDING-external.** Engineering
   evidence column gains the bundle link; External dependency column names
   the exact artefact awaited (e.g. "BML sandbox credentials + written
   merchant approval"). A gate flips only on that artefact, quoted by name
   and date.

## Output shape (every run)

```text
Gate: <name> — Status: PENDING (<external artefact awaited>)
Route: <REA|rae|Replica-style|official docs> — Cost: $0 (<model/engine + proof>)
Official-first: <supplied docs/sandbox, URL + date | none supplied, requested <date>>
Evidence: <REA Evidence ids | redacted HAR sha256 + counts | doc URLs>
Prototype: <path or "none — no UX surface in this gate">
Unknowns: <list — facts not established>
99-gaps exercised: <feature ids from references/99-feature-gaps.md>
Next external step: <one concrete ask of the counterparty/operator>
```

## Common mistakes

- Capturing with `chrome-mcp` (the user's logged-in Chrome) when the task
  needs no login — it keeps no HAR, cannot be re-engineered, and risks
  dragging real session cookies into evidence. Use `auto`/manual + HAR.
- Treating a $0.11-class demo run as free: rae's cost is your model's. The
  free routes in the table are the only zero-cost ones.
- Marking a gate satisfied from captured traffic. Capture proves endpoints
  exist; only the counterparty's written approval satisfies the gate.
- Prototyping from invented rates/fees. Unknowns stay unknown (silent-void
  discipline in `references/99-feature-gaps.md`).
- Committing the HAR, generated client secrets, or the tool's raw run dir.
  Commit the bundle doc + redacted hash only.

## Quick reference

| Step | Command / file |
| --- | --- |
| REA JS evidence | `rea analyze-javascript-application /abs/path --json` |
| rae preflight/capture | `reverse-api-engineer agent -p "<data goal>" -u "<url>" --dry-run`, then background run with `--json-stream` |
| rae re-engineer (no re-browse) | `reverse-api-engineer engineer <run_id> --json` |
| Redact HAR | `python3 scripts/redact_har.py in.har out.har` |
| Gate template | `references/gate-evidence-template.md` |
| 99-feature gap map | `references/99-feature-gaps.md` |
