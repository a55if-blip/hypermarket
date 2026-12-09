"""Fail-closed write auth for the hypermarket/cargo APIs (mirrors the deployed
zero-wazan-broker pattern in GO_LIVE.md): writes require a token from the
env-configured set, compared in constant time. Unset env = writes denied for
everyone (401). Local demos must opt in explicitly with ALLOW_UNAUTHENTICATED_WRITES=1.
Reads and /health stay open; nothing secret is ever returned."""
import hmac
import os

WRITE_TOKENS_ENV = "HYPER_WRITE_TOKENS"
MAX_BODY = 1_000_000


def _tokens() -> list[str]:
    raw = os.environ.get(WRITE_TOKENS_ENV, "")
    return [t for t in raw.split(",") if t.strip()]


def writes_allowed(headers) -> bool:
    """headers: email.message-like with .get(). Bearer token or X-Api-Token."""
    presented = ""
    auth = headers.get("Authorization", "") or ""
    if auth.lower().startswith("bearer "):
        presented = auth[7:].strip()
    if not presented:
        presented = (headers.get("X-Api-Token", "") or "").strip()
    tokens = _tokens()
    if tokens:
        return any(hmac.compare_digest(presented, t) for t in tokens)
    if os.environ.get("ALLOW_UNAUTHENTICATED_WRITES") == "1":
        return True
    return False


def auth_status() -> dict:
    return {"write_auth": "tokens" if _tokens() else
            ("demo-open (ALLOW_UNAUTHENTICATED_WRITES=1)" if os.environ.get("ALLOW_UNAUTHENTICATED_WRITES") == "1"
             else "fail-closed (no tokens configured)")}


def cors_origin(headers, allowed: list[str]) -> str | None:
    origin = headers.get("Origin", "") or ""
    return origin if origin in allowed else None


def allowed_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "")
    return [o.strip() for o in raw.split(",") if o.strip()]
