# Mal.Div Aggregator — Customs Correlation + Seller Price Meta-Search

**Generated:** 2026-11-30 · **Source:** Maldives Customs Service (public) + ibay.com.mv public listings

## 0. Honest scope note

Maldives Customs publishes **aggregate** imports (HS × consignment country × CIF) — **no seller names, no bill-level rows, no shipment counts, no FOB**.
So "seller profiles from customs" is impossible; instead this report **correlates the import market** (value, unit landed cost, origin) **to real marketplace sellers** scraped from ibay, and runs a **same-product price comparison** across them.

## 1. Dataset at a glance

- Marketplace listings unified: **597** (549 with price) · distinct sellers: **20** · with phone: **129**
- Customs: annual imports 2019–2025 + 2024 category correlation

## 2. Import trend (annual CIF)

| year | rows | distinct_hs | distinct_countries | total_cif_mvr | total_cif_usd |
|---|---|---|---|---|---|
| 2019 | 54349 | 5278 | 126 | 44419161239 | 2880620054 |
| 2020 | 50341 | 5394 | 124 | 28270583757 | 1833371190 |
| 2021 | 54726 | 5423 | 136 | 39562410636 | 2565655683 |
| 2022 | 55853 | 5578 | 130 | 53664041155 | 3480158311 |
| 2023 | 56200 | 5528 | 109 | 53683819754 | 3481440970 |
| 2024 | 55104 | 5569 | 105 | 55974312353 | 3629981346 |
| 2025 | 36326 | 5029 | 99 | 18625553275 | 1207882832 |


## 3. Category correlation: imports ↔ marketplace categories (2024)

| category | hs | cif_2024_usd | dominant_unit | unit_cif_usd | top_origins |
|---|---|---|---|---|---|
| Tech/Phones (smartphones) | 8517 | 72614390 | NMB | 190.9 | SINGAPORE(42%); UNITED ARAB EMIRATES(22%); CHINA(20… |
| Home/Furniture | 9403 | 37745557 | NMB | 11.27 | CHINA(47%); INDONESIA(12%); SINGAPORE(9%) |
| Home/AC units | 8415 | 37012257 | NMB | 266.76 | CHINA(46%); SINGAPORE(24%); INDIA(9%) |
| Style/Apparel (knit/woven) | 61+62 | 35321533 | NMB | 2.11 | INDIA(18%); THAILAND(16%); CHINA(14%) |
| Tech/Computers & laptops | 8471 | 26249976 | NMB | 209.76 | UNITED ARAB EMIRATES(22%); UNITED STATES(22%); SING… |
| Home/Refrigerators | 8418 | 22358724 | NMB | 323.14 | CHINA(29%); SRI LANKA(17%); SINGAPORE(14%) |
| Home/Small appliances | 8509+8516 | 11013095 | NMB | 22.84 | CHINA(30%); UNITED ARAB EMIRATES(19%); SINGAPORE(17… |
| Tech/TVs & monitors | 8528 | 10475300 | NMB | 160.23 | CHINA(36%); UNITED ARAB EMIRATES(16%); SINGAPORE(15… |
| Tech/Cameras | 8525+9006 | 6146024 | NMB | 139.73 | CHINA(30%); SINGAPORE(17%); UNITED ARAB EMIRATES(17… |
| Home/Washing machines | 8450 | 6040874 | NMB | 150.27 | CHINA(48%); SINGAPORE(13%); UNITED ARAB EMIRATES(12… |
| Tech/Audio (speakers, headphones) | 8518 | 5246710 | NMB | 35.95 | CHINA(36%); UNITED ARAB EMIRATES(26%); SINGAPORE(9%) |
| Style/Footwear | 6403+6404 | 3087801 | NPR | 12.02 | CHINA(20%); UNITED ARAB EMIRATES(18%); MALAYSIA(11%) |


## 3b. Chunked correlation: import context ↔ marketplace chunk (data-throughput-accelerator)

Each chunk = one category; import economics joined to its scraped listings + price spread. 19 chunks, Unmapped 13%.

| chunk | hs_prefix | import_cif_usd_2024 | import_unit_cif_usd | listings | priced | sellers | price_min | price_max | price_groups | top_spread_pct |
|---|---|---|---|---|---|---|---|---|---|---|
| Tech/Phones | 8517 | 72614390 | 190.9 | 102 | 102 | 11 | 75 | 39999 | 3 | 36.9 |
| Gifts/Jewellery | 7113+7117+9101+9102+9… | 6567572 | 1.22 | 83 | 83 | 3 | 35 | 2990 | 10 | 354.5 |
| Unmapped |  | 0 |  | 77 | 68 | 8 | 1 | 480000 | 0 |  |
| Tech/Audio | 8518 | 5246710 | 35.95 | 68 | 68 | 7 | 11 | 22500 | 8 | 1000.4 |
| Home/Furniture | 9403 | 37745557 | 11.27 | 54 | 54 | 1 | 150 | 15000 | 0 |  |
| Home/SmallAppliances | 8509+8516 | 11013095 | 22.84 | 47 | 45 | 5 | 60 | 7500 | 7 | 48.0 |
| Tech/Cameras | 8525+9006 | 6146024 | 139.73 | 45 | 45 | 5 | 790 | 68999 | 3 | 204.9 |
| Auto/Accessories | 8708+8709+8512+4011+3… | 25101818 | 0.25 | 26 | 0 | 1 |  |  | 0 |  |
| Home/Hardware | 7318+7326+8302+3925+3… | 57376613 | 0.3 | 23 | 22 | 1 | 70 | 3200 | 0 |  |
| Tech/TVs | 8528 | 10475300 | 160.23 | 15 | 14 | 5 | 200 | 39999 | 0 |  |
| Sports/Fishing | 9506+9507 | 2897922 | 0.55 | 11 | 6 | 1 | 1 | 200000 | 0 |  |
| Tech/Computers | 8471 | 26249976 | 209.76 | 9 | 8 | 3 | 375 | 11999 | 0 |  |
| Personal Care | 3304+3305+3307+8510+9… | 26739855 | 7.96 | 8 | 8 | 1 | 195 | 995 | 0 |  |
| Home/AC | 8415 | 37012257 | 266.76 | 6 | 5 | 1 | 5690 | 9990 | 0 |  |
| Home/Refrigerators | 8418 | 22358724 | 323.14 | 6 | 5 | 2 | 4950 | 11750 | 0 |  |
| Kitchenware | 6912+7323+8215+3924+9… | 16768603 | 0.44 | 6 | 5 | 2 | 20 | 3000 | 0 |  |
| Style/Footwear | 6403+6404 | 3087801 | 12.02 | 5 | 5 | 1 | 290 | 890 | 0 |  |
| Toys/Play | 9503+9505+9506 | 14584396 | 1.06 | 3 | 3 | 1 | 350 | 790 | 0 |  |
| Home/Washing | 8450 | 6040874 | 150.27 | 3 | 3 | 1 | 495 | 950 | 0 |  |


Per-chunk files: `chunks/<Category>.csv` (listings + import context) and `chunks/<Category>_prices.csv` (same-product low/high).


## 4. Seller profiles (scraped marketplace sellers)

| seller | listings | priced | price_min | price_max | price_median | phone | profile_url | categories |
|---|---|---|---|---|---|---|---|---|
| Not stated | 381 | 336 | 1.0 | 480000.0 | 909.5 | 7897586 |  | collect,home,play,sty… |
| iMtech_7776828 | 53 | 53 | 630.0 | 39950.0 | 4010.0 | 7776828 | https://ibay.com.mv/index.php?page=pr… |  |
| hamps | 37 | 37 | 3199.0 | 39999.0 | 17499.0 |  |  | tech |
| fihaara | 30 | 30 | 11.11 | 14399.0 | 6149.0 |  | https://ibay.com.mv/index.php?page=pr… |  |
| E_Platinum_Mobile | 23 | 23 | 4800.0 | 68999.0 | 29999.0 |  |  | tech |
| Rifari | 23 | 23 | 35.0 | 350.0 | 75.0 |  |  | collect |
| Foxphaz | 18 | 18 | 200.0 | 6450.0 | 1475.0 |  |  | home |
| AllTech | 8 | 8 | 1350.0 | 22500.0 | 7000.0 | 7989696 | https://ibay.com.mv/index.php?page=pr… | home |
| Mdsobuj | 5 | 3 | 749.0 | 749.0 | 749.0 |  |  | collect |
| xeonmobiles | 4 | 4 | 450.0 | 12999.0 | 4499.0 |  | https://ibay.com.mv/index.php?page=pr… |  |
| ALYAONLINE | 3 | 3 | 75.0 | 200.0 | 120.0 |  |  | collect |
| MvMobile7774634 | 2 | 1 | 90.0 | 90.0 | 90.0 | 7774634 | https://ibay.com.mv/index.php?page=pr… | home |
| Markspencer | 2 | 2 | 495.0 | 2650.0 | 1572.5 |  |  | collect |
| Mangrove | 2 | 2 | 400.0 | 400.0 | 400.0 |  |  | collect |
| Quikr | 1 | 1 | 3750.0 | 3750.0 | 3750.0 | 7770665 | https://ibay.com.mv/index.php?page=pr… |  |
| westore | 1 | 1 | 6200.0 | 6200.0 | 6200.0 | 9550508 | https://ibay.com.mv/index.php?page=pr… |  |
| Cellpeople | 1 | 1 | 6499.0 | 6499.0 | 6499.0 | 7775250 | https://ibay.com.mv/index.php?page=pr… |  |
| nadey007 | 1 | 1 | 600.0 | 600.0 | 600.0 | 7962333 | https://ibay.com.mv/index.php?page=pr… |  |
| Mobile_Link | 1 | 1 | 580.0 | 580.0 | 580.0 |  |  | collect |
| iSale | 1 | 1 | 80.0 | 80.0 | 80.0 |  |  | collect |


## 5. Price comparison — SAME product, SAME condition (lowest vs highest)

Tier-1 exact normalized-title match. `spread_pct` = (max−min)/min.

| sample_title | condition | n_offers | min_mvr | max_mvr | median_mvr | spread_pct | sellers(contact) |
|---|---|---|---|---|---|---|---|
| Men Gift Set Box | New | 9 | 230 | 550 | 300 | 139.1 | Not stated(no phone) |
| Trophy | New | 7 | 110 | 500 | 150 | 354.5 | Not stated(no phone) |
| Creative Keychain E | New | 5 | 35 | 65 | 50 | 85.7 | Rifari(no phone) |
| SAMSUNG | 2.1-CH DOLBY-DIGITAL DTS-VIRT… | New | 2 | 4399 | 5399 | 4899 | 22.7 | fihaara(no phone) |
| Airpot 5.2L Sonifer | New | 2 | 750 | 890 | 820 | 18.7 | Foxphaz(no phone) |
| Espresso Coffee Machine | New | 2 | 1500 | 1950 | 1725 | 30.0 | Foxphaz(no phone) |
| Round , Oval Heart shape Gemstones | New | 2 | 250 | 350 | 300 | 40.0 | Rifari(no phone) |
| Round Oval cut Gemstones | New | 2 | 175 | 195 | 185 | 11.4 | Rifari(no phone) |
| RAF Hair Trimmer Clipper | New | 2 | 290 | 320 | 305 | 10.3 | Not stated(no phone) |


## 6. Price comparison — product FAMILY (heuristic, verify manually)

Tier-2 shared brand + core spec. Broader; catches same model across different listing wording.

| match_key | condition | n_offers | min_mvr | max_mvr | median_mvr | spread_pct | sellers(contact) |
|---|---|---|---|---|---|---|---|
| jbl + speaker | New | 4 | 945 | 10399 | 6730 | 1000.4 | Not stated(7685535) ; fihaara(no phone) |
| trophy | New | 7 | 110 | 500 | 150 | 354.5 | Not stated(no phone) |
| bluetooth + marshall + speaker | New | 12 | 2899 | 9150 | 5990 | 215.6 | AllTech(7989696) ; Not stated(7685535) … |
| dji | New | 2 | 4100 | 12499 | 8300 | 204.9 | E_Platinum_Mobile(no phone) ; iMtech_77… |
| jbl | New | 2 | 2900 | 7399 | 5150 | 155.1 | fihaara(no phone) ; iMtech_7776828(7776… |
| gift + men + set | New | 9 | 230 | 550 | 300 | 139.1 | Not stated(no phone) |
| pro + xiaomi | New | 2 | 1450 | 2900 | 2175 | 100.0 | Not stated(no phone) ; iMtech_7776828(7… |
| creative + keychain | New | 5 | 35 | 65 | 50 | 85.7 | Rifari(no phone) |
| a7c + camera + sony | New | 2 | 28999 | 48999 | 38999 | 69.0 | E_Platinum_Mobile(no phone) ; hamps(no … |
| a7 + camera + sony | New | 2 | 37999 | 56999 | 47499 | 50.0 | E_Platinum_Mobile(no phone) |
| 10l | New | 2 | 1250 | 1850 | 1550 | 48.0 | Foxphaz(no phone) |
| bluetooth + jbl + speaker | New | 2 | 5890 | 8490 | 7190 | 44.1 | Not stated(7685535) |
| jbl + pro | New | 3 | 5899 | 8399 | 8399 | 42.4 | fihaara(no phone) |
| heart + oval + round | New | 2 | 250 | 350 | 300 | 40.0 | Rifari(no phone) |
| dji + mic + wireless | New | 2 | 6499 | 8900 | 7700 | 36.9 | Cellpeople(7775250) ; Not stated(768553… |
| marshall + speaker | New | 5 | 4899 | 6500 | 5399 | 32.7 | AllTech(7989696) ; fihaara(no phone) |
| coffee + espresso + machine | New | 2 | 1500 | 1950 | 1725 | 30.0 | Foxphaz(no phone) |
| ch + samsung | New | 2 | 4399 | 5399 | 4899 | 22.7 | fihaara(no phone) |
| 2l | New | 2 | 750 | 890 | 820 | 18.7 | Foxphaz(no phone) |
| bluetooth + marshall + wirele… | New | 2 | 3899 | 4399 | 4149 | 12.8 | fihaara(no phone) |
| cut + oval + round | New | 2 | 175 | 195 | 185 | 11.4 | Rifari(no phone) |
| hair + raf + trimmer | New | 2 | 290 | 320 | 305 | 10.3 | Not stated(no phone) |
| 11 + 12gb + 256gb + pro | New | 2 | 26499 | 26999 | 26749 | 1.9 | hamps(no phone) |


## 7. Method & limits

- **Matching:** phone/price/marketing tokens stripped; T1 = identical token string; T2 = shared brand+spec tokens. Condition bucket must match. Heuristic — spot-check before acting.
- **Contacts:** phone numbers parsed from public listing titles/descriptions; profile URLs from ibay public seller pages.
- **Not obtainable:** named importer/supplier, per-bill values, shipment frequency, true FOB (see INGEST.md §0/§5).
- **Junk prices:** some listings are MVR 1 placeholders; price stats exclude price<=0 only.

## 8. Files

- `research/maldives-customs/market_trend.md`
- `research/maldives-customs/hs_category_correlation.csv`
- `research/maldives-customs/seller_profiles.csv`
- `research/maldives-customs/price_comparison_same_product.csv`
- `research/maldives-customs/price_comparison_family.csv`
- `research/maldives-customs/listings_unified.csv`
- `research/maldives-customs/annual_totals.csv`
- `research/maldives-customs/hs_trend.csv`
