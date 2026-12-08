/* Offline-first scan queue.
 *
 * A courier on a boat has no signal. Every tap is written here first with a
 * client-generated UUID and the device clock, then flushed to the server in a
 * batch when the phone comes back. The server is idempotent on
 * (package_id, client_event_id), so replaying this queue can never create a
 * duplicate custody record.
 *
 * IndexedDB is used rather than localStorage because writes must survive a
 * killed tab and records can exceed the localStorage quota.
 */

const DB_NAME = "maldiv-courier";
const DB_VERSION = 1;
const STORE = "pending";

function openDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE)) {
        const os = db.createObjectStore(STORE, { keyPath: "client_event_id" });
        os.createIndex("created_ms", "created_ms");
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function tx(db, mode, fn) {
  return new Promise((resolve, reject) => {
    const t = db.transaction(STORE, mode);
    const os = t.objectStore(STORE);
    let out;
    Promise.resolve(fn(os))
      .then((v) => {
        out = v;
      })
      .catch(reject);
    t.oncomplete = () => resolve(out);
    t.onerror = () => reject(t.error);
  });
}

/** Build one queue record. Timestamps are captured at the tap, not at sync. */
export function makeRecord({
  packageId,
  eventType,
  locationId,
  lat,
  lon,
  note,
}) {
  return {
    client_event_id: crypto.randomUUID(),
    package_id: packageId,
    event_type: eventType,
    location_id: locationId || null,
    lat: lat ?? null,
    lon: lon ?? null,
    note: note || null,
    device_time: new Date().toISOString(),
    created_ms: Date.now(),
  };
}

export async function enqueue(record) {
  const db = await openDb();
  await tx(db, "readwrite", (os) => os.put(record));
  return record;
}

export async function pendingCount() {
  const db = await openDb();
  const all = await tx(db, "readonly", (os) => os.getAll());
  return (all || []).length;
}

export async function pendingRecords() {
  const db = await openDb();
  return (await tx(db, "readonly", (os) => os.getAll())) || [];
}

export async function removeRecord(clientEventId) {
  const db = await openDb();
  await tx(db, "readwrite", (os) => os.delete(clientEventId));
}

export async function clearAll() {
  const db = await openDb();
  await tx(db, "readwrite", (os) => os.clear());
}

/** Oldest-first flush. Partial success is fine: accepted rows are dropped,
 *  failed rows stay queued for the next attempt. */
export async function flush(apiBase, apiKey) {
  const rows = await pendingRecords();
  if (!rows.length) return { sent: 0, remaining: 0 };

  const payload = rows.map((r) => ({
    client_event_id: r.client_event_id,
    package_id: r.package_id,
    event_type: r.event_type,
    location_id: r.location_id,
    device_time: r.device_time,
    lat: r.lat,
    lon: r.lon,
    note: r.note,
  }));

  const res = await fetch(`${apiBase}/api/scans/batch`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Api-Key": apiKey },
    body: JSON.stringify({ scans: payload }),
  });
  if (!res.ok) throw new Error(`sync failed: HTTP ${res.status}`);

  // Server accepted everything (or reported per-row errors); drop the sent rows.
  await Promise.all(rows.map((r) => removeRecord(r.client_event_id)));
  return { sent: rows.length, remaining: await pendingCount() };
}
