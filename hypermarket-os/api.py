"""Hypermarket OS JSON API (stdlib only). Run: python3 api.py  # :8104
POST /events {client_event_id,type,island,atoll,category,amount_mvr,ref,payload}
POST /analyze {pickup_threshold,hub_threshold,lane_threshold,category_threshold}
GET  /health | GET /proposals?status=PROPOSED
POST /proposals/{id}/decide {approve,actor} | POST /proposals/{id}/activate {actor}
"""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from engine import HyperOS, HyperError
import auth as _auth
from e2e_order import E2E, E2EError, FIELD_REGISTRY
from urllib.parse import urlparse as _up, parse_qs as _pq

OS_ = HyperOS(db_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "hyper.db"))
E2E_ = E2E(db_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "e2e.db"), hyper=OS_)
LOCK = threading.RLock()
PORT = int(os.environ.get("HYPER_PORT", "8104"))
HOST = os.environ.get("HYPER_HOST", "127.0.0.1")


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
            if self.path.startswith("/health"):
                h = OS_.health()
                try:
                    OS_.db.execute("SELECT 1"); h["db_writable"] = True
                except Exception:
                    h["db_writable"] = False
                h["auth"] = _auth.auth_status()
                return self._send(200, h)
            if self.path.startswith("/dashboard/fields"):
                return self._send(200, FIELD_REGISTRY)
            if "/dashboard" in self.path and "/transporters/" in self.path:
                u = _up(self.path); q = _pq(u.query)
                tid = [x for x in u.path.split("/") if x][1]
                fields = q.get("fields", [None])[0]
                spec = E2E_.build_dashboard(tid, fields.split(",") if fields else None)
                if q.get("format", ["json"])[0] == "html":
                    body = E2E_.render_dashboard_html(spec).encode()
                    self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
                return self._send(200, spec)
            if self.path == "/e2e/orders" or self.path.startswith("/e2e/orders?"):
                st = _pq(_up(self.path).query).get("status", [None])[0]
                return self._send(200, E2E_.list_orders(st))
            if self.path.startswith("/e2e/orders/"):
                return self._send(200, E2E_.order_view(self.path.split("/")[-1]))
            if self.path.startswith("/proposals"):
                st = self.path.split("status=")[-1] if "status=" in self.path else None
                return self._send(200, OS_.proposals(st))
            return self._send(404, {"error": "not found"})

    def do_OPTIONS(self):
        self._send(204, {})

    def do_POST(self):
        if int(self.headers.get("Content-Length") or 0) > _auth.MAX_BODY:
            return self._send(413, {"error": "request body too large"})
        if not _auth.writes_allowed(self.headers):
            return self._send(401, {"error": "write token required (fail-closed; configure HYPER_WRITE_TOKENS)"})
        with LOCK:
            parts = [p for p in self.path.split("/") if p]
            try:
                b = self._json()
                if self.path == "/events":
                    return self._send(201, OS_.ingest(b["client_event_id"], b["type"], b.get("island", ""),
                                                       b.get("atoll", ""), b.get("category", ""),
                                                       b.get("amount_mvr"), b.get("ref", ""), b.get("payload")))
                if self.path == "/analyze":
                    return self._send(200, OS_.analyze(
                        pickup_threshold=b.get("pickup_threshold", 20),
                        hub_threshold=b.get("hub_threshold", 120),
                        lane_threshold=b.get("lane_threshold", 8),
                        category_threshold=b.get("category_threshold", 15)))
                if len(parts) == 3 and parts[0] == "proposals" and parts[2] == "decide":
                    OS_.decide(parts[1], bool(b["approve"]), b["actor"]); return self._send(200, {"ok": True})
                if len(parts) == 3 and parts[0] == "proposals" and parts[2] == "activate":
                    OS_.activate(parts[1], b["actor"]); return self._send(200, {"ok": True})
                if self.path == "/transporters":
                    return self._send(201, {"transporter_id": E2E_.create_transporter(b.get("profile", {}), b.get("price_book", []))})
                if self.path == "/e2e/orders":
                    return self._send(201, {"order_id": E2E_.create_order(b["buyer_name"], b.get("buyer_contact", ""), b["dest_island"], b["items"], b["transporter_id"], b.get("dest_atoll", ""))})
                if len(parts) == 4 and parts[0] == "e2e" and parts[1] == "orders":
                    oid, action = parts[2], parts[3]
                    if action == "pay": E2E_.pay(oid, b["amount_mvr"], b.get("method", "bml_transfer"), b.get("reference", ""))
                    elif action == "wholesaler": E2E_.wholesaler_confirm(oid, b["wholesaler_name"], b.get("stock_ref", ""))
                    elif action == "godown": E2E_.godown_pack(oid, b["warehouse"], b["packaging_grade"], b["photo_refs"], b["packed_by"])
                    elif action == "clearance": E2E_.clearance(oid, b["presented_authorities"])
                    elif action == "book-vessel": E2E_.book_vessel(oid, b["operator_id"], b.get("vessel", ""), b["price_mvr"])
                    elif action == "custody": E2E_.custody(oid, b["event"], b["actor"], b.get("place", ""))
                    elif action == "settle": E2E_.settle(oid)
                    elif action == "cancel": E2E_.cancel(oid, b.get("actor", ""), b.get("reason", ""))
                    else: return self._send(404, {"error": "unknown e2e action"})
                    return self._send(200, {"ok": True})
                return self._send(404, {"error": "not found"})
            except (HyperError, E2EError) as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(400, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"hypermarket-os on http://127.0.0.1:{PORT}")
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
