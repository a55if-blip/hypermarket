# Mal.Div delivery tracking — NFC chain of custody

Buyer-tracked parcel delivery for the Maldives, where the parcel is scanned at
each handoff instead of tracked by GPS. That is the right model here: a boat at
sea has no continuous signal, and a passive NFC sticker has no battery to run
flat.

Runs on **stdlib only** — no pip installs, no framework.

```bash
python3 api.py            # http://127.0.0.1:8099
python3 test_tracking.py  # 12 tests
```

First run seeds two demo keys: `dev-courier-key`, `dev-admin-key`.

## The flow

```
Seller ──tap──> Courier ──tap──> Hub ──tap──> Ferry ──tap──> Island agent ──tap──> Buyer
   PICKED_UP        AT_HUB        LOADED      DEPARTED         ARRIVED          DELIVERED
```

Every tap is one row in `scan_events`. That table is **append-only** — there is
no update or delete path in the code. A custody record you can edit is not
evidence.

The buyer opens `https://track.maldiv.mv/t/<token>` and watches the timeline
update live over SSE. No app, no login, no account.

## Hardware

| Item | Spec | Cost |
|---|---|---|
| NFC tag | **NTAG213** (144 B) — enough for the URL | ~$0.10–0.30 each |
| Alternative | NTAG215 (504 B) if you want extra records | ~$0.25–0.60 |
| Buyer phone | any phone with NFC; QR fallback printed on the label | — |
| Courier phone | any Android/iOS with NFC + the scan app | — |

Write the NDEF URI record (`nfc.ndef_uri_payload(token)`) to the tag and **lock
it**. Print the human-readable `label_code` and a QR of the same URL underneath,
so a phone without NFC still works.

### Security — read this before printing 10,000 stickers

- **The NFC UID is not a secret.** "Magic" NTAG clones let anyone copy or forge
  a UID. The UID is stored for reference only and is never used to authenticate.
- **Trust comes from the courier's device key**, not from the tag. A scan is
  only accepted from an authenticated handler.
- **The token is the secret** — 160 bits of randomness, unguessable.
- Anyone who physically taps a tag can open that parcel's page. That is
  acceptable (it is the buyer's own parcel) *because the public page carries no
  PII*. No buyer name, no phone, no address, no courier name. Verified by
  `test_public_timeline_has_no_pii`.

## Offline at sea — the part that matters

A courier on a boat has no signal. The scan app therefore:

1. Captures each tap locally with `client_event_id` (a UUID) and `device_time`.
2. Queues the scans.
3. On reconnect, posts them to `POST /api/scans/batch`.

Server side:

- **Idempotent** on `(package_id, client_event_id)` — replaying the queue cannot
  duplicate a custody record.
- **Ordered by `device_time`**, not by arrival, so a batch that syncs out of
  order still reads correctly.
- **Late syncs are flagged, not rejected** — `synced_late: true` when the gap
  exceeds `LATE_SYNC_SECONDS` (default 900). The buyer sees "synced after signal
  returned" rather than a silently wrong timestamp.

## Event lifecycle

| Event | Sets status | Meaning |
|---|---|---|
| `PICKED_UP` | IN_TRANSIT | Collected from sender |
| `AT_HUB` | AT_HUB | At a sort/hub location |
| `LOADED` | LOADED | Loaded for departure |
| `DEPARTED` | IN_TRANSIT | Left the island |
| `ARRIVED` | ARRIVED | Reached destination island |
| `OUT_FOR_DELIVERY` | OUT_FOR_DELIVERY | With the final-mile courier |
| `DELIVERED` | DELIVERED | Handed over |
| `EXCEPTION` | EXCEPTION | Damage, refusal, address problem |

Status is derived from the latest event by `device_time`.

## API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | — | Liveness |
| GET | `/t/{token}` | — | **Buyer page** (HTML) |
| GET | `/api/track/{token}` | — | Public timeline (JSON, no PII) |
| GET | `/api/track/{token}/stream` | — | Live updates (SSE) |
| POST | `/api/scans` | `X-Api-Key` | One custody scan |
| POST | `/api/scans/batch` | `X-Api-Key` | Offline queue replay |
| POST | `/api/orders` | `X-Api-Key` (admin/agent) | Create order + issue tag |
| GET | `/api/orders/{id}` | `X-Api-Key` | Operator view |

Create an order and get the tag payload:

```bash
curl -X POST http://127.0.0.1:8099/api/orders \
  -H "Content-Type: application/json" -H "X-Api-Key: dev-admin-key" \
  -d '{"origin":"MALE","destination":"MAAFUSHI"}'
```

```json
{
  "package_id": "pkg_…",
  "tracking_token": "ve54giks…",
  "tracking_url": "https://track.maldiv.mv/t/ve54giks…",
  "label_code": "MD-VE54GI",
  "ndef_hex": "d1013855687474703a…"
}
```

`ndef_hex` is exactly what you write to the tag.

## Privacy and hardening

- Public endpoints are rate limited per IP (120/min).
- Handler keys are stored as SHA-256 and compared with `hmac.compare_digest`.
- `buyer_ref` is an external reference, never buyer PII.
- Responses set `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `Cache-Control: no-store`.
- Before production: run behind HTTPS, move keys to a secrets store, add
  per-handler rotation, and add an audit log for admin order creation.

## Integrating with the logistics network

`tracking/` and `logistics-network/` are complementary:

- `logistics-network` answers *"can this reach Maafushi by 17:00?"*
- `tracking` answers *"where is parcel MD-VE54GI right now?"*

A `DEPARTED` scan at Malé + a `logistics-network.eta()` for Malé→Maafushi gives
the buyer a **predicted** arrival before the boat lands, then the `ARRIVED` tap
confirms it. That is the whole product: prediction from the timetable, truth from
the tap.

## Not built (deliberately)

- No GPS tracking of couriers (not needed; privacy cost not worth it).
- No access to other operators' systems.
- No buyer accounts — the token *is* the credential.
