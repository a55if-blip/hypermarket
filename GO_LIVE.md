# Go-live audit — 2026-12-09

**Production audit: 72/100, launchable with caveats for the public concept
marketplace. Real-money payments are NOT live** (mock PSP only; bank/MMA/
Shariah approvals outstanding — see `docs/payments/readiness-evidence.md`).
The app footer already states this honestly: "Concept build… No live
transactions are processed."

## Deployed (verified live after deploy)

| Service | URL | Revision | Image |
| --- | --- | --- | --- |
| ibay-app (UI) | https://ibay-app-vpirxcdnwa-uc.a.run.app | ibay-app-00011-vcg | gcr.io/maldives-live-6424/ibay-app:golive-20261209 |
| zero-wazan-broker | https://zero-wazan-broker-vpirxcdnwa-uc.a.run.app | zero-wazan-broker-00006-f6k | gcr.io/maldives-live-6424/zero-wazan-broker:golive-20261209 |
| live-commerce | https://live-commerce-vpirxcdnwa-uc.a.run.app | unchanged | gcr.io/maldives-live-6424/live-commerce:audit |

Post-deploy smoke (2026-12-09): broker `/health` 200, catalog serves data,
app 200 with CSP/`nosniff` headers, live-commerce `/health` 200.

## Fixed in this pass

1. **Broker operator endpoints were unauthenticated.** `POST
   /api/outbox/drain` and `/api/projections/rebuild` mutated durable state
   with no auth on a public Cloud Run service. Now fail-closed: they require
   `x-admin-token` matching `$STREAM_ADMIN_TOKEN` (constant-time compare);
   unset token = 401 for everyone. Deployed with a generated token stored
   locally at `~/.config/ibay/stream-admin-token` (600) and set as a Cloud
   Run env var. Rotate: generate a new value, `gcloud run deploy
   zero-wazan-broker --update-env-vars STREAM_ADMIN_TOKEN=<new>`.
2. **Unbounded request bodies** on the broker (memory DoS). 1 MB cap → 413,
   with a bounded discard so clients get a clean response.
3. **No `/health` on the broker** → added `{"ok":true}` (parity with
   live-commerce); JSON responses now send `X-Content-Type-Options: nosniff`.
4. **Static UI had no security headers** (`python -m http.server`).
   `app/serve.py` adds CSP (scripts `self`-only; `connect-src` pinned to the
   broker/live-commerce hosts — keep in sync with `BROKER_URL` in
   `app/assets/app.js`/`live-feed.js`), `nosniff`, `X-Frame-Options: DENY`.
5. **Secret/state files could be committed**: `.gitignore`/`.dockerignore`
   now exclude `.env*` (keeping `.env.example`) and `*.db-wal`/`*.db-shm`.
   Root `.env.example` documents every service's variables.

Tests: 3 new broker tests (health public, operator auth fail-closed/wrong/
right token, oversized body). Full matrix green before and after:
`./scripts/verify.sh` — 15 suites, ~493 checks, hermetic tree (kernel
61 → 64 checks). Both Dockerfiles built and container-smoked locally.

## Blockers before real production (not code defects in this pass)

- **Payments are mock-only.** BML/MIB merchant approval + test credentials,
  MMA regulatory classification memo, and Shariah review are external steps
  (`docs/payments/readiness-evidence.md` is the gate ledger).
- **SQLite on Cloud Run is ephemeral.** Writes (ingested intents, seller
  submissions, live rooms) do not survive instance recycling. The Postgres
  path exists (`migrations/postgres/`, 8 checks, proven idempotent locally)
  but staging provisioning + a restore rehearsal need operator approval.
  Do not market durable accounts/orders until this lands.
- **`tracking/tracking.db` is committed to git** and contains an `admin`
  `api_key_hash`. Treat the corresponding key as compromised: rotate it and
  stop tracking the file before any real credential is used. (The
  live-commerce image does not ship this DB — a fresh `/data/live.db` has no
  handlers, so its admin APIs fail closed with 401 until seeded by an
  operator runbook step.)
- **Public intake abuse**: `/api/streams/ingest` and `/api/sellers/submit`
  are unauthenticated by design (provenance-gated + idempotent downstream).
  Add edge rate-limiting/Cloud Armor before promoting them.
- **Working tree ≠ git**: pre-existing uncommitted WIP (payments,
  migrations/postgres, local-commander, admin-backend escrow, aggregator
  provenance) was already in the tree the images were built from. The
  deployed change set in this pass is committed separately; commit or
  discard the remaining WIP deliberately so `git` reproduces production.

## Rollback

Cloud Run keeps prior revisions. Roll back either service to the previous
revision (traffic shift only, no rebuild):

```bash
gcloud run services update-traffic zero-wazan-broker --region us-central1 \
  --to-revisions <PREVIOUS_REVISION>=100
gcloud run services update-traffic ibay-app --region us-central1 \
  --to-revisions <PREVIOUS_REVISION>=100
gcloud run revisions list --service zero-wazan-broker --region us-central1
```

## Evidence checked

`git status`/`log`, `scripts/verify.sh` (local + GitHub Actions `verify` on
`rust-flash-organism`), Docker build + `docker run` smoke of both changed
images (amd64 via buildx for Cloud Run), live `curl` smoke of all three
services post-deploy, `zero-wazan-kernel/stream_server.py`,
`live-commerce/auth.py`, `migrations/postgres/`, `docs/payments/`.

---

# Hypermarket umbrella services — go-live readiness (2026-12-09, second pass)

Scope: `hypermarket-os/` (canonical ledger + E2E orders + transporter dashboards, :8104),
`cargo-exchange/` (quotes/negotiation/broker tasks, :8103), plus their interfaces to
`tracking/` (:8099, already deployed pattern) and `logistics-network/` (central + nationwide graphs).

## What was hardened in this pass

1. **Fail-closed write auth** on hypermarket-os + cargo-exchange (same pattern as the broker
   above): constant-time compare against `$HYPER_WRITE_TOKENS` / `$CARGO_WRITE_TOKENS`
   (comma-separated, `Authorization: Bearer` or `X-Api-Token`). Unset tokens = all writes 401.
   `ALLOW_UNAUTHENTICATED_WRITES=1` is the explicit local-demo opt-in only.
2. **1 MB body cap → 413**, `X-Content-Type-Options: nosniff`, CORS allowlist =
   `$CORS_ORIGINS` (unset = no cross-origin allowance), `OPTIONS` handling.
3. **Readiness**: hyper `GET /health` reports `db_writable` + auth mode; cargo `GET /health` added.
   `HOST`/`PORT` env-driven (`*_HOST`, `*_PORT`) for container/Cloud Run use.
4. **Cold-chain evidence**: tracking scans accept optional `temp_c` (additive migration,
   old DBs upgrade in place; verified stored + returned, suite green).
5. **Browser emitter configurability**: Mal.Div emitter endpoint resolves
   `window.MALDIV_HYPER_ENDPOINT` → script-tag `data-hyper-endpoint` → localhost default.
6. **Deploy artifacts**: `hypermarket-os/Dockerfile`, `cargo-exchange/Dockerfile` (both built
   locally 2026-12-09), `hypermarket-os/docker-compose.go-live.yml` (3 services, env-only secrets,
   named volumes), container smoke passed (health 200, write 401 without token, 201 with).
7. **Backup**: `hypermarket-os/backup.py` — online sqlite backups of all four DBs into
   timestamped folders (verified round-trip); schedule daily, keep ≥14 off-box.
8. **Seed**: `hypermarket-os/seed_demo.py` creates the demo clearance-officer transporter
   idempotently — replace profile/price book with the real officer's before promoting.

## Runbook (local/container)

```bash
export HYPER_WRITE_TOKENS=$(python3 -c "import secrets;print(secrets.token_urlsafe(32))")
export CARGO_WRITE_TOKENS=$HYPER_WRITE_TOKENS   # or a distinct token
docker compose -f hypermarket-os/docker-compose.go-live.yml up -d --build
curl http://127.0.0.1:8104/health   # db_writable:true, auth mode reported
python3 hypermarket-os/backup.py
```

## Blockers inherited (unchanged, still gate real-money launch)

- **Payments mock-only** (above): E2E `pay()` records tendered amounts/methods; no PSP is charged.
  BML/MIB merchant approval + MMA/Shariah steps in `docs/payments/readiness-evidence.md` still gate.
- **SQLite durability**: the Postgres path (`migrations/postgres/`) must land for Cloud Run
  persistence before marketing durable orders; container volumes above are the local equivalent.
- **`tracking/tracking.db` committed hash**: rotate that admin key before real credentials (above).
- **Operator onboarding**: vessel prices/bookings complete via public contacts in
  `cargo-exchange/data/operators.json` until operators accept API tokens of their own.
- **Edge rate-limiting** for public intake endpoints (above) applies to the new event ingest too:
  put Cloud Armor / reverse-proxy limits in front before promoting `:8104/events`.

Suites green this pass: hypermarket-os 11/11 + e2e 4/4, cargo-exchange 9/9,
tracking all-pass (incl. temp_c), logistics-network exit 0 (central + nationwide graphs).
