"""Minimal SSE endpoint for live-commerce room events (stdlib only).

GET /rooms/{room_id}/events?since=N streams events with seq > N as
text/event-stream. Bounded by `max_events` and `max_wait_seconds` so a test or a
short-lived consumer always terminates; real consumers reconnect with `since`.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import auth
import store


def sse_frame(event: dict) -> str:
    data = json.dumps(event, separators=(",", ":"), sort_keys=True)
    return f"id: {event['seq']}\nevent: {event['type']}\ndata: {data}\n\n"


def make_handler(db_path: str, *, poll_seconds: float = 1.0,
                 max_events: int = 100, max_wait_seconds: float = 60.0,
                 require_auth: bool = True):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *args):  # keep test output clean
            pass

        def _json(self, status: int, body: dict) -> None:
            payload = json.dumps(body, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _stream(self, room_id: str, since: int) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            started = time.monotonic()
            cursor, sent = since, 0
            while sent < max_events and time.monotonic() - started < max_wait_seconds:
                conn = sqlite3.connect(db_path)
                try:
                    events = store.events_after(conn, room_id, cursor)
                finally:
                    conn.close()
                for event in events:
                    self.wfile.write(sse_frame(event).encode())
                    self.wfile.flush()
                    cursor, sent = event["seq"], sent + 1
                    if sent >= max_events:
                        break
                if not events:
                    if poll_seconds <= 0:
                        break  # bounded test mode: never busy-loop
                    time.sleep(poll_seconds)

        def _authorized(self) -> bool:
            conn = sqlite3.connect(db_path)
            try:
                return auth.authorize(self.headers, conn) is not None
            finally:
                conn.close()

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                return self._json(200, {"ok": True})
            if require_auth and not self._authorized():
                return self._json(401, {"error": "unauthorized"})
            if parsed.path == "/rooms":
                conn = sqlite3.connect(db_path)
                try:
                    rooms = store.list_rooms(conn)
                finally:
                    conn.close()
                return self._json(200, {"rooms": rooms})
            prefix, suffix = "/rooms/", "/events"
            if parsed.path.startswith(prefix) and parsed.path.endswith(suffix):
                room_id = parsed.path[len(prefix):-len(suffix)]
                raw_since = parse_qs(parsed.query).get("since", ["0"])[0]
                try:
                    since = int(raw_since)
                except ValueError:
                    return self._json(400, {"error": "since must be an integer"})
                if since < 0:
                    return self._json(400, {"error": "since must be >= 0"})
                conn = sqlite3.connect(db_path)
                try:
                    room = store.load_room(conn, room_id)
                finally:
                    conn.close()
                if room is None:
                    return self._json(404, {"error": f"room {room_id} not found"})
                return self._stream(room_id, since)
            return self._json(404, {"error": "not found"})

    return Handler


def serve(db_path: str, *, poll_seconds: float = 1.0, max_events: int = 100,
          max_wait_seconds: float = 60.0,
          require_auth: bool = True) -> ThreadingHTTPServer:
    """Start a threaded SSE server on an ephemeral port; caller shuts it down."""
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        make_handler(db_path, poll_seconds=poll_seconds, max_events=max_events,
                     max_wait_seconds=max_wait_seconds, require_auth=require_auth),
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
