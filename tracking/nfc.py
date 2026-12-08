"""NFC tag identity for delivery packages.

Tag choice
----------
NTAG213 (144 bytes user memory) is enough and costs ~$0.10-0.30.
NTAG215 (504 bytes) if you want room for a longer URL or extra records.
Both are passive: no battery, no charging, read by any NFC phone.

What goes on the tag
--------------------
An NDEF URI record pointing at the public tracking page:

    https://track.maldiv.mv/t/<token>

A plain tap with any phone opens the buyer's tracking page. No app needed for
the buyer. Couriers use an app that reads the same tag and posts a scan event.

Security note — read this
-------------------------
The tag's hardware UID (NTAG UID) is *not* secret and *not* trustworthy:
"magic" NTAG clones let an attacker copy or set the UID. So:

  * The UID is stored for reference only. It is never used for authentication.
  * Trust comes from the courier's authenticated device key, not the tag.
  * The token is the secret. 20 random bytes = 160 bits, unguessable.
  * Anyone who physically reads a tag can open that package's page. That is
    acceptable (it is the buyer's own parcel) but it means the page must carry
    no PII beyond what the buyer already knows.
"""

from __future__ import annotations

import base64
import secrets

TOKEN_BYTES = 20          # 160 bits
PUBLIC_BASE = "https://track.maldiv.mv"


def new_token() -> str:
    """Unguessable, URL-safe tracking token (32 chars, no padding)."""
    return base64.b32encode(secrets.token_bytes(TOKEN_BYTES)).decode().rstrip("=").lower()


def tracking_url(token: str, base: str = PUBLIC_BASE) -> str:
    return f"{base.rstrip('/')}/t/{token}"


def ndef_uri_payload(token: str, base: str = PUBLIC_BASE) -> bytes:
    """Raw NDEF URI record payload (record type 'U', no prefix compression).

    Layout: [type-length-and-flags][payload-length][record-type='U'][uri bytes]
    This is the byte string you write with nfcpy / NFC Tools / your own writer.
    """
    uri = tracking_url(token, base).encode("utf-8")
    if len(uri) > 255:
        raise ValueError("URI too long for a single short NDEF record")
    return bytes([
        0xD1,          # MB=1, ME=1, CF=0, SR=1, IL=0, TNF=0x01 (well-known)
        0x01,          # type length = 1
        len(uri),      # payload length
        0x55,          # 'U' — URI record
    ]) + uri


def label_code(token: str) -> str:
    """Short human-readable fallback printed under the QR/tag."""
    return "MD-" + token[:6].upper()


def validate_token(token: str) -> bool:
    """Structural check before hitting the database."""
    if not isinstance(token, str) or len(token) != 32:
        return False
    try:
        base64.b32decode(token.upper() + "=" * ((8 - len(token) % 8) % 8))
    except Exception:
        return False
    return token.islower() or token.isupper()


if __name__ == "__main__":
    t = new_token()
    print("token      :", t)
    print("url        :", tracking_url(t))
    print("label      :", label_code(t))
    print("ndef bytes :", ndef_uri_payload(t).hex())
    print("ndef length:", len(ndef_uri_payload(t)), "bytes (fits NTAG213, 144B)")
