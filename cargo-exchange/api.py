"""Cargo-exchange JSON API (stdlib only, same spirit as tracking/api.py).

Run: python3 api.py            # http://127.0.0.1:8103
Endpoints (JSON in/out):
  GET  /operators
  GET  /route?from=MALE&to=MAAFUSHI&day=Mon&time=08:00      -> verified-graph candidates (honest outside coverage)
  POST /cargo            {shipper_role, shipper_name, origin_island, dest_island, goods_class, nature,
                          packaging, weight_kg, dims_cm:[L,W,H], photo_refs:[], handling:{}, ready_at, declared_value_mvr}
  POST /cargo/{id}/photo {photo_ref, content_hash}
  POST /quotes           {cargo_id, operator_id, vessel, price_mvr, conditions}   (repeat = live price update, version++)
  POST /counter          {cargo_id, quote_id, actor, amount_mvr, note}
  POST /approve          {cargo_id, quote_id}                                        (requires cargo photo; pins version)
  GET  /cargo/{id}
  POST /broker-tasks     {booking_id, broker, warehouse, jetty, vessel, port_customs}
  POST /broker-tasks/{id}/events {event, place, actor, note}                        (tracking custody vocabulary)
"""
import json
import os
import threading

LOCK = threading.RLock()  # sqlite store is single-writer; serialize requests
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from engine import Exchange, CargoError
import auth as _auth

EX = Exchange()
PORT = int(os.environ.get("CARGO_PORT", "8103"))
HOST = os.environ.get("CARGO_HOST", "127.0.0.1")


class H(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        _origin = _auth.cors_origin(self.headers, _auth.allowed_origins())
        if _origin:
            self.send_header("Access-Control-Allow-Origin", _origin)
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Api-Token")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_GET(self):
      with LOCK:
        u = urlparse(self.path)
        try:
            if u.path == "/health":
                try:
                    EX.db.execute("SELECT 1"); ok = True
                except Exception:
                    ok = False
                return self._send(200, {"ok": ok, "db_writable": ok, "auth": _auth.auth_status()})
            if u.path == "/operators":
                return self._send(200, EX.operators())
            if u.path == "/route":
                q = parse_qs(u.query)
                return self._send(200, EX.route_candidates(q.get("from", [""])[0], q.get("to", [""])[0],
                                                           q.get("day", [None])[0], q.get("time", [None])[0]))
            if u.path.startswith("/cargo/"):
                return self._send(200, EX.cargo_view(u.path.split("/")[2]))
            return self._send(404, {"error": "not found"})
        except CargoError as e:
            return self._send(400, {"error": str(e)})

    def do_OPTIONS(self):
        self._send(204, {})

    def do_POST(self):
      if int(self.headers.get("Content-Length") or 0) > _auth.MAX_BODY:
            return self._send(413, {"error": "request body too large"})
      if not _auth.writes_allowed(self.headers):
            return self._send(401, {"error": "write token required (fail-closed; configure CARGO_WRITE_TOKENS)"})
      with LOCK:
        u = urlparse(self.path)
        parts = [p for p in u.path.split("/") if p]
        try:
            b = self._json()
            if u.path == "/cargo":
                return self._send(201, {"cargo_id": EX.create_cargo(**b)})
            if len(parts) == 3 and parts[0] == "cargo" and parts[2] == "photo":
                return self._send(200, {"photo_digest": EX.add_photo(parts[1], b["photo_ref"], b.get("content_hash", ""))})
            if u.path == "/quotes":
                return self._send(201, {"quote_id": EX.submit_quote(b["cargo_id"], b["operator_id"], b.get("vessel", ""),
                                                                     b["price_mvr"], conditions=b.get("conditions", ""))})
            if u.path == "/counter":
                EX.counter(b["cargo_id"], b["quote_id"], b["actor"], b["amount_mvr"], b.get("note", ""))
                return self._send(200, {"ok": True})
            if u.path == "/approve":
                return self._send(201, {"booking_id": EX.approve(b["cargo_id"], b["quote_id"])})
            if u.path == "/broker-tasks":
                return self._send(201, {"task_id": EX.assign_broker(b["booking_id"], b["broker"], b["warehouse"],
                                                                     b["jetty"], b["vessel"], b.get("port_customs", ""))})
            if len(parts) == 3 and parts[0] == "broker-tasks" and parts[2] == "events":
                EX.broker_event(parts[1], b["event"], b["place"], b["actor"], b.get("note", ""))
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})
        except CargoError as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:  # malformed JSON / missing keys: honest 400, never a stack leak
            return self._send(400, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, *a):  # quiet
        pass


if __name__ == "__main__":
    print(f"cargo-exchange on http://127.0.0.1:{PORT}")
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
