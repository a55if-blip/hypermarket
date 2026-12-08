"""Dynamic inventory search.

  python -m search camera --seller Quikr --min 1000 --limit 20
  python -m serve 8765        -> GET /search?q=camera
"""
import argparse
import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yaml

from storage import sqlite_sync

ROOT = Path(__file__).resolve().parent


def _db():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    return str(ROOT / cfg["storage"]["sqlite_path"])


def search_cli():
    p = argparse.ArgumentParser()
    p.add_argument("query", nargs="?")
    p.add_argument("--seller")
    p.add_argument("--min", dest="min_price", type=float)
    p.add_argument("--max", dest="max_price", type=float)
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--sellers", action="store_true", help="list seller inventory counts")
    a = p.parse_args()
    con = sqlite_sync.connect(_db())
    if a.sellers:
        for r in con.execute(
            "SELECT seller_name, COUNT(*) n, ROUND(AVG(price_mvr),2) avg_price "
            "FROM products GROUP BY seller_name ORDER BY n DESC LIMIT 100"
        ):
            print(f"{r['n']:>5}  MVR {str(r['avg_price']):>12}  {r['seller_name']}")
        con.close()
        return
    rows = sqlite_sync.search(con, a.query or "", a.seller, a.limit, a.min_price, a.max_price)
    for r in rows:
        price = "Ask" if r["price_mvr"] is None else f"{r['price_mvr']:,.2f}"
        print(f"{r['id']:>9}  MVR {price:>12}  {r['title'][:70]}  | {r['seller_name']} | {r['url']}")
    print(f"-- {len(rows)} results --")
    con.close()


def serve(port=8765):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/search":
                q = parse_qs(u.query)
                con = sqlite_sync.connect(_db())
                rows = sqlite_sync.search(
                    con, q.get("q", [""])[0], q.get("seller", [None])[0],
                    min(200, int(q.get("limit", ["50"])[0])),
                    float(q["min"][0]) if "min" in q else None,
                    float(q["max"][0]) if "max" in q else None,
                )
                con.close()
                payload = {"count": len(rows), "results": [
                    {k: (html.escape(str(v)) if isinstance(v, str) else v)
                     for k, v in r.items() if k != "raw_json"} for r in rows
                ]}
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
            elif u.path in ("/", "/health"):
                body = b'{"ok":true,"endpoint":"/search?q=camera"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
            else:
                body = b'{"error":"not found"}'
                self.send_response(404)
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        serve(int(sys.argv[2]) if len(sys.argv) > 2 else 8765)
    else:
        search_cli()
