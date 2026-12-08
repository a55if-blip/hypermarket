# Maldives online businesses — public-source pass

Date: 2026-12-07 · Method: web search (no Firecrawl MCP configured in this session;
`websearch` used instead). Public, indexable sources only. No contact harvesting.

## Verified this pass (search-result evidence)

| Business | URL | What it is |
|---|---|---|
| Dhivo | https://dhivo.mv | Unified Maldives marketplace aggregating island sellers; already a wired scraper source |
| AtollBuy | https://atollbuy.com/stores | Buy/sell marketplace with per-seller storefronts |
| Atoll Mart | https://atollmart.com/shops | Shop directory across the Maldives |
| eTukuri | https://play.google.com/store/apps/details?id=com.etukurimobileapp | E-commerce platform of Maldives Post |
| XMall | https://marketplace.staging.xpay.mv | Marketplace by XPay (xmall.mv, MVR checkout, multi-seller) |
| Global Ducan | https://edition.mv/business/50885 | India-origin marketplace now open to Maldives |

## Named in repo docs, not re-verified this pass

From `BUILD.md` / `maldives-scraper/README.md`: ibay (ibay.com.mv), koodaa,
online.mv (needs Playwright), fihaara (also seen as a seller in aggregator data;
its marketplace domain was not confirmed by this pass), dhivo.mv.

## Low-confidence / directory-level mentions

- MaldivesMall — single blog claim of 45% online-retail share; treat as unverified.
- Tradly (storefront SaaS in Maldives) and a Bank of Maldives e-commerce ranking PDF
  exist, but are directories, not sellers.

## Google Places

- No `GOOGLE_MAPS_API_KEY` / `GOOGLE_PLACES_API_KEY` / `PLACES_API_KEY` is set in this
  environment.
- Scraping Google Maps/Places HTML is against Google's terms; the compliant route is
  the official Places API (Text Search billed per request, ~$32/1,000 Text Search Pro
  requests as of the 2026 pricing pages). Provide a key and this can be wired as a
  source with the API, not a scraper.
- Local uncensored runtime is present (`~/uncensored.py`, `~/lu-leader-up.sh`) but an
  LLM is not what collects Places data. If useful, a local model can normalize or
  classify records *after* they are lawfully obtained; that is a separate step.

## 0-cost path (kernel + local GPU + container)

- **Data**: OpenStreetMap via the free Overpass API, ODbL-licensed
  (https://openstreetmap.org/copyright). Nominatim is free under its usage
  policy (https://operations.osmfoundation.org/policies/nominatim); Overpass is
  read-only and fair-use. No Google Places spend.
- **Normalize/classify**: local uncensored chain (`~/uncensored.py`) on the
  machine's GPU (LM Studio/Metal) at zero API cost. Verified: one classification
  returned `electronics`. The LU engine was down, LM Studio was up.
- **Transport**: Zero Wazan kernel JSONL/SSE broker
  (`zero-wazan-kernel/stream_server.py`), topic `maldives.online_businesses.osm`
  registered in `CONTAINER_TOPIC_REGISTRY`; `osm_pass.py --emit` writes events.
- **Container**: `research/maldives-online-businesses/Dockerfile` (same
  `python:3.13-slim` base as the broker image); not built yet because that base
  image is not present locally and pulling it needs network + time.
- **Live Overpass run**: attempted twice (overpass-api.de timeout,
  kumi.systems 502/non-JSON). Public server availability blocked it; the
  offline/fixture path and the kernel sink are verified. Retry later.

## Next

- Re-check robots.txt per source before adding any new scraper source.
- Confirm domains for fihaara and MaldivesMall before listing them.
- Retry the live Overpass pass when the public servers are healthy.
