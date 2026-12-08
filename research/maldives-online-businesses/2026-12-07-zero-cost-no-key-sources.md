# Zero-cost, no-key sources for Maldives business/place data

Date: 2026-12-07 · Method: web research via search (Firecrawl/Exa MCP not configured
in this session). Sources are linked inline; confidence is labeled per claim.

## Executive summary

You do not need a Google Places key. The keyless, zero-cost options are
OpenStreetMap services (Overpass for POIs, Nominatim/Photon for geocoding) and
bulk open datasets (Overture Maps Places; OSM planet extracts). Google Maps
scraping is not a route: Google's Maps Platform terms prohibit extracting Maps
content (§3.2.3), and the consumer terms restrict bulk downloads
(high confidence, multiple sources). Foursquare OS Places is free but is no
longer keyless: since October it needs a Places Portal token.

## 1. OpenStreetMap services — keyless and free

- **Overpass API** (POI/map-data queries): no key. Fair-use policy, roughly
  ~10,000 queries and 1 GB/day for one-off work, a fraction of that for regular
  jobs; a descriptive User-Agent is expected. (hyperresearch.ai guide; OSM wiki)
- **Nominatim** (geocoding): no key, public server max **1 request/second**, no
  bulk geocoding, identify your app with User-Agent/Referer, cache results.
  (operations.osmfoundation.org policy; publicapis.io)
- **Photon** (komoot, autocomplete-style search): no key, fair use; self-hostable.
  (free-web-services.com comparison)
- License: ODbL for OSM data; attribution "© OpenStreetMap contributors".
  (openstreetmap.org/copyright)

Maldives-specific caveat: OSM POI density on outer islands is uneven
(inference from OSM being volunteer-built; not measured here). Treat missing
records as *unknown*, never as "does not exist".

## 2. Overture Maps Places — bulk, keyless download

- Free public dataset of tens of millions of POIs, distributed as GeoParquet
  (AWS S3 / STAC catalog + CLI). No API key for the public release.
  (docs.overturemaps.org)
- Licenses: Places mostly **CDLA-Permissive-2.0**; Foursquare-sourced records
  Apache-2.0; AllThePlaces CC0. Attribution: "Overture Maps Foundation,
  overturemaps.org". (Overture docs; oslew.com; overturemapsapi.com)
- Practical route: filter the Places theme to the Maldives bounding box with
  DuckDB/GeoParquet (free, local). Joining Places to OSM is permitted, but a
  derivative database may then carry ODbL. (Overture docs)

## 3. Sources that are free but NOT keyless

- **Foursquare OS Places**: Apache-2.0, 100M+ POIs, monthly; since October it is
  served through a Places portal with an access token (also Snowflake /
  Hugging Face gated). Free, but requires an account token. (foursquare blog;
  ClickHouse docs)
- **Google Places API**: paid, needs a key and billing; the sanctioned route if
  Google data is required. (developers.google.com/maps)

## 4. What is not allowed

- Scraping Google Maps HTML is prohibited by Google's terms (§3.2.3: don't
  export, extract or scrape Maps content). Caching is also restricted except
  place IDs and up to 30 days of coordinates. (bizcollect.dev; thunderbit;
  lead-sniper)
- This is a contractual restriction; I am not giving legal advice and Maldives
  counsel should review before commercial use.

## Recommended zero-cost pipeline

1. **POIs**: `research/maldives-online-businesses/osm_pass.py` (already built,
   keyless Overpass) for Maldives shops/marketplaces with a website.
2. **Geocoding**: Nominatim at ≤1 req/s for any address lacking coordinates.
3. **Bulk enrichment**: Overture Places Parquet filtered to Maldives with
   DuckDB when local disk allows.
4. **Business web presence**: the existing public Maldivian marketplace
   scraper (dhivo, atollbuy, …) plus web search.
5. **Normalize/classify**: local uncensored model (`~/uncensored.py`), zero API
   cost.

## Sources

- https://hyperresearch.ai/guides/openstreetmap-api
- https://operations.osmfoundation.org/policies/nominatim
- https://publicapis.io/open-street-map-api
- https://openstreetmap.org/copyright
- https://docs.overturemaps.org/guides/places
- https://www.oslew.com/learn/overture-maps-vs-openstreetmap
- https://foursquare.com/resources/blog/data/evolving-fsq-open-source-places
- https://bizcollect.dev/blog/google-places-api-terms
- https://thunderbit.com/blog/is-scraping-google-maps-legal

## Methodology

Sub-questions: (1) keyless POI/geocode APIs, (2) bulk open POI datasets and
licenses, (3) free-but-gated sources, (4) legality of Google scraping. Searched
4 queries, read result excerpts; no live source was fetched in full, so
pricing/policy details carry medium confidence and should be re-checked on the
official pages before commercial use.
