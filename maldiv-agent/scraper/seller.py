"""Optional public ibay seller-profile enrichment (no cross-platform identity matching)."""
import html
import re
from urllib.parse import urlparse, parse_qs

from scraper.sources import ibay


def parse_profile(page_html):
    def one(pattern, default=None):
        m = re.search(pattern, page_html, re.S | re.I)
        return html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()[:200] if m else default

    return {
        "seller_name": one(r"<title>[^<]*?\|\s*([^'<]+?)(?:'s)?\s*Profile", None),
        "positive_feedback": one(r"(\d+)%\s*positive feedback"),
        "rating_count": one(r"(\d+)\s*rating\(s\)"),
    }


def seller_id_from_url(url):
    q = parse_qs(urlparse(url).query)
    return q.get("id", [None])[0]


def enrich_sellers(cfg, con, limit=25):
    """Read explicitly allowlisted public business profile URLs only."""
    allowed = set(cfg["targets"].get("external_seller_profiles", []))
    if not allowed:
        return 0
    done = 0
    for url in list(allowed)[:limit]:
        try:
            data = parse_profile(ibay.fetch_seller_profile(url, cfg))
        except Exception:
            continue
        sid = seller_id_from_url(url)
        if not sid or not data.get("seller_name"):
            continue
        con.execute(
            "UPDATE sellers SET name=?, profile_url=?, last_seen=date('now') "
            "WHERE seller_id=?",
            (data["seller_name"], url, sid))
        done += 1
    con.commit()
    return done
