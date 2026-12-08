# Mal.Div Courier — NFC scan app

The operator half of `tracking/`. A courier taps a package's NFC sticker, picks
an event, and the custody record lands in the queue. No signal required.

Static files only — no build step, no dependencies. Serve over **HTTPS**
(Web NFC will not run on plain HTTP) alongside the tracking API.

```bash
cd ../tracking && python3 api.py          # API on :8099
cd ../courier-app && python3 -m http.server 8100   # app on :8100
```

Set the API base in `localStorage` key `md_base` (defaults to `location.origin`
when served from the same origin).

## Three scan paths

| Path | Browser | Notes |
|---|---|---|
| **Web NFC** (`NDEFReader`) | Android Chrome / Edge | Tap the sticker. Requires HTTPS + user gesture. |
| **BarcodeDetector** | Android Chrome | Decodes the printed QR fallback. |
| **Manual entry** | Everything, including iOS | Type the 32-char token or paste the tracking URL. |

### The iOS limit — stated honestly

**iOS Safari implements neither Web NFC nor BarcodeDetector.** An iPhone can
still tap an NFC tag and iOS will open the tracking URL in Safari, but it does
not hand the payload to the page. So on iOS this PWA falls back to manual
entry.

If iPhone couriers are a real share of your fleet, you need a native app
(Swift `NFCNDEFReaderSession`). This PWA does not pretend to cover that.

## Offline queue

`queue.js` writes every scan to **IndexedDB** before anything touches the
network:

- `client_event_id` — a UUID minted at the tap. The server is idempotent on
  `(package_id, client_event_id)`, so replaying the queue cannot create a
  duplicate custody record.
- `device_time` — captured at the tap, not at sync. The server orders the
  timeline by this, so a batch that syncs hours late still reads correctly.

`flush()` posts to `/api/scans/batch` and drops only what the server accepted.
A partial failure keeps the rest queued.

Verified against the live API:

```
first sync: {"accepted": 3, "duplicates": 0, "errors": []}
replay:     {"accepted": 0, "duplicates": 3, "errors": []}
```

## Files

| File | Purpose |
|---|---|
| `index.html` | App shell |
| `app.js` | Wiring: scan → resolve → record → sync |
| `scan.js` | Web NFC, QR decode, token parsing |
| `queue.js` | IndexedDB offline queue + batch flush |
| `sw.js` | Offline app shell. **Never caches `/api/`.** |
| `manifest.webmanifest` | Installable PWA |

36 KB total, no dependencies.

## Security notes

- The API key lives in `localStorage` and is sent as `X-Api-Key`. It is hashed
  server-side; a stolen device key is the main risk. Rotate keys per courier.
- `sw.js` explicitly refuses to cache `/api/*` — scans and tracking must always
  hit the server.
- The tag's NFC UID is never used for authentication (it is clonable). Trust
  comes from the device key; the token is the secret.
- `sync.js`/`queue.js` never log payloads to the console.

## Testing

```bash
python3 -c "..."   # see tracking/test_tracking.py for the server contract
```

The four JS modules parse clean under `node --input-type=module --check`.
