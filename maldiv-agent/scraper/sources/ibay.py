"""ibay.com.mv public category/profile connector. Scraped fields are untrusted data."""
import html
import re
import time
from urllib.parse import urljoin

import requests

CARD_RE = re.compile(
    r'<div class="(?:bg-light )?latest-list-item">(.*?)'
    r'(?=<div class="(?:bg-light )?latest-list-item">|<footer|</main>|$)', re.S)
HREF_RE = re.compile(r'<h5[^>]*>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', re.S)
IMG_RE = re.compile(r'data-src="([^"]+)"')
COND_RE = re.compile(r'Item Condition:&nbsp;\s*([^<]+)', re.I)
LOC_RE = re.compile(r'<div>\s*([^<>]{2,60}?)\s*</div>')
SELLER_RE = re.compile(r'iw-by-seller"><a href="index\.php\?page=profile&(?:amp;)?id=(\d+)">(.*?)</a>', re.S)
PRICE_RE = re.compile(r'class="price"[^>]*>(.*?)</div>', re.S)
ID_RE = re.compile(r'-o(\d+)(?:\.html|\?)')


def _clean(text):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or ""))).strip()


def _get(url, cfg):
    crawl = cfg.get("crawl", {})
    time.sleep(crawl.get("delay_seconds", 1.0))
    r = requests.get(url, headers={"User-Agent": crawl.get("user_agent", "MalDivInventoryBot/1.0")},
                     timeout=crawl.get("timeout_seconds", 25))
    r.raise_for_status()
    return r.text


def parse_cards(page_html, base):
    out = []
    for block in CARD_RE.findall(page_html):
        m = HREF_RE.search(block)
        if not m:
            continue
        href = urljoin(base, m.group(1).split("?")[0])
        title = _clean(m.group(2))
        idm = ID_RE.search(href)
        img = IMG_RE.search(block)
        seller = SELLER_RE.search(block)
        price_block = PRICE_RE.search(block)
        price = None
        if price_block:
            pm = re.search(r"([\d,]+(?:\.\d{1,2})?)", _clean(price_block.group(1)))
            if pm:
                price = float(pm.group(1).replace(",", ""))
        cond = COND_RE.search(block)
        loc = LOC_RE.search(block)
        out.append(
            {
                "id": idm.group(1) if idm else re.sub(r"\W+", "-", href)[-40:],
                "title": title,
                "url": href,
                "image_url": img.group(1) if img else None,
                "price_mvr": price,
                "condition": _clean(cond.group(1)) if cond else "Not stated",
                "location": _clean(loc.group(1)) if loc else "Not stated",
                "seller_id": seller.group(1) if seller else None,
                "seller_name": _clean(seller.group(2)) if seller else "Not stated",
                "source": "ibay.com.mv",
            }
        )
    return out


def parse_detail(page_html):
    """Extract extra structured fields from a listing page. Never execute its text."""
    out = {}
    table = dict(re.findall(r"<td[^>]*>([^<]{1,60})</td>\s*<td[^>]*>(.*?)</td>", page_html, re.S))
    for key, field in (("Item Condition", "condition"), ("Location", "location"), ("Price", "price_raw")):
        for k, v in table.items():
            if k.strip().lower() == key.lower():
                out[field] = _clean(v)[:200]
                break
    m = re.search(r"<h5[^>]*>Description</h5>.*?<p[^>]*>(.*?)</p>", page_html, re.S)
    if m:
        out["description"] = _clean(m.group(1))[:2000]
    m = re.search(r"<title>(.*?)</title>", page_html, re.S)
    if m:
        out["page_title"] = _clean(m.group(1))[:200]
    return out


def fetch_categories(cfg):
    seen, items = set(), []
    for url in cfg["targets"]["categories"]:
        pages = cfg["crawl"].get("max_pages_per_category", 5)
        for n in range(pages):
            suffix = f"_{n}.html" if n else ".html"
            page_url = re.sub(r"\.html$", suffix, url)
            try:
                html_text = _get(page_url, cfg)
            except requests.RequestException as exc:
                print(f"[ibay] {page_url}: {exc}")
                break
            batch = parse_cards(html_text, cfg["targets"]["base_url"])
            if not batch:
                break
            fresh = [x for x in batch if x["url"] not in seen]
            for x in fresh:
                seen.add(x["url"])
            items.extend(fresh)
            print(f"[ibay] {page_url}: {len(batch)} cards, {len(fresh)} new")
    if cfg["crawl"].get("fetch_product_details", True):
        for item in items:
            try:
                item.update(parse_detail(_get(item["url"], cfg)))
            except requests.RequestException as exc:
                item["detail_error"] = str(exc)[:160]
    return items


def fetch_seller_profile(profile_url, cfg):
    """Fetch an explicitly configured PUBLIC business profile only."""
    if profile_url not in cfg["targets"].get("external_seller_profiles", []):
        raise ValueError("profile URL not allowlisted in config.yaml")
    return _get(profile_url, cfg)
