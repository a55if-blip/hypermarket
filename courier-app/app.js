import { makeRecord, enqueue, pendingRecords, flush } from "./queue.js";
import { nfcSupported, barcodeSupported, startNfc, tokenFrom, tokenFromImageFile } from "./scan.js";

const $ = (id) => document.getElementById(id);

const cfg = {
  get key() { return localStorage.getItem("md_key") || ""; },
  set key(v) { localStorage.setItem("md_key", v); },
  get loc() { return localStorage.getItem("md_loc") || "MALE"; },
  set loc(v) { localStorage.setItem("md_loc", v); },
  get base() { return localStorage.getItem("md_base") || location.origin; },
};

let nfcSession = null;
let pendingToken = null;

function show(id) {
  for (const s of ["setup", "scan", "confirm"]) {
    $(s).classList.toggle("hidden", s !== id);
  }
}

function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("on");
  setTimeout(() => t.classList.remove("on"), 2600);
}

function setNet(online) {
  const n = $("net");
  n.textContent = online ? "online" : "offline - will queue";
  n.className = "net " + (online ? "ok" : "warn");
}

async function renderQueue() {
  const rows = await pendingRecords();
  $("qCount").textContent = rows.length;
  $("qList").innerHTML = rows.slice(0, 8).map((r) => {
    const when = r.device_time.slice(11, 19);
    return "<li><b>" + r.event_type + "</b> " + r.package_id.slice(0, 12) +
      "... <span>" + when + " UTC</span></li>";
  }).join("");
}

async function sync() {
  if (!cfg.key) { toast("Add your API key first"); return; }
  const msg = $("syncMsg");
  msg.textContent = "syncing...";
  try {
    const r = await flush(cfg.base, cfg.key);
    msg.textContent = r.sent
      ? "sent " + r.sent + ", " + r.remaining + " left"
      : "nothing to sync";
    toast(r.sent ? "Synced " + r.sent + " scans" : "Queue already empty");
  } catch (e) {
    msg.textContent = "still offline: " + e.message;
  }
  renderQueue();
}

function onToken(tok) {
  if (nfcSession) { nfcSession.stop(); nfcSession = null; }
  pendingToken = tok;
  resolvePackage(tok);
}

async function resolvePackage(tok) {
  try {
    const r = await fetch(cfg.base + "/api/track/" + tok);
    if (!r.ok) throw new Error("HTTP " + r.status);
    const d = await r.json();
    $("pkgInfo").innerHTML =
      "<div class='code'>" + d.package + "</div>" +
      "<div>" + (d.origin && d.origin.name || "?") + " &rarr; " +
      (d.destination && d.destination.name || "?") + "</div>" +
      "<div class='st'>now: " + d.status + "</div>";
    show("confirm");
  } catch (e) {
    toast("Could not resolve tag: " + e.message);
    show("scan");
  }
}

function startTap() {
  if (!nfcSupported()) {
    toast("Web NFC unavailable here - use QR or enter the code");
    return;
  }
  try {
    nfcSession = startNfc(onToken, (e) => toast(e.message));
    toast("Hold the phone against the sticker");
  } catch (e) {
    toast(e.message);
  }
}

function startQr() {
  if (!barcodeSupported()) {
    toast("No QR decoder in this browser - enter the code instead");
    return;
  }
  $("qrFile").click();
}

async function record() {
  if (!pendingToken) { toast("Scan a tag first"); return; }
  const rec = makeRecord({
    packageId: pendingToken,
    eventType: $("ev").value,
    locationId: cfg.loc,
    note: $("note").value || null,
  });
  await enqueue(rec);
  $("note").value = "";
  pendingToken = null;
  show("scan");
  renderQueue();
  toast(navigator.onLine ? "Recorded - tap Sync now" : "Recorded - queued offline");
  if (navigator.onLine) sync();
}

async function loadLocations() {
  const sel = $("loc");
  const known = ["MALE", "HULHUMALE", "MAAFUSHI", "FERIDHOO"];
  for (const id of known) {
    const o = document.createElement("option");
    o.value = id; o.textContent = id;
    if (id === cfg.loc) o.selected = true;
    sel.appendChild(o);
  }
}

function init() {
  if (navigator.serviceWorker) navigator.serviceWorker.register("sw.js").catch(() => {});
  setNet(navigator.onLine);
  window.addEventListener("online", () => { setNet(true); sync(); });
  window.addEventListener("offline", () => setNet(false));

  $("saveKey").onclick = () => {
    cfg.key = $("key").value.trim();
    cfg.loc = $("loc").value;
    if (!cfg.key) { toast("Key required"); return; }
    show("scan");
    toast("Saved");
  };
  $("tapBtn").onclick = startTap;
  $("qrBtn").onclick = startQr;
  $("manualBtn").onclick = () => {
    const v = prompt("Enter the 32-character tracking code or full URL");
    const tok = tokenFrom(v);
    if (!tok) { toast("That is not a tracking code"); return; }
    onToken(tok);
  };
  $("qrFile").onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try { onToken(await tokenFromImageFile(f)); }
    catch (err) { toast(err.message); }
    e.target.value = "";
  };
  $("recordBtn").onclick = record;
  $("cancelBtn").onclick = () => { pendingToken = null; show("scan"); };
  $("syncBtn").onclick = sync;

  loadLocations();
  renderQueue();
  show(cfg.key ? "scan" : "setup");
  if (nfcSupported()) $("tapBtn").textContent = "Tap a tag";
  else $("tapBtn").textContent = "NFC not available here";
  $("cap").textContent = barcodeSupported()
    ? "Web NFC: " + (nfcSupported() ? "yes" : "no") + " · QR decoder: yes"
    : "Web NFC: " + (nfcSupported() ? "yes" : "no") + " · QR decoder: no (iOS) - use manual entry";
}

document.addEventListener("DOMContentLoaded", init);
