#!/usr/bin/env python3
"""Redact credential-shaped values from a HAR file (stdlib only).

Usage: python3 redact_har.py <in.har> <out.har>

Replaces values of Authorization/Cookie/Set-Cookie/x-api-key-style headers,
matching cookies, and secret-looking query params with "REDACTED".
Prints JSON counts + sha256 of the redacted output. The redacted file is
still sensitive (URLs, bodies) — keep it out of git; this only removes the
credential material that must never travel.
"""

from __future__ import annotations

import hashlib
import json
import sys

REDACTED = "REDACTED"
SECRET_HEADERS = {
    "authorization", "cookie", "set-cookie", "x-api-key", "x-admin-token",
    "x-stream-token", "proxy-authorization",
}
SECRET_PARAMS = {
    "key", "api_key", "apikey", "token", "access_token", "refresh_token",
    "password", "secret", "signature", "session", "sid",
}


def _redact_pairs(pairs: list) -> int:
    n = 0
    for item in pairs or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).lower()
        if name in SECRET_HEADERS or name in SECRET_PARAMS:
            if item.get("value"):
                item["value"] = REDACTED
                n += 1
    return n


def redact(har: dict) -> int:
    count = 0
    entries = har.get("log", {}).get("entries", []) if isinstance(har, dict) else []
    for entry in entries:
        req = entry.get("request", {})
        count += _redact_pairs(req.get("headers"))
        count += _redact_pairs(req.get("queryString"))
        count += _redact_pairs(req.get("cookies"))
        resp = entry.get("response", {})
        count += _redact_pairs(resp.get("headers"))
        count += _redact_pairs(resp.get("cookies"))
    return count


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: redact_har.py <in.har> <out.har>", file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as fh:
        har = json.load(fh)
    redacted = redact(har)
    payload = json.dumps(har, ensure_ascii=False).encode("utf-8")
    with open(argv[2], "wb") as fh:
        fh.write(payload)
    entries = har.get("log", {}).get("entries", []) if isinstance(har, dict) else []
    print(json.dumps({
        "entries": len(entries),
        "fields_redacted": redacted,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "output": argv[2],
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
