"""
AtollBuy — storefront marketplace (atollbuy.com).
Method: HTML listing + schema.org Product JSON-LD on detail pages.
robots.txt: User-agent: * Allow: /  (disallows /api/, /go/, /buy/, /admin).
"""
from __future__ import annotations

import re
import sys
import time
import urllib.request
from datetime import datetime, timezone

from scraper.sources.dhivo import _jsonld_products, _normalise

BASE = "https://atollbuy.com"
LISTING = f"{BASE}/products"
UA = "Mozilla/5.0 (compatible; MaldivesPriceBot/1.0; +research)"
DELAY = 1.5


def _get(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def _product_links(html: str) -> list[str]:
    seen: list[str] = []
    for href in re.findall(r'href="(/products/[0-9a-fA-F\-]{16,})"', html):
        if href not in seen:
            seen.append(href)
    return seen


def fetch(max_pages: int = 5, delay: float = DELAY) -> list[dict]:
    results: list[dict] = []
    try:
        listing_html = _get(LISTING)
    except Exception as exc:                       # noqa: BLE001
        print(f"[atollbuy] listing failed: {exc}", file=sys.stderr)
        return results

    links = _product_links(listing_html)
    print(f"[atollbuy] {len(links)} product links on {LISTING}", file=sys.stderr)

    for i, path in enumerate(links[:max_pages]):
        time.sleep(delay)
        url = BASE + path
        try:
            html = _get(url)
        except Exception as exc:                   # noqa: BLE001
            print(f"[atollbuy] {path} failed: {exc}", file=sys.stderr)
            continue
        for prod in _jsonld_products(html):
            item = _normalise(prod, url)
            if item and item["name"]:
                item["source"] = "atollbuy"
                results.append(item)
        print(f"[atollbuy] {i+1}/{min(len(links), max_pages)} ok", file=sys.stderr)

    return results
