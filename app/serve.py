#!/usr/bin/env python3
"""Static marketplace UI server (stdlib only) with security headers.

Replaces `python3 -m http.server`, which sends no hardening headers.
Document root is this file's directory (or $APP_DIR). The broker hosts in
connect-src must stay in sync with BROKER_URL in assets/app.js / live-feed.js.
"""

from __future__ import annotations

import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BROKER_HOSTS = (
    "https://zero-wazan-broker-183385031114.us-central1.run.app",
    "https://zero-wazan-broker-vpirxcdnwa-uc.a.run.app",
    "https://live-commerce-vpirxcdnwa-uc.a.run.app",
)

CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: https:; "
    f"connect-src 'self' {' '.join(BROKER_HOSTS)}; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


class StaticHandler(SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        super().end_headers()


def main() -> None:
    root = Path(os.environ.get("APP_DIR", Path(__file__).resolve().parent))
    port = int(os.environ.get("PORT", "8080"))
    handler = partial(StaticHandler, directory=str(root))
    server = ThreadingHTTPServer(("0.0.0.0", port), handler)
    print(f"ibay app on 0.0.0.0:{port} (root {root})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
