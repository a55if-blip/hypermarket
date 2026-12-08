#!/usr/bin/env python3
"""Compose the aggregator + correlation deliverable from generated CSVs."""
import csv, os, statistics

ROOT='/Users/asifm/Documents/Craft Anything/ibay-com-mv/research/maldives-customs'

def rd(name):
    p=f'{ROOT}/{name}'
    return list(csv.DictReader(open(p))) if os.path.exists(p) else []

def tbl(rows, cols, limit=None, widths=None):
    if not rows: return '_(no rows)_\n'
    if limit: rows=rows[:limit]
    out=['| '+' | '.join(cols)+' |','|'+'---|'*len(cols)]
    for r in rows:
        cells=[]
        for c in cols:
            v=r.get(c,'')
            if widths and c in widths and len(str(v))>widths[c]:
                v=str(v)[:widths[c]-1]+'…'
            cells.append(str(v))
        out.append('| '+' | '.join(cells)+' |')
    return '\n'.join(out)+'\n'

def main():
    listings=rd('listings_unified.csv')
    sellers=rd('seller_profiles.csv')
    corr=rd('hs_category_correlation.csv')
    same=rd('price_comparison_same_product.csv')
    fam=rd('price_comparison_family.csv')
    withprice=[r for r in listings if r.get('price_mvr')]
    phones=len([r for r in listings if r.get('seller_contact')])
    L=[]
    L.append('# Mal.Div Aggregator — Customs Correlation + Seller Price Meta-Search\n')
    L.append(f'**Generated:** 2026-11-30 · **Source:** Maldives Customs Service (public) + ibay.com.mv public listings\n')
    L.append('## 0. Honest scope note\n')
    L.append('Maldives Customs publishes **aggregate** imports (HS × consignment country × CIF) — **no seller names, no bill-level rows, no shipment counts, no FOB**.')
    L.append('So "seller profiles from customs" is impossible; instead this report **correlates the import market** (value, unit landed cost, origin) **to real marketplace sellers** scraped from ibay, and runs a **same-product price comparison** across them.\n')
    L.append('## 1. Dataset at a glance\n')
    L.append(f'- Marketplace listings unified: **{len(listings)}** ({len(withprice)} with price) · distinct sellers: **{len({r["seller_name"] for r in listings})}** · with phone: **{phones}**')
    L.append(f'- Customs: annual imports 2019–2025 + 2024 category correlation\n')
    L.append('## 2. Import trend (annual CIF)\n')
    at=rd('annual_totals.csv')
    L.append(tbl(at, ['year','rows','distinct_hs','distinct_countries','total_cif_mvr','total_cif_usd']))
    L.append('\n## 3. Category correlation: imports ↔ marketplace categories (2024)\n')
    L.append(tbl(corr, ['category','hs','cif_2024_usd','dominant_unit','unit_cif_usd','top_origins'], widths={'top_origins':52}))
    L.append('\n## 3b. Chunked correlation: import context ↔ marketplace chunk (data-throughput-accelerator)\n')
    L.append('Each chunk = one category; import economics joined to its scraped listings + price spread. 19 chunks, Unmapped 13%.\n')
    serv=rd('serving_chunk_correlation.csv')
    L.append(tbl(serv, ['chunk','hs_prefix','import_cif_usd_2024','import_unit_cif_usd','listings','priced','sellers','price_min','price_max','price_groups','top_spread_pct'], widths={'hs_prefix':22,'top_spread_pct':6}))
    L.append('\nPer-chunk files: `chunks/<Category>.csv` (listings + import context) and `chunks/<Category>_prices.csv` (same-product low/high).\n')
    L.append('\n## 4. Seller profiles (scraped marketplace sellers)\n')
    L.append(tbl(sellers, ['seller','listings','priced','price_min','price_max','price_median','phone','profile_url','categories'], widths={'profile_url':38,'categories':22}))
    L.append('\n## 5. Price comparison — SAME product, SAME condition (lowest vs highest)\n')
    L.append('Tier-1 exact normalized-title match. `spread_pct` = (max−min)/min.\n')
    L.append(tbl(same, ['sample_title','condition','n_offers','min_mvr','max_mvr','median_mvr','spread_pct','sellers(contact)'], widths={'sample_title':40,'sellers(contact)':44}))
    L.append('\n## 6. Price comparison — product FAMILY (heuristic, verify manually)\n')
    L.append('Tier-2 shared brand + core spec. Broader; catches same model across different listing wording.\n')
    fam_sorted=sorted(fam, key=lambda r: float(r['spread_pct'] or 0), reverse=True)
    L.append(tbl(fam_sorted, ['match_key','condition','n_offers','min_mvr','max_mvr','median_mvr','spread_pct','sellers(contact)'], widths={'match_key':30,'sellers(contact)':40}))
    L.append('\n## 7. Method & limits\n')
    L.append('- **Matching:** phone/price/marketing tokens stripped; T1 = identical token string; T2 = shared brand+spec tokens. Condition bucket must match. Heuristic — spot-check before acting.')
    L.append('- **Contacts:** phone numbers parsed from public listing titles/descriptions; profile URLs from ibay public seller pages.')
    L.append('- **Not obtainable:** named importer/supplier, per-bill values, shipment frequency, true FOB (see INGEST.md §0/§5).')
    L.append('- **Junk prices:** some listings are MVR 1 placeholders; price stats exclude price<=0 only.\n')
    L.append('## 8. Files\n')
    for f in ['market_trend.md','hs_category_correlation.csv','seller_profiles.csv','price_comparison_same_product.csv','price_comparison_family.csv','listings_unified.csv','annual_totals.csv','hs_trend.csv']:
        L.append(f'- `research/maldives-customs/{f}`')
    open(f'{ROOT}/AGGREGATOR_REPORT.md','w').write('\n'.join(L)+'\n')
    print('wrote AGGREGATOR_REPORT.md')
    print(f'listings={len(listings)} sellers={len(sellers)} same_product_groups={len(same)} family_groups={len(fam)}')

if __name__=='__main__': main()
