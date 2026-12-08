"""Run the live-commerce SSE service.

    python3 server.py --db live.db --host 0.0.0.0 --port 8080

Environment fallbacks: LIVE_DB, HOST, PORT, SSE_POLL_SECONDS, SSE_MAX_EVENTS,
SSE_MAX_WAIT_SECONDS. Authentication is x-api-key against the tracking
`handlers` table; /health stays public.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

import sse_server
import store


def parse_args(argv: list[str] | None = None, env: dict | None = None):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=env.get("LIVE_DB", "live.db"))
    parser.add_argument("--host", default=env.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(env.get("PORT", "8080")))
    parser.add_argument("--poll-seconds", type=float,
                        default=float(env.get("SSE_POLL_SECONDS", "1.0")))
    parser.add_argument("--max-events", type=int,
                        default=int(env.get("SSE_MAX_EVENTS", "100")))
    parser.add_argument("--max-wait-seconds", type=float,
                        default=float(env.get("SSE_MAX_WAIT_SECONDS", "60.0")))
    return parser.parse_args(argv)


def build_server(db_path: str, host: str = "127.0.0.1", port: int = 0,
                 poll_seconds: float = 1.0, max_events: int = 100,
                 max_wait_seconds: float = 60.0) -> ThreadingHTTPServer:
    """Ensure the live schema exists, then bind a threaded SSE server."""
    Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        store.ensure_tables(conn)
    finally:
        conn.close()
    handler = sse_server.make_handler(
        db_path, poll_seconds=poll_seconds, max_events=max_events,
        max_wait_seconds=max_wait_seconds,
    )
    return ThreadingHTTPServer((host, port), handler)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    server = build_server(
        args.db, args.host, args.port,
        poll_seconds=args.poll_seconds, max_events=args.max_events,
        max_wait_seconds=args.max_wait_seconds,
    )
    host, port = server.server_address[:2]
    print(f"live-commerce SSE on http://{host}:{port} (db {args.db})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
