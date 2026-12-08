# Phase 3 — Source Provenance, Stock Tri-State & Cost/Validation Instrumentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close Phase 3 of `specs/002-mal-dev-foundations` — hold source provenance + stock tri-state requirements (FR-002, FR-003, FR-004, A1, A2) and establish the FR-013 discipline before predictive output ships: no predictive claim without held-out out-of-sample validation; opex instrumented per 1,000 observations.

**Architecture:** Phase 3 builds on the Phase-2 observation/ledger substrate and the demand-planning predictive module (`demand-planning/`: classify, forecast, safety). Provenance/tri-state are largely scaffolded already (e.g., `price_status = 'not_listed'` preserved as null; logistics-network provenance notes); the substantive open gap is FR-013 (no held-out validation gate or opex-per-1,000-observation instrumentation exists anywhere yet).

**Tech Stack:** Rust (admin-backend workspace crates) + Python (demand-planning, aggregator, maldiv-agent) + SQLite.

**Spec:** `/Users/asifm/Documents/Craft Anything/ibay-com-mv/specs/002-mal-dev-foundations/spec.md` — Phase 3.

## Global Constraints

- FR-005b amendment (2026-12-04): exact minor-unit arithmetic with checked i128 intermediates; per-currency safeguarding invariant.
- FR-013: no predictive claim without held-out out-of-sample validation; instrument opex per 1,000 observations; replaces unverified `$0` opex and small-sample claims with measured metrics.
- A1: unknown stock and zero stock are distinct states; neither coerces to available.
- A2: ingest data without recorded source rights / retention → rejected at ingestion gate.
- Honesty constraints: no invented data; no predictive outputs without validation evidence.

## Review Focus

1. FR-013 held-out gate: predictive claim blocked without held-out evidence; unblocked only with a measured held-out result. (Owes a test pinning the boundary.)
2. FR-013 opex denominator: "per 1,000 observations" must count observations, not raw calls or rows.
3. A2: ingestion gate completeness on the real ingestion path (not only documented paths).
4. A1: stock tri-state coercion regressions.

## Tasks

### Task 1: FR-013 held-out validation gate for predictive outputs

**Files:**
- Modify: `demand-planning/forecast.py` (and/or a new validation module)
- Test: `demand-planning/test_demand.py`

**Interfaces:**
- Consumes: forecast actuals vs forecast (existing `wmape`, `mape`, `bias`, `tracking_signal`).
- Produces: held-out evaluation entry point that returns validation evidence; gate that blocks predictive claims lacking it.

- [ ] **Step 1: Write the failing test**

```python
def test_predictive_claim_blocked_without_held_out_evidence():
    assert gate_allows(predictive_claim(...)) is False  # no held-out evidence yet
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest demand-planning/test_demand.py -q` (or project test command)
Expected: FAIL — gate not implemented.

- [ ] **Step 3: Implement the held-out validation gate**

One-line approach note: a `held_out` evaluation helper + claim gate in front of predictive outputs; existing metrics become the held-out measurement.

- [ ] **Step 4: Run test to verify it passes**

Run: same command
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add demand-planning/forecast.py demand-planning/test_demand.py
git commit -m "feat: FR-013 held-out validation gate for predictive claims"
```

### Task 2: FR-013 opex instrumentation per 1,000 observations

**Files:**
- Modify: cost/opex accounting module + emit path (admin-backend or demand-planning instrumentation).

**Interfaces:**
- Consumes: observation counts and costs.
- Produces: opex-per-1,000-observations metric; no `$0`/small-sample opex claim without the measurement.

- [ ] **Step 1: Write the failing test**
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement opex per-1,000-observations instrumentation**
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

### Task 3: FR-002/FR-003/FR-004 provenance & tri-state closure (conditional)

**Files:**
- Modify: aggregator / maldiv-agent / logistics-network ingestion surfaces; admin-backend read paths.

**Interfaces:**
- Consumes: existing `price_status` / provenance records.
- Produces: confirmed gap list → closes for confirmed gaps.

- [ ] **Step 1: Confirm open gaps** (read-only audit)
- [ ] **Step 2: Close confirmed gaps** with tests
- [ ] **Step 3: Run suite green**
- [ ] **Step 4: Commit**

## Self-Review

1. **Spec coverage:** FR-002/003/004/013 each map to ≥1 task; A1/A2 map to Task 3 (or existing coverage).
2. **Step scan:** each task = one action with checkable result; no "TBD" steps.
3. **Type consistency:** task interfaces align with existing `MinorUnits`/metric types.
4. **Review Focus:** each of the four lines above gets a task-owned test (Tasks 1–3).
5. **Proportion:** plan is tight; FR-013 is the substantive gap, Task 3 is conditional.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-07-phase-3-source-provenance-opex.md`. Does it capture what you want? Which execution approach should we use?

- **Subagent-driven** — fresh subagent per task + fresh reviewer per task, whole-branch review at end. Recommended if tasks are interface-dependent.
- **Native** — I implement each task in this session, then one fresh reviewer on the most capable model checks the branch.

Please review the plan. Once approved with an execution method, I proceed.

## TDD Evidence (Task 1 — FR-013 held-out validation gate)

1. Source plan: `docs/superpowers/plans/2026-12-07-phase-3-source-provenance-opex.md` (Task 1).
2. Journeys: As a demand planner, I want a held-out validation gate, so that no predictive claim ships without measured validation.
3. Task 1 report: RED validated via `python3 demand-planning/test_demand.py` (3 failed: `module 'forecast' has no attribute 'evaluate_held_out'`); GREEN after implementing `HeldOutEvaluation` + `evaluate_held_out` + `held_out_allows` in `demand-planning/forecast.py`; re-ran full suite → all pass.
4. Guarantees:

| # | What is guaranteed | Test | Type | Result |
|---|--------------------|------|------|--------|
| 1 | Predictive claim blocked without sufficient held-out evidence | `test_held_out_allows_false_without_sufficient_evidence` | unit | PASS |
| 2 | Predictive claim allowed with measured held-out evidence (10 samples) | `test_held_out_allows_true_with_measured_validation` | unit | PASS |
| 3 | Thin series (<10 samples) blocked without validation | `test_held_out_blocks_thin_series_without_validation` | unit | PASS |

5. Coverage/gaps: project runner is `python3 demand-planning/test_demand.py` (pytest not installed); full suite green after change.
