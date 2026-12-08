# Tasks: Gap Analysis & Enhancement (Q1=B / Q2=A / Q3=C)

Source: `tasks/plan.md`; spec `specs/001-gap-analysis-enhancement-plan/spec.md`. **Not implementing.** `writing-skools`, `careful`, `verification-before-completion`. 

## Phase 1
- [ ] Task 1: Confirm current state read-only (sources, aggregator counts, app serve, `:8931`, iCloud dataless).
  - Acceptance: no changes; evidence captured.
  - Verify: re-read; no edits.
  - Files: none. Size XS.
- [ ] Task 2: Keep `requests>=2.34.2` + `python-dotenv>=1.2.4`.
  - Acceptance: pins correct; no known vulns.
  - Verify: `pip-audit`.
  - Files: `maldiv-agent/requirements.txt`, `maldives-scraper/requirements.txt`. Size XS.

## Phase 2
- [ ] Task 3: Harden streaming/IO (Q1=B): no silent truncation; `EPIPE`/`ERR_ABORTED`/`ERR_CONNECTION_RESET`; honest error.
  - Acceptance: no silent success on broken pipe.
  - Verify: read-only E2E `ERR_CONTENT_LENGTH_MISMATCH=0`; tests.
  - Files: scoped. Size S.
- [ ] Task 4: Local `app/` serve robustness + iCloud `dataless` materialize + restart `http.server`; not claim original instance.
  - Acceptance: `code=200 size=<n>`.
  - Verify: read-only E2E PASS.
  - Files: none (env). Size S.

## Phase 3
- [ ] Task 5: Re-verify `maldives-scraper` schema + robots + `blocked_keywords` + `dedupe` + schema.org + `price_mvr null` + `not_listed`.
  - Acceptance: correct + no invented.
  - Verify: `python3 tests/test_scraper.py`.
  - Files: none. Size XS.
- [ ] Task 6: Re-verify `aggregator` + `price_status` + `not listed`; NOT `build.py --fresh`; note `pulse-feed`/`live-feed` separate sync.
  - Acceptance: counts correct; no drop.
  - Verify: `aggregator` tests.
  - Files: none. Size XS.
- [ ] Task 7: Re-verify Live Pulse `live-feed.js` (Score/weights/zones/dwell/decay/boost/unpriced).
  - Acceptance: `#live-feed-items`/`#live-feed-viewport`.
  - Verify: E2E.
  - Files: none. Size XS.

## Phase 4
- [ ] Task 8: Honest AI/"neural engine"; optional `ai/client.py` Gemini Flash off by default; no-key no-op; batched; untrusted; no literal neural engine.
  - Acceptance: honest; no key no-op.
  - Verify: review.
  - Files: none. Size S.

## Phase 5
- [ ] Task 9: `.specify` SpecKit + `speckit-specify` + spec + `feature.json`; `speckit-clarify`/`speckit-plan` not loadable.
  - Acceptance: `resolve-template.sh`; no `[NEEDS CLARIFICATION]`.
  - Verify: re-read.
  - Files: `.specify/*`, `specs/...`. Size XS.
- [ ] Task 10: `koodaa` README fix; `online.mv` honestly not wired; `maldives-reseller-scraper` honest; `writing-skools`.
  - Acceptance: truthful.
  - Verify: re-read.
  - Files: `maldives-scraper/README.md`, `~/.agents/skills/maldives-reseller-scraper/SKILL.md`. Size XS.

## Checkpoint: Complete
- [ ] All acceptance criteria met; human review; nothing built; `writing-skools` no-untested; not implementing.
