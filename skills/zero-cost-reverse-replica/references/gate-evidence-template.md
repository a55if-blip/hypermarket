# Gate evidence bundle template

One bundle per readiness-ledger row. Copy, fill, link from the ledger —
status never flips in the bundle; only the named external artefact flips it.

```markdown
## Gate: <Banking approval | Durable database | Regulatory classification |
        Shariah review | Security review | E2E pilot>
Status: PENDING — awaiting <exact external artefact, issuer, date format>

### Route & cost proof
- Tool: <REA | rae auto | Replica-style prototype | official docs>
- Model/engine: <opencode/big-pickle (free) | Ollama <model> | none (local REA)>
- Cost: $0 — proof: <usage.total_cost_usd field | "no model — local CLI">

### Official-first
- Supplied by counterparty: <doc URL + accessed date | sandbox offer | none>
- Requested: <what, from whom, date> (if none supplied)

### Evidence
- REA: <Evidence ids, target, coverage limits>
- rae: run <run_id>, redacted HAR sha256 <…>, <n> entries, <n> fields redacted
- Docs: <URLs + dates>
- Prototype: <path — "flow/UX proof only, not production behavior" | none>

### What this does NOT establish
- <approval not granted | credentials not issued | durability not rehearsed…>

### Unknowns
- <fee/rate/limit/selector… not in evidence — silent void, do not invent>

### 99-gaps exercised
- <e.g. Al-Hafiz (redaction), Al-Hasib ($0 reckoning), Al-Mu'id (HAR replay)>

### Watch / reconcile note
- <how drift, duplicates, DLQ or reconciliation will be observed after>

### Next external step
- <single concrete ask: person/team, artefact, channel>
```

## Worked skeleton — Banking approval (ibay, 2026-12-09)

Status: PENDING — awaiting BML/MIB merchant sandbox credentials + written
approval. Route: official docs first (BML Business Portal, MIB Global Pay —
public pages fetched 2026-12-09, see docs/payments/readiness-evidence.md);
rae/REA reserved for public-doc gaps and our own app traffic, $0 routes
only. Evidence: adapter interface + mock providers + signed-callback tests
already in repo (`payments/`). Unknowns: live fees, cutoffs, webhook signing
scheme — silent void until the banks document them. Next external step:
merchant onboarding application to BML and MIB (operator).
