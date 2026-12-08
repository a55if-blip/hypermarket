#!/usr/bin/env python3
"""Mal.Div delivery tracking API — stdlib only (no pip installs).

Run:
    python3 api.py                  # http://127.0.0.1:8099

Buyer page:   GET  /t/<token>
Public JSON:  GET  /api/track/<token>
Live stream:  GET  /api/track/<token>/stream   (SSE)
Courier scan: POST /api/scans          (X-Api-Key)
Offline sync: POST /api/scans/batch    (X-Api-Key)
New order:    POST /api/orders         (X-Api-Key, role admin|agent)
Health:       GET  /health
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).parent))

import nfc  # noqa: E402
import store  # noqa: E402

HOST = os.environ.get("TRACKING_HOST", "127.0.0.1")
PORT = int(os.environ.get("TRACKING_PORT", "8099"))
PUBLIC_BASE = os.environ.get("PUBLIC_BASE", f"http://{HOST}:{PORT}")

# Simple per-IP rate limit for the public endpoints.
_RL = {}
_RL_LOCK = threading.Lock()
RL_WINDOW = 60
RL_MAX = 120


def rate_limited(ip: str) -> bool:
    now = time.time()
    with _RL_LOCK:
        count, start = _RL.get(ip, (0, now))
        if now - start > RL_WINDOW:
            _RL[ip] = (1, now)
            return False
        if count >= RL_MAX:
            return True
        _RL[ip] = (count + 1, start)
        return False


BUYER_PAGE = """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Track your parcel · Mal.Div</title>
<style>
:root{--bg:#0b1220;--card:#121b2e;--ink:#e8eefc;--mut:#8fa3c8;--ok:#22c55e;--acc:#38bdf8;--warn:#f59e0b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:520px;margin:0 auto;padding:24px 18px 64px}
.brand{font-weight:700;letter-spacing:.14em;font-size:12px;color:var(--acc);text-transform:uppercase}
h1{font-size:22px;margin:6px 0 2px}
.sub{color:var(--mut);font-size:14px;margin-bottom:20px}
.card{background:var(--card);border:1px solid #1e2b45;border-radius:14px;padding:16px;margin-bottom:14px}
.status{display:flex;align-items:center;gap:10px;font-weight:600}
.dot{width:10px;height:10px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 4px rgba(34,197,94,.15)}
.route{display:flex;justify-content:space-between;margin-top:14px;font-size:14px;color:var(--mut)}
.route b{display:block;color:var(--ink);font-size:15px;margin-top:2px}
ol{list-style:none;margin:0;padding:0}
li{position:relative;padding:0 0 18px 26px;border-left:2px solid #24334f;margin-left:6px}
li:last-child{border-left-color:transparent;padding-bottom:0}
li::before{content:"";position:absolute;left:-7px;top:4px;width:12px;height:12px;border-radius:50%;background:#24334f;border:2px solid var(--card)}
li.done::before{background:var(--ok)}
li.now::before{background:var(--acc);box-shadow:0 0 0 4px rgba(56,189,248,.18)}
.ev{font-weight:600}
.meta{color:var(--mut);font-size:13px}
.late{color:var(--warn);font-size:12px}
.empty{color:var(--mut);font-size:14px}
.live{font-size:12px;color:var(--mut);margin-top:8px}
.live b{color:var(--ok)}
</style></head>
<body><div class="wrap">
<div class="brand">Mal.Div · Delivery</div>
<h1>Track your parcel</h1>
<div class="sub" id="sub">Loading…</div>
<div class="card" id="head"></div>
<div class="card"><div style="font-weight:600;margin-bottom:14px">Journey</div><ol id="tl"></ol></div>
<div class="live" id="live"></div>
</div>
<script>
const TOKEN = location.pathname.split("/").pop();
const $ = id => document.getElementById(id);
const fmt = iso => { try { const d=new Date(iso); return d.toLocaleString(undefined,{weekday:"short",hour:"2-digit",minute:"2-digit"});} catch(e){return iso;} };
function render(d){
  $("sub").textContent = (d.package||"Parcel") + " · " + d.status.replace(/_/g," ").toLowerCase();
  $("head").innerHTML =
    '<div class="status"><span class="dot"></span><span>'+d.status.replace(/_/g," ")+'</span></div>'+
    '<div class="route"><div>From<b>'+(d.origin&&d.origin.name||"—")+'</b></div><div style="text-align:right">To<b>'+(d.destination&&d.destination.name||"—")+'</b></div></div>';
  const tl=$("tl");
  if(!d.timeline.length){ tl.innerHTML='<div class="empty">Waiting for the first scan.</div>'; return; }
  tl.innerHTML = d.timeline.map((e,i)=>{
    const last = i===d.timeline.length-1;
    return '<li class="'+(last?'now':'done')+'"><div class="ev">'+e.label+'</div>'+
      '<div class="meta">'+fmt(e.at)+(e.place?' · '+e.place:'')+(e.atoll?' ('+e.atoll+')':'')+'</div>'+
      (e.synced_late?'<div class="late">synced after signal returned</div>':'')+'</li>';
  }).join("");
}
async function load(){
  try{ const r=await fetch("/api/track/"+TOKEN); if(!r.ok){ $("sub").textContent="Parcel not found"; return;} render(await r.json()); }
  catch(e){ $("sub").textContent="Network error"; }
}
load();
try{
  const es=new EventSource("/api/track/"+TOKEN+"/stream");
  es.onmessage=ev=>{ render(JSON.parse(ev.data)); $("live").innerHTML='<b>●</b> live'; };
  es.onerror=()=>{ $("live").textContent="reconnecting…"; };
}catch(e){}
setInterval(load, 30000);
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "MalDivTrack/1.0"

    # -- helpers --------------------------------------------------------- #

    def _send(self, code: int, body: bytes, ctype: str = "application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length", 0) or 0)
        if n <= 0 or n > 1_000_000:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}

    def _auth(self, conn):
        key = self.headers.get("X-Api-Key", "")
        row = store.authenticate(conn, key)
        if row is None:
            self._json(401, {"error": "invalid or missing API key"})
        return row

    def log_message(self, fmt, *args):  # quieter logs
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # -- routing --------------------------------------------------------- #

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Api-Key")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path

        if path == "/health":
            return self._json(200, {"ok": True, "service": "maldiv-tracking"})

        m = re.fullmatch(r"/t/([A-Za-z0-9]{20,64})", path)
        if m:
            return self._send(200, BUYER_PAGE.encode(), "text/html; charset=utf-8")

        m = re.fullmatch(r"/api/track/([A-Za-z0-9]{20,64})", path)
        if m:
            if rate_limited(self.client_address[0]):
                return self._json(429, {"error": "too many requests"})
            conn = store.connect()
            try:
                data = store.public_timeline(conn, m.group(1))
            finally:
                conn.close()
            return self._json(200, data) if data else self._json(404, {"error": "not found"})

        m = re.fullmatch(r"/api/track/([A-Za-z0-9]{20,64})/stream", path)
        if m:
            return self._stream(m.group(1))

        m = re.fullmatch(r"/api/orders/([A-Za-z0-9_]+)", path)
        if m:
            conn = store.connect()
            try:
                if self._auth(conn) is None:
                    return
                row = conn.execute(
                    "SELECT p.*, o.origin, o.destination FROM packages p"
                    " JOIN orders o ON o.id=p.order_id WHERE p.id=? OR p.label_code=?",
                    (m.group(1), m.group(1)),
                ).fetchone()
            finally:
                conn.close()
            return self._json(200, dict(row)) if row else self._json(404, {"error": "not found"})

        return self._json(404, {"error": "no route"})

    def do_POST(self):
        path = urlparse(self.path).path
        body = self._body()

        if path == "/api/scans":
            return self._scan(body, batch=False)
        if path == "/api/scans/batch":
            return self._scan(body, batch=True)
        if path == "/api/orders":
            return self._create_order(body)
        return self._json(404, {"error": "no route"})

    # -- handlers -------------------------------------------------------- #

    def _scan(self, body: dict, batch: bool):
        conn = store.connect()
        try:
            handler = self._auth(conn)
            if handler is None:
                return
            if batch:
                scans = body.get("scans") or []
                if not isinstance(scans, list):
                    return self._json(400, {"error": "scans must be a list"})
                result = store.record_batch(conn, handler["id"], scans)
                return self._json(200, result)

            if not body.get("package_id") or not body.get("event_type"):
                return self._json(400, {"error": "package_id and event_type required"})
            try:
                result = store.record_scan(
                    conn,
                    package_id=body["package_id"],
                    client_event_id=body.get("client_event_id") or store._id("cli"),
                    handler_id=handler["id"],
                    event_type=body["event_type"],
                    device_time=body.get("device_time") or store.now_iso(),
                    location_id=body.get("location_id"),
                    lat=body.get("lat"), lon=body.get("lon"),
                    note=body.get("note"),
                )
            except ValueError as exc:
                return self._json(400, {"error": str(exc)})
            return self._json(200, result)
        finally:
            conn.close()

    def _create_order(self, body: dict):
        conn = store.connect()
        try:
            handler = self._auth(conn)
            if handler is None:
                return
            if handler["role"] not in ("admin", "agent"):
                return self._json(403, {"error": "role not permitted"})
            if not body.get("origin") or not body.get("destination"):
                return self._json(400, {"error": "origin and destination required"})
            token = nfc.new_token()
            order_id = store.create_order(
                conn, body["origin"], body["destination"], body.get("buyer_ref"))
            pkg_id = store.create_package(
                conn, order_id, token,
                tag_uid=body.get("tag_uid"),
                label_code=nfc.label_code(token),
            )
            return self._json(201, {
                "package_id": pkg_id,
                "order_id": order_id,
                "tracking_token": token,
                "tracking_url": nfc.tracking_url(token, PUBLIC_BASE),
                "label_code": nfc.label_code(token),
                "ndef_hex": nfc.ndef_uri_payload(token, PUBLIC_BASE).hex(),
            })
        finally:
            conn.close()

    def _stream(self, token: str):
        if rate_limited(self.client_address[0]):
            return self._json(429, {"error": "too many requests"})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        last_sig = None
        deadline = time.time() + 300  # 5 minutes per connection
        try:
            while time.time() < deadline:
                conn = store.connect()
                try:
                    data = store.public_timeline(conn, token)
                finally:
                    conn.close()
                if data is None:
                    break
                sig = (data["status"], data["last_update"], len(data["timeline"]))
                if sig != last_sig:
                    payload = json.dumps(data)
                    self.wfile.write(f"data: {payload}\n\n".encode())
                    self.wfile.flush()
                    last_sig = sig
                time.sleep(2)
        except (BrokenPipeError, ConnectionResetError):
            pass


def ensure_seed():
    """Create a demo handler + locations so the API is usable on first run."""
    conn = store.connect()
    try:
        store.init_db(conn)
        if conn.execute("SELECT COUNT(*) c FROM handlers").fetchone()["c"] == 0:
            store.create_handler(conn, "Demo Courier", "courier", "dev-courier-key")
            store.create_handler(conn, "Demo Admin", "admin", "dev-admin-key")
            for lid, name, atoll, lat, lon in [
                ("MALE", "Malé", "MLE", 4.1755, 73.5093),
                ("HULHUMALE", "Hulhumalé", "MLE", 4.2119, 73.5405),
                ("MAAFUSHI", "Maafushi", "K", 3.9417, 73.4903),
                ("FERIDHOO", "Feridhoo", "AA", 4.0511, 72.7256),
            ]:
                store.create_location(conn, lid, name, atoll, lat, lon)
            sys.stderr.write("seeded demo keys: dev-courier-key, dev-admin-key\n")
    finally:
        conn.close()


def main():
    ensure_seed()
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    sys.stderr.write(f"Mal.Div tracking on http://{HOST}:{PORT}\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()


if __name__ == "__main__":
    main()
