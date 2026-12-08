# Implementation Plan: Gap Analysis & Enhancement (Q1=B / Q2=A / Q3=C)

Source spec: `specs/001-gap-analysis-enhancement-plan/spec.md`
**Not implementing.** `writing-skools`, `careful`, `verification-before-completion`, `systematic-debugging`, `research-ops`, `spec-driven-development`. **Scope Q2=A:** Mal.Div `app/` + `maldives-scraper` + `aggregator`. **Q1=B:** `EPIPE`/`ERR_ABORTED`/`ERR_CONNECTION_RESET` robustness; `EPIPE` already handled in `difyctl`. **Q3=C:** no literal neural engine. **Not claiming industry-standard/go-live/quantum-kernel.**

## Overview
Prioritized, verified slices to close gaps + harden reliability + document plan, without untested changes. `maldives-scraper` already implements COLLECT→FILTER→STORE; `writing-skools` says stop; minimal verified changes only.

## Architecture Decisions
- Reuse `maldives-scraper` + `aggregator`; no parallel source of truth; `maldives-reseller-scraper` thin layer. 
- Public-only + robots + no social + no contacts + no invented + `requests>=2.34.2` + `python-dotenv>=1.2.4`. 
- Streams: honest failure, no silent truncation; `EPIPE` handling precedent (`difyctl`). 
- AI/"neural engine" = honest naming; optional off-by-default no-key no-op (Gemini Flash); **not** literal neural engine. 
- `.specify` SpecKit; `tasks/`; no git. 

## Task List

### Phase 1: Foundation / verification hygiene
- [ ] Task 1: Confirm current state read-only (maldives-scraper sources, aggregator counts, app served, `:8931`, iCloud dataless). Verify: re-read; no changes. 
- [ ] Task 2: Keep `requests>=2.34.2` + `python-dotenv>=1.2.4`; `pip-audit`. Verify: `pip-audit`. 

### Checkpoint: Foundation
- [ ] No unintended changes; tests green baseline.

### Phase 2: Broken-pipe robustness (Q1=B)
- [ ] Task 3: Harden streaming/IO: never silent truncation; treat `EPIPE`/`ERR_ABORTED`/`ERR_CONNECTION_RESET`; honest error; no false success. Verify: read-only E2E `ERR_CONTENT_LENGTH_MISMATCH=0`; tests. 
- [ ] Task 4: Local `app/` serve robustness + iCloud `dataless` materialize note + restart `http.server`; not claim original instance. Verify: re-run read-only E2E PASS. 

### Checkpoint: Robustness
- [ ] No broken-pipe silent success; reproducible.

### Phase 3: Data-quality + algorithms (Q2=A; `writing-skools` no-untested)
- [ ] Task 5: Re-verify `maldives-scraper` schema + `robots` + `blocked_keywords` + `dedupe` + schema.org + `price_mvr null` + `not_listed`. Verify: `tests/test_scraper.py`. 
- [ ] Task 6: Re-verify `aggregator` normalization + `price_status` + `not listed`; **NOT** `build.py --fresh` (would drop `atollbuy`); note `pulse-feed`/`live-feed` separate sync. Verify: `aggregator` tests. 
- [ ] Task 7: Re-verify Live Pulse `live-feed.js` `Score=0.5·S+0.3·T+0.2·F`, `POOL=15`, `LOOKAHEAD 2..5`, `RECYCLE=2`, `DWELL 1500`, `DECAY ×0.85/5s`, `BOOST`, `UNPRICED`. Verify: E2E `#live-feed`. 

### Checkpoint: Data quality
- [ ] No invented data; missing→not stated; scanner clean; tests green.

### Phase 4: Neural/algorithm capability (Q3=C honest)
- [ ] Task 8: Document honest AI/"neural engine"; optional `ai/client.py` Gemini Flash; off by default; `GEMINI_API_KEY` not set → no-op; batched; scraped-text-as-data; no literal neural engine. Verify: review; no key no-op. 

### Phase 5: SpecKit + docs (honest)
- [ ] Task 9: `.specify` SpecKit; `speckit-specify`; spec; `.specify/feature.json`; **`speckit-clarify`/`speckit-plan` not loadable in harness.** Verify: `resolve-template.sh`. 
- [ ] Task 10: `koodaa` README fix (done); `online.mv` honestly not wired; `maldives-reseller-scraper` honest; `writing-skools`. Verify: re-read. 

### Checkpoint: Complete
- [ ] All acceptance criteria met; human review; **`writing-skools` no-untested; nothing built; not implementing.**

## Risks and Mitigations
| Risk | Impact | Mitigation |
|---|---|---|
| `dhivo` Cloudflare blocked | Med | honest; don't bypass paid proxy silently |
| `online.mv` no products + needs rendering + no Playwright + disk | Med | slice accepted uncompletable; don't build untested |
| `koodaa` parked | Low | not available; README fixed |
| iCloud `dataless`/`ERR_CONTENT_LENGTH_MISMATCH` | Med | materialize + restart + verify; honest caveat |
| `code-reviewer` timeout | Low | independent `writing-skools` + `verification-before-completion` |
| `aggregator/build.py --fresh` drops `atollbuy` | Med | non-destructive; don't rebuild fresh blindly |
| `requests` CVEs | Med | `requests>=2.34.2`; `pip-audit` |
| no git | Med | `careful`; no recovery; nothing destructive |
| over-claiming | High | `writing-skools` + honesty; no industry-standard/quantum-kernel/neural-engine |

## Open Questions
- SpecKit `speckit-*` not loadable in harness; `speckit-plan` not loadable. 
- Constitution `.specify/memory/constitution.md` unfilled template. 
- `writing-skools` says stop; plan not implementation.

## Notes
`spec-driven-development`: human reviews + approves plan before implement. **Not implementing.**
