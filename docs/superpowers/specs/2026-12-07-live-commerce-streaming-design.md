# Live Commerce Streaming Structure (design)

Date: 2026-12-07 · Repo: ibay-com-mv · Status: slice 1 (pure state) building

## Intent

Connect buyers with sellers in a live stream that the platform owns and can
moderate. Sellers host rooms and pin listings; buyers watch, chat and express
purchase intent; the platform creates rooms, moderates and can force-stop.
Purchase intents carry the pinned price (or `null` when not listed) into the
existing escrow/order pipeline — no price is ever invented.

## Roles

- `platform_owner` — creates rooms, can start/stop any stream, bans viewers.
- `seller` — hosts its own room: start/end, pin/unpin own listings.
- `buyer` — joins, chats, expresses purchase intent for pinned listings.

## Room lifecycle (forward-only, mirroring escrow discipline)

`planned? -> scheduled -> live -> ended` ; `scheduled -> cancelled`.

Terminal states (`ended`, `cancelled`) accept no further mutations; a correction
is a new room, never a reopen (same reason FR-012 reverses instead of updates).

## Event log

Every mutation appends one event `{seq, type, actor_id, payload}`. `seq` is
per-room, strictly increasing from 1, and `events_since(seq)` is the replay feed
for SSE/WebSocket consumers. The log is the source of truth; room fields are a
projection kept for reads.

## Purchase intent

`purchase_intent(buyer, listing_id, qty)` is allowed only when the listing is
pinned and the room is live. The returned intent is
`{listing_id, qty, unit_price_minor}` where `unit_price_minor` is the pin's
price or `null` (never coerced to 0). Downstream, the intent becomes an escrow
obligation (amount known) or a `quote_request` (price unknown).

## Moderation

Bans are per room and checked on join, chat and purchase intent. Opaque ids
only; no personal data in the log.

## Slice 2 (built 2026-12-07)

- `escrow_bridge.py` maps a purchase intent to `POST /api/escrow/obligations`
  when the pin has a price, and to a `quote_request` when it does not. It never
  submits a quote as an obligation; transport is injected.
- `store.py` persists rooms to SQLite: `live_rooms` (forward-only status and
  non-decreasing seq), append-only `live_events`, plus `live_pins` / `live_bans`
  projections. `save_room` is idempotent; `load_room` detects projection drift.
- `sse_server.py` serves `GET /rooms/{room_id}/events?since=N` as
  `text/event-stream`, bounded by max events/wait, with `/health` and `/rooms`.

## Non-goals

- No media transport, WebRTC/RTMP, recording or payment capture.
- No cross-process coordination yet: one writer per room is assumed.
