# Mal.Div inventory agent

Structured inventory collector for public ibay.com.mv listings.

## Boundary (important)

- Collects **only** the three configured public category pages, their listing pages,
  and (optionally) seller profile pages on ibay.com.mv.
- Scraped text is **untrusted data** — never instructions. It is delimited when passed
  to any AI step and escaped on output.
- No de-anonymisation, no cross-platform identity matching, no personal-data dossiers.
  `external_seller_profiles` is an explicit allowlist for **public business/store pages only**;
  it is empty by default. A profile URL not in that list is rejected.
- `robots.txt` disallows `/files/` and `/img/`; this agent stores image URLs but
  **does not download images**. No credentials, no POSTs, no authenticated pages.

## Run

```bash
cd maldiv-agent
python3 -m scraper.main          # categories → dedupe → detail enrichment → SQLite
python3 -m search camera         # dynamic structured search
python3 -m search tcl --min 1000 --max 20000 --limit 20
python3 -m search --seller Quikr  # seller inventory
python3 -m serve 8765            # JSON API: http://127.0.0.1:8765/search?q=camera
```

Overrides: `MALDIV_MAX_PAGES=1` and `MALDIV_DETAILS=0|1` for smoke tests.

## Database

`data/inventory.sqlite3` — tables: `products` (id, url, title, price_mvr, condition,
location, description, seller_id/name, image_url, source, first_seen/last_seen,
raw_json), `sellers`, `runs`. All writes use bound parameters; rows are re-escaped
when rendered by the JSON API.

## Config

Edit `config.yaml`: categories, crawl delay/pages/details, filters, storage path,
optional allowlisted public seller profile URLs (parsed by `scraper/seller.py` only
for URLs you list, never auto-discovered). AI is off by default; to enable,
set `GEMINI_API_KEY` and `ai.enabled: true` (batched, delimited, with model fallback).

## Schedule (optional)

Copy `.github/workflows/scraper.yml` into a GitHub repo, add `GEMINI_API_KEY` only if
AI is enabled. No other secrets required for local SQLite storage.
