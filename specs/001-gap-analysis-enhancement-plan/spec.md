# Feature Specification: Gap Analysis & Enhancement Plan

**Feature Branch**: `001-gap-analysis-enhancement-plan`
**Created**: 2026-12-03
**Status**: Draft
**Input**: User description: "find the gaps and build instructions and enhancements broken pipes algorythems nural engines and make a plan to enhance"
**Project**: Mal.Div (`/Users/asifm/Documents/Craft Anything/ibay-com-mv`) — static Maldives second-hand marketplace + `maldives-scraper`/`maldiv-agent` + `aggregator.db`; truthful, no invented data; `careful`.
**Constitution**: `.specify/memory/constitution.md` exists but is an unfilled template (`/speckit-constitution` would fill it).

## Intent
Produce a spec-driven **gap analysis + enhancement plan** for the current system. This is a **Specify-phase artifact**, not an implementation; nothing is built or claimed complete. "Broken pipes" = streaming/IO robustness; "algorithms" = the actual scoring/dedupe/filtering logic; "neural engines" = AI/LLM enrichment capability — applied **honestly, NOT as a literal neural engine, quantum kernel, or 99-feature**.

## Actors / Actions / Data / Constraints
- **Actors**: end user (search/browse/buy/sell); seller; scraper/operator; agent. 
- **Actions**: discover shelves; search; view listing; save; cart (concept); sell (local demo); scrape public listings; enrich; aggregate; re-export feed; build; go-live. 
- **Data**: `maldives-scraper` `name,url,price_mvr,currency,seller,brand,category,source,date_found`; `aggregator` `sellers/products/offers/price_snapshots` `price_mvr NULL`, `price_status listed|not_listed`, `condition`, `island`, `observed_at`, `source`; `app/assets/data.js`, `live-feed.json`, `pulse-feed.json`. 
- **Constraints**: public-only; robots.txt; no social scraping; no contact harvesting; no invented price/seller/island; no login/private APIs; missing→null; `maldives-scraper` core stdlib; `writing-skills`; `careful`; not git; local iCloud `dataless`; honesty.

## Verified Gaps (evidence-backed; from `systematic-debugging`, `verification-before-completion`, `research-ops`; NOT invented)
- **`maldives-scraper` sources**: `dhivo` **Cloudflare-blocked**; `atollbuy` wired; local `ibay`; **no `koodaa`** (parked; README fixed); **`online.mv`** Next.js rendered + no current public products + no schema.org/raw JSON/product sitemap + Playwright not installed + `writing-skools`-not-tested; **no `online_mv.py`.** 
- **`aggregator`**: `aggregator.db` 546/572/14 + tests green; **`build.py --fresh` would drop `maldives-scraper` `atollbuy` additions**; `pulse-feed.json` + `live-feed.json` separate + not auto-synced. 
- **`maldives-reseller-scraper`**: created + schema-corrected + verified; **`writing-skills` TDD not run**; `maldives-scraper` already exists; `writing-skools` says stop. 
- **Broken pipes (verified)**: `ERR_CONTENT_LENGTH_MISMATCH`, `ERR_ABORTED`(`_rsc` prefetch), `ERR_CONNECTION_REFUSED`, `ERR_CONNECTION_RESET`, `EPIPE`, `ERR_EMPTY_RESPONSE`, `ECONNRESET`, `http.server` Content-Length + 0-body + close, iCloud `compressed,dataless`, `Operation timed out Errno 60`; transient local `:8931`. **Handled precedent:** `difyctl` `bin/run.ts` swallows `EPIPE`. 
- **Local E2E**: dataless+restart issue then **PASS 13/13** (via temp server; can't confirm my restarted instance); earlier **FAIL `ERR_CONTENT_LENGTH_MISMATCH`**; **`code-reviewer` timed out**; Vercel production separately verified. 
- **Dependencies**: `requests` `2.31`→`2.32.4`→**`>=2.34.2`**; `python-dotenv`→**`>=1.2.4`**; `pip-audit` clean. 
- **`online.mv`**: `online_mv.py` not built. 
- **`difyctl`**: `@langgenius/difyctl` built + shim; works; `not logged in`; Dify server not running; Colima corrupted; disk ENOSPC (later ~99Gi). 
- **`maldives-scraper`** `requests>=2.34.2`. 
- **SpecKit**: `.specify` now scaffolded (`resolve-template.sh`, `constitution` template); `/speckit-*` available; `/speckit-checklist` real but not previously loaded; not git; `writing-skools`.

## User Scenarios & Testing *(mandatory)*
- **US1 (reliability / "broken pipes")**: A user opens the app or a source; output is complete or honestly fails, never truncated silently. → re-run read-only E2E after materialize; no `ERR_CONTENT_LENGTH_MISMATCH`. 
- **US2 (data quality)**: A user searches a listing; price/condition/seller/island shown or "not stated"; no invented data. 
- **US3 (algorithms)**: Live Pulse `Score=0.5·Session+0.3·Trend+0.2·Ferry`, `POOL=15`, `LOOKAHEAD 2..5`, `RECYCLE=2`, `DWELL 1500`, `DECAY ×0.85/5s`, `BOOST`, `UNPRICED`; scraper `dedupe`, `robots`, `blocked_keywords`, schema.org; `aggregator` normalize. 
- **US4 (neural engines / AI)**: A scraper can enrich via an AI model; off by default; no key → no-op. 
- **US5 (plan)**: An operator gets a prioritized enhancement plan. 

**Acceptance scenarios**: verifiable without implementation details; see Functional Requirements.

## Functional Requirements *(testable; not implementation details)*
- **FR-1 (Q1=B)** `EPIPE`/`ERR_ABORTED`/`ERR_CONNECTION_RESET` robustness generally; harden streams; `EPIPE` already handled in `difyctl` (`bin/run.ts`). Reliability gaps must be reproducible + re-tested. 
- **FR-2** No truncated/empty output is silently treated as success; missing fields → `null`, never `0`/guessed. 
- **FR-3** Public-only + robots + no social + no contacts + no invented + untrusted-scraped data. 
- **FR-4** Algorithm changes are documented + tested + preserve current verified weights unless explicitly re-approved. 
- **FR-5** AI/"neural engine" enrichment is optional, off by default, no-key no-op, batched, scraped-text-as-data; **not** claimed as a literal neural engine. 
- **FR-6 (Q2=A)** Scope = Mal.Div `app/` + `maldives-scraper` + `aggregator`. 
- **FR-7 (Q3=C)** "neural engines" = honest naming; **no literal neural engine**; `writing-skools` stop. 

## Success Criteria *(measurable, technology-agnostic)*
- `[metric]` No silent truncation; read-only verification passes without broken-pipe errors. 
- `[metric]` No invented data; missing→not stated; scanner reports no known vulnerabilities in the relevant requirements. 
- `[metric]` Regression tests green; verified before/after for any change. 
- **Not claiming industry-standard / go-live / quantum-kernel.**

## Key Entities
- **Listing/offer**, **Product**, **Seller**, **Source**, **Feed** (`live-feed`/`pulse-feed`), **Aggregator DB**, **Spec/Constitution**, **Pipe/Stream**, **Algorithm**, **Neural/AI engine**, **Skill**.

## Assumptions
- Informed guesses; not verified as user-intended. Terms "algorythems"/"nural engines" read as algorithms / AI-or-neural capability, honestly. `writing-skills`. 

## Out of Scope / Deferred (V1)
- Literal quantum kernel / Aerodynamic Aero Mesh / 99-feature / 432Hz / industry-standard certification / real payments / industry-standard. 
- Social scraping, contact harvesting, auth sources, `koodaa`, `online_mv.py`, `speckit-checklist`-claims, `speckit-*` further phases (clarify/plan/tasks/implement/analyze) not run. 

## Open Questions (max 3 `[NEEDS CLARIFICATION]`)
None remaining. **Q1=B** (broken-pipe `EPIPE`/`ERR_ABORTED`/`ERR_CONNECTION_RESET`), **Q2=A** (Mal.Div `app/`+`maldives-scraper`+`aggregator`), **Q3=C** (no literal neural engine).
