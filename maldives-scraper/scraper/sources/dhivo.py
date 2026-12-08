"""
Dhivo — multi-seller marketplace (dhivo.mv).
Method: HTML listing pages + schema.org Product JSON-LD on detail pages.
robots.txt: User-agent: * Allow: / (disallows /api/ only).
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone

BASE = "https://dhivo.mv"
LISTING = f"{BASE}/"          # only the homepage server-renders product links
UA = "Mozilla/5.0 (compatible; MaldivesPriceBot/1.0; +research)"
DELAY = 1.5


def _get(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def _jsonld_products(html: str) -> list[dict]:
    """Pull schema.org Product nodes out of JSON-LD blocks."""
    out = []
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>',
                         html, re.S | re.I):
        try:
            data = json.loads(m.group(1))
        except (json.JSONDecodeError, ValueError):
            continue                      # malformed block: skip, never trust
        nodes = data.get("@graph", [data]) if isinstance(data, dict) else [data]
        for n in nodes:
            if isinstance(n, dict) and n.get("@type") == "Product":
                out.append(n)
    return out


def _normalise(p: dict, page_url: str) -> dict | None:
    offers = p.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    price = offers.get("price")
    seller = offers.get("seller") or {}
    return {
        "name": p.get("name") or "",
        "url": offers.get("url") or p.get("url") or page_url,
        "price_mvr": float(price) if price not in (None, "") else None,
        "currency": offers.get("priceCurrency", "MVR"),
        "in_stock": "InStock" in str(offers.get("availability", "")),
        "brand": (p.get("brand") or {}).get("name") if isinstance(p.get("brand"), dict)
                 else p.get("brand"),
        "seller": seller.get("name") if isinstance(seller, dict) else None,
        "category": None,
        "source": "dhivo",
        "date_found": datetime.now(timezone.utc).date().isoformat(),
    }


CHALLENGE_MARKERS = ("Quick check", "Attention Required", "Just a moment",
                     "Checking your browser", "cf-browser-verification")


def is_challenge(html: str) -> bool:
    """True when the site served a bot-check instead of content.

    Fail loudly: returning 0 items silently would look like 'the site has no
    products', which is a different and wrong conclusion.
    """
    return any(m in html for m in CHALLENGE_MARKERS)


def _product_links(html: str) -> list[str]:
    """Server-rendered product links: /products/<slug>-<id>"""
    seen = []
    for href in re.findall(r'href="(/products/[^"?#]+)"', html):
        if href not in seen:
            seen.append(href)
    return seen


def fetch(max_pages: int = 5, delay: float = DELAY) -> list[dict]:
    """
    Collect: walk category listing pages for product links, then pull
    JSON-LD from each detail page. Returns the standard item schema.
    """
    results: list[dict] = []
    try:
        listing_html = _get(LISTING)
    except Exception as exc:                       # noqa: BLE001
        print(f"[dhivo] listing failed: {exc}")
        return results

    if is_challenge(listing_html):
        print("[dhivo] BLOCKED: bot-check page served instead of listings. "
              "Back off (raise crawl.delay_seconds) and retry later.", file=sys.stderr)
        return results

    links = _product_links(listing_html)
    print(f"[dhivo] {len(links)} product links on {LISTING}", file=sys.stderr)
    if not links:
        print("[dhivo] 0 links on a page that is not a challenge — "
              "layout may have changed; check selectors.", file=sys.stderr)

    for i, path in enumerate(links[:max_pages]):
        time.sleep(delay)                          # polite crawl
        url = BASE + path
        try:
            html = _get(url)
        except Exception as exc:                   # noqa: BLE001
            print(f"[dhivo] {path} failed: {exc}", file=sys.stderr)
            continue
        for prod in _jsonld_products(html):
            item = _normalise(prod, url)
            if item and item["name"]:
                results.append(item)
        print(f"[dhivo] {i+1}/{min(len(links), max_pages)} ok", file=sys.stderr)

    return results
