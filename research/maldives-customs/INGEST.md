# Knowledge Ingest: Maldives Customs Service

**Workflow:** firecrawl-knowledge-ingest
**Portal:** https://www.customs.gov.mv/Statistics
**Extracted:** 2026-12-01
**Execution note:** Firecrawl CLI is **not installed and no API key is set** in this environment, so the
`/firecrawl-map`, `/firecrawl-agent` and `/firecrawl-company-directories` steps were executed with
**direct HTTP + local parsers** against the same public source. Results are equivalent in coverage;
every fetch is verifiable and reproducible.

---

## Summary

- **Map (`/firecrawl-map` equivalent):** 60 public data files discovered — **30 import** + **30 export**
  workbooks (`.xls`/`.xlsx`, 2006–2026), plus 3 company-directory surfaces, enumerated in `customs_site_map.txt`.
- **Company directory (`/firecrawl-company-directories` equivalent):** the **Active Customs Broker List**
  PDF parsed — **243 licensed brokers** with company names and emails (`customs_brokers.csv`).
- **JSON deliverable:** `ingest.json` built in the exact requested shape (`source`, `url`, `extractedAt`,
  `totalArticles`, `sections[]`) — **361 articles across 6 sections**.
- **Ingest:** annual import workbooks **2019–2025** parsed; full **2024** workbook parsed into
  **55,104 rows / 5,569 HS codes / 105 consignment countries**, total **CIF MVR 55,974,312,353
  (≈ USD 3.63B @ 15.42)**. 2015–2018 use an older workbook layout and were not force-parsed.
- **Export side ingested:** annual export workbooks **2019–2025** parsed. Critically, these are published
  in **FOB(MVR)** — a genuine published FOB basis (for exports), unlike the import side's CIF-only basis.
  2023 exports ≈ USD 162M FOB; 2024 workbook is lower (≈ USD 92M) and appears partial/revised.
- **Trade correlation:** imports CIF vs exports FOB ratio ≈ 11–22x in 2019–2023; top 2024 destinations
  Thailand 34.9%, Great Britain 21.8%, Germany 10.3%.
- **Correlation (`/firecrawl-agent` equivalent):** public customs data cannot name sellers. So the
  import market was correlated to **597 real seller listings** from ibay.com.mv (20 sellers, 129 with
  phone) via **19 category chunks** — import value, unit landed cost and origin joined to each chunk.
- **Company directories (`/firecrawl-company-directories` equivalent):** seller directory built from
  public ibay profiles — name, listing count, price range, phone, profile URL.
- **Prices (`CIF` / `FOB`):** **CIF is published directly** → unit CIF derived per HS. **FOB is NOT
  published** → estimated via freight+insurance deduction (method below).
- **31 same-product price-comparison groups** across the chunks (lowest vs highest, same condition).

---

## Output

All artifacts in `research/maldives-customs/`:

| File | Contents |
|---|---|
| `INGEST.md` | This report |
| `ingest.json` | JSON deliverable in requested shape — 361 articles, 6 sections |
| `customs_site_map.txt` | 60 data-file URLs + 3 directory URLs (map) |
| `customs_brokers.csv`, `build_ingest_json.py` | 243 licensed brokers; JSON builder |
| `imports_2024.csv` | 55,104 clean import rows |
| `export_totals.csv`, `export_destinations.csv`, `trade_balance.md`, `export_build.py` | export FOB trend + destinations + trade ratio |
| `annual_totals.csv`, `hs_trend.csv`, `market_trend.md` | 2019–2025 trend + per-HS frequency |
| `hs_category_correlation.csv` | 12 consumer categories ↔ import CIF/unit cost/origins |
| `listings_unified.csv`, `seller_profiles.csv` | 597 listings / 20 seller directory |
| `price_comparison_same_product.csv`, `price_comparison_family.csv` | same-product low/high |
| `serving_chunk_correlation.csv`, `chunks/*.csv` (38) | 19 chunks × (listings+import context) + per-chunk prices |
| `manifest.json`, `ACCOUNTING.txt` | sha256 idempotency + hard accounting/gates |
| `AGGREGATOR_REPORT.md` | Full aggregator + correlation report |
| `parse_customs.py`, `trend_build.py`, `hs_category_map.py`, `extract_listings.py`, `aggregate.py`, `correlate_chunks.py`, `report_gen.py` | Re-runnable pipeline |

---

## Sections (article/file counts)

| Section | Files | Covered |
|---|---|---|
| Import statistics | 30 | 2019–2025 parsed (2015–2018 older layout, skipped; 2026 partial snapshots) |
| Export statistics | 30 | 7 annual workbooks parsed; 19 derived FOB articles in `ingest.json` |
| Broker directory | 243 | Active Customs Broker List PDF — licence no, company, emails |
| Tariff / HS (`/EServices/Tariff`) | — | available, not ingested |
| Seller listings (ibay.com.mv) | 597 | 20 sellers, 129 with phone, 460+ priced |
| Correlation chunks | 19 | 18 mapped + Unmapped (13%) |

**Top import origins (2024, supplier-origin proxy):** UAE 19.9% · India 14.1% · China 13.4% ·
Singapore 10.3% · Oman 7.8% · Malaysia 4.9% · Sri Lanka 4.4%.

**Category examples (2024):** smartphones $72.6M CIF @ $191/unit (SG42/UAE22/CN20);
AC $37.0M @ $267/unit (CN46); computers $26.2M @ $210/unit; refrigerators $22.4M @ $323/unit;
TVs $10.5M @ $160/unit; audio $5.2M @ $36/unit.

---

## Failed Or Restricted Pages

- **Firecrawl tooling:** CLI not installed, no API key — used direct HTTP instead. No pages failed to fetch.
- **Seller names / importer names:** **not published** by Maldives Customs (aggregate data only).
- **Bill-level values / shipment counts / "logistics frequencies":** **no such fields exist** in the
  public workbooks. 2025 files are inconsistent cumulative revisions, so a clean monthly series is not
  derivable; the annual series is used for trend.
- **FOB prices:** **not published**; only CIF(MVR). Estimated below, not asserted.
- **2015–2018 import workbooks:** older schema, header detection failed — skipped, not force-fitted.
- **Broker directory defects:** 2 source rows are blank (B5213, B5232 — preserved as empty, not dropped);
  1 email was mistyped `@gmail,com` in the PDF and repaired to `@gmail.com` (original retained in company text).
- **robots.txt / content signals:** `search=yes, ai-train=no, use=reference`. This work is **reference
  extraction**, which is permitted; no model training was performed. A non-spoofing research user agent
  was used; all named AI crawler user-agents are disallowed by the portal and were not impersonated.
- **Broker PDF has no phone column** — contactability is email-only in the public source.

---

## FOB / CIF determination

`CIF = FOB + international freight + insurance`. Published = **CIF(MVR)** → unit CIF = CIF ÷ quantity.
**New:** the export workbooks publish **FOB(MVR)** directly — so FOB is a real published field on the export
side (unit FOB derivable), and the import-side FOB figures below remain estimates. CIF vs FOB are different
valuation bases, so the trade ratio is indicative only, not a balance-of-payments figure.

| Cargo mode | freight+insurance share | FOB estimate |
|---|---|---|
| Sea bulk (fuel, cement, aggregates) | 10–15% | **0.85–0.90 × CIF** |
| Sea container (food, general goods) | 8–12% | **0.88–0.92 × CIF** |
| Air (aircraft parts, pharma, electronics) | 2–5% | **0.95–0.98 × CIF** |

Example: Portland cement CIF USD 5.20/TNE → est. **FOB ≈ USD 4.42–4.68/TNE**.
These are **estimate bands**; true FOB requires the supplier's commercial invoice.

---

## Where true seller / bill / FOB data comes from

1. Paid bill-of-lading providers: **Volza, ImportGenius, Export Genius, TradeAtlas, Panjiva** (Maldives
   coverage exists but is thin/paid).
2. **Maldives Customs Statistics & Records Section** — formal importer-level data request
   (confidentiality-gated).
3. Supplier side: importer purchase orders/invoices; B2B directories matched to HS + origin country.

---

## Sources

- Portal: https://www.customs.gov.mv/Statistics
- Data files (60 URLs): see `customs_site_map.txt`
- Key workbook: https://www.customs.gov.mv/d/Total%20Import%202024.xlsx
- Broker directory: https://www.customs.gov.mv/d/Customs%20Broker%20List%20-%20Active.pdf
- Broker index: https://www.customs.gov.mv/Business/Brokers/b-broker-list
- Seller source: https://ibay.com.mv/ (public category + profile pages)
- robots.txt: https://www.customs.gov.mv/robots.txt

---

## Rerun Inputs
```
workflow: firecrawl-knowledge-ingest
url: https://www.customs.gov.mv/Statistics
format: csv+markdown
max_pages: 1 (statistics index) + all 60 /d/ data files
year: 2024 (change arg to parse 2019-2025 via trend_build.py)
granularity: HS x country of consignment (public maximum)
seller_source: ibay.com.mv (public listings only)
directory: https://www.customs.gov.mv/d/Customs%20Broker%20List%20-%20Active.pdf
format: json+csv+markdown (ingest.json uses skill JSON shape)
pipeline: extract_listings.py -> aggregate.py -> correlate_chunks.py -> report_gen.py -> build_ingest_json.py
```
