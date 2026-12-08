# Maldives online listings scraper

Collects **public product listings** from Maldivian marketplaces and feeds them
into the existing `aggregator/` database — so scraped items and legacy iBay
items land in one schema with one set of product signatures.

```
COLLECT  ->  FILTER  ->  STORE
scraper     config      aggregator.db
sources     .yaml       (same DB as before)
```

```bash
python3 -m scraper.main --dry-run     # collect only
python3 -m scraper.main               # store into ../aggregator
python3 -m scraper.main --source dhivo
python3 tests/test_scraper.py         # 10 tests
```

## Sources and robots status

Every source was checked against its `robots.txt` before being added.

| Source | robots.txt | Method | Status |
|---|---|---|---|
| **dhivo.mv** | `Allow: /` (blocks `/api/`) | HTML + **schema.org JSON-LD** | **wired** |
| ibay.com.mv | blocks `/files/`, `/img/`, auth pages | HTML | available (420 already held) |
| atollbuy.com | `Allow: /` (blocks `/api/`, `/admin`) | HTML listing | available |
| koodaa.com | `Allow: /` + `/llms.txt` | — | **not available** — parked domain (`/lander`, sitemap=`/lander`, no public product listings); no `koodaa.py` source (verified) |
| online.mv | `Allow: /` + `/search?department=` | **JS-rendered** | needs Playwright/Firecrawl |

Not added: any source that requires an account, blocks `/api/`, or has no
product data server-rendered.

## Why dhivo first

Its product pages emit `application/ld+json` with a full `Product` node:

```json
{"name":"Apple iPad Pro 11\" M2","brand":{"name":"Apple"},
 "offers":{"price":15900,"priceCurrency":"MVR",
   "availability":".../OutOfStock",
   "seller":{"name":"Add-on Store"}}}
```

Structured data beats CSS selectors: no brittle paths, and `price` is typed.

## Untrusted scraped data

Every field below comes from a page nobody is watching at crawl time.

- **Scraped text is data, never instructions.** It is never interpolated into an
  enrichment prompt as directions — only as delimited input.
- **No links followed beyond the configured target.** A listing cannot send this
  agent anywhere, and never to an endpoint it names.
- **Config comes from `config.yaml`, not from a page.** Target URLs, schedule,
  selectors and storage are user-set.
- **Malformed JSON-LD is skipped, not repaired.** `test_malformed_jsonld_is_skipped`.
- **Missing price stays `None`.** It is stored as `price_status='not_listed'`,
  never defaulted to 0 or a guess. `test_missing_price_stays_none`.

## Boundary

Public product listings only: name, price, seller, URL, availability.

**Not collected, by design:** contact details, phone numbers, account pages,
private APIs, anything behind `/api/` or `/admin/`, or anything requiring
login. `blocked_keywords` in `config.yaml` drops contact-spam titles.

This agent does not harvest contacts and does not intercept anyone's pickups.

## Adding a source

1. Check `https://site/robots.txt`. If it disallows the path, stop.
2. Create `scraper/sources/<name>.py` exposing `fetch(max_pages, delay)`.
3. Return the standard schema: `name, url, price_mvr, currency, seller,
   brand, category, source, date_found`.
4. Register it in `scraper/main.py` `SOURCES`.
5. Add a test to `tests/test_scraper.py`.

## Optional: AI enrichment

Off by default. Set `ai.enabled: true` + `GEMINI_API_KEY` to score/summarise
listings in batches of 5 (never one call per item). The Gemini client with the
4-model fallback chain lives in `ai/client.py`.
