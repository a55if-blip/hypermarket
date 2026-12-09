# Maldives Marketplace — Top-10 Teardown, Singleton-Gap Mining & the 99× Engine

**Date:** 2026-12-09 · **Engine:** Wazan-Super-Agent (Agent-Reach + 99 × 4 = 396 matrix) · **Status:** research + build-ready spec (nothing here is claimed live that isn't)

## 0. Framing (what "we" are, and the decision)

- **We:** Mal.Div (ex-iBay) — Maldives classified marketplace: new/second-hand goods (cameras, phones, home, vehicles, collectibles, gifts), MVR pricing, six shelves, 420 imported listings, honest "island/seller not stated" data (`PRODUCT.md`). Today: read-only import + browser-local demo sell form; checkout is a concept demo, no payments, no accounts, no chat, no shipping.
- **Decision this report serves:** how to become the easiest place to sell in the Maldives, fill every atoll/island year-round ("100% full"), and monetise without breaking sellers' heads.
- **Geography:** Maldives only, organised as clusters (§5). **Currency:** MVR. **Money rule copied from the winners:** individuals sell free; the platform earns from visibility, business tools, and services — never from squeezing casual sellers.

Evidence tiers: **[F]** fetched/read 2026-12-09 via Agent-Reach web · **[P]** from `PRODUCT.md`/repo · **[G]** general platform knowledge, re-verify before building on it · **[H]** hypothesis to validate in pilot (per atoll-market-intelligence: search interest ≠ purchases).

---

## 1. The top 10 doing the same thing

Six Maldives-direct operators + four global feature-models whose single features are worth stealing.

| # | Business | Type | Why it's in the top 10 |
|---|---|---|---|
| 1 | **iBay.com.mv** | Incumbent classifieds (our source) | The liquidity we imported 420 listings from [P] |
| 2 | **TradeMV** | Free classifieds + store portal | Closest direct rival: free for individuals, island-wide, video, bulk-import stores [F] |
| 3 | **AtollBuy** | Marketplace mall (B2C+C2C) | Groceries/food/vehicles/marine, shops, cart, regions [F] |
| 4 | **AtollMart** | Island marketplace | "Your Island. Your Marketplace." — sellers, rentals, shops, wholesale [F] |
| 5 | **Atoo.mv** | Free classifieds (Osclass-style) | 6,785 live ads with supply counters [F] |
| 6 | **eTukuri** | App-first online shopping | App-store presence in the buy/sell conversation on r/maldives [F] |
| 7 | **Facebook Marketplace + Buy/Sell Groups** | Identity-graph marketplace | Distribution without install; where Maldivians actually trade today [G] |
| 8 | **Vinted** | Peer second-hand (fashion-first) | Seller keeps 100%; buyer pays fee + shipping [F] |
| 9 | **Mercari** | Peer everything-shippable | 10% seller fee buys prepaid labels, instant payout, shipping protection [F] |
| 10 | **Carousell** | Chat-first peer marketplace (SEA) | Selling = chatting; paid Bump visibility [G] |

Also-ran worth watching: Esencial Marketplace MV classifieds, Haachaa app [F].

---

## 2. Every feature they have (per competitor)

**1 · iBay.com.mv** [P][G] — classified listings across cameras/phones/home/vehicles/collectibles/gifts; keyword browsing; seller posts. Its sprawl + unstated island/seller on most listings is exactly the pain Mal.Div already fixes by honesty.

**2 · TradeMV** [F — trademv.com] — free posting for individuals, no listing fees; categories: property, cars, motorbikes, boats, electronics, jobs, services; coverage pitched "Haa Alif to Addu"; **several photos + a 15-second video per listing**; **in-app chat**; account-based selling; **store accounts with bulk catalog import (Shopify / WooCommerce / spreadsheet), stock + SKU tracking, sales portal**; island shown on listings (e.g. "Male, Male City").

**3 · AtollBuy** [F — atollbuy.com] — join free;Become-a-seller onboarding; shops/storefronts; cart checkout; regions filter; verticals incl. **groceries & food**, electronics, appliances, vehicles, **marine**, fashion, health & beauty, gifts, baby & kids, sports.

**4 · AtollMart** [F — atollmart.com] — island-first marketplace; **trusted sellers + rental providers + shops + wholesale suppliers in one place**; "Post an Item in minutes"; direct seller connection.

**5 · Atoo.mv** [F — atoo.mv] — free classifieds; deep category tree (electronics → … → real-estate-for-rent); **live supply counters** ("28 new today · 6,785 ads available"); **free-delivery flags** on listings; 995 ads in 30 days claimed on-page.

**6 · eTukuri** [F] — app-first Maldives online shopping (Google Play + etukuri.mv/shop subdomain); named by r/maldives users asking where to sell [F].

**7 · Facebook Marketplace / Groups** [G] — zero-install distribution inside the social graph; real-profile identity trust; local-pickup radius + shipped orders; saved collections/searches; seller ratings; Commerce Manager analytics for businesses.

**8 · Vinted** [F — vinteer.io comparison of official pages, read 2026-10-23] — **$0 seller fee, buyer pays ~5% + $0.70**; buyer always pays shipping via prepaid label chosen at checkout (USPS/FedEx…); ship within 5 business days; lost/damaged comp up to $100; payout ≤2 days after completion; favourites + price-drop alerts; closet-style following.

**9 · Mercari** [F — same source] — flat 10% seller fee; buyer-protection 3.6%; **seller chooses who pays shipping at listing**; prepaid labels (USPS/UPS/FedEx), ship in 3 days; **Shipping Protection up to $200** on labelled parcels; **Instant Pay for $3** (vs free 5–7-day deposit); "almost anything that can ship" breadth; smart pricing/auto-offer mechanics [G].

**10 · Carousell** [G] — chat-first ("say 'hi'") selling culture, listing in under a minute; **Bump/Spotlight paid visibility**; Carousell Protection (escrow-style) on shipped orders; ID verification; motivated low-end diffuse-goods liquidity in SEA.

---

## 3. Singleton features — only ONE of them has it, and we don't ([P] gaps: no payments/chat/accounts/shipping)

Ranked by Maldives value ÷ build cost. These are the mining target the brief asked for.

| # | Singleton feature | Owner | Why it matters in Maldives | Cost |
|---|---|---|---|---|
| S1 | **Seller keeps 100%** — buyer pays the fee | Vinted | "Sell without breaking your head" = zero seller fee is the headline promise; monetise elsewhere | Low (pricing rule) |
| S2 | **15-second video on every listing** | TradeMV | Condition trust for boats/phones/cameras sight-unseen across islands | Low–Med |
| S3 | **Bulk-import store portal (Shopify/Woo/spreadsheet) + SKU stock** | TradeMV | Turns every Malé/Hulhumalé shop into instant supply — fills shelves without courting individuals one by one | Med |
| S4 | **Wholesale + rentals inside the same marketplace** | AtollMart | Resorts/guesthouses/boats need bulk & hire, not just retail — a whole demand class rivals ignore | Med |
| S5 | **Groceries/food vertical + region filter + real cart** | AtollBuy | Daily-needs repeat traffic smooths the year (food never goes out of season) | Med–High |
| S6 | **Live supply counters ("28 new today")** | Atoo.mv | Social proof of liquidity; makes an empty-looking atoll feel alive honestly | Low |
| S7 | **Instant payout option ($3) + shipping protection $200** | Mercari | Ferry-parcel risk is the Maldives' #1 trust killer; protection + fast cash fixes it | Med (partner-based) |
| S8 | **Paid Bump visibility** | Carousell | Monetisation that never taxes casual sellers; sellers pay only to jump the queue | Low |
| S9 | **Price-drop alerts on favourited items** | Vinted | Brings buyers back weekly = year-round traffic without ads | Low |
| S10 | **Chat-first selling, no checkout required** | Carousell | Matches actual Maldivian behaviour (WhatsApp/Viber haggling) instead of fighting it | Med |
| S11 | **Identity-graph distribution, zero install** | Facebook | Borrow the mechanic: share-to-Facebook/WhatsApp listing cards, no app needed to *start* | Low |
| S12 | **Seller chooses shipping payer + prepaid label at listing** | Mercari | One-tap ferry-parcel label kills "how do I send it to Addu?" friction | Med |

Non-singleton table stakes we also lack [P]: seller accounts/verified identity, island on every listing (we're honest about "not stated" — next step is capturing it at sell-time, which the demo form already starts), in-app chat, saved-search alerts, ratings/reviews, MVR payment confirmation (BML transfer/COD), delivery-by-menu.

---

## 4. Dividing features · skills · tools by the 99 Asmā' al-Ḥusnā (99 × 4 engine)

Best-match scoring per the agent rubric (3 = dominant evidenced demand, 2 = material, 1 = analogy, 0 = none). L1 Customer · L2 Owner · L3 Supplier · L4 = critic (what's still missing).

| Feature / skill / tool | L1 Customer — best Name (score) | L2 Owner | L3 Supplier | Defined → Undefined → Coherence (99× upgrade) |
|---|---|---|---|---|
| 0%-fee easy sell (S1, S11) | Ar-Rahman/Al-Latif — relief, gentleness (3) | Al-Ghaniyy self-sufficiency, Malik al-Mulk sovereignty (2) | Al-Muqsit fairness (3) | Defined: free posting at rivals · Undefined: our demo form, no account · Coherence: **free forever for individuals; revenue = Bump (S8) + store tools (S3)** |
| Photo→AI-category→price-suggest→publish <2 min | Al-Hadi guidance, An-Nur light (3) | Ar-Rashid right ordering (3) | Ash-Shakur appreciation of seller effort (2) | Undefined everywhere locally · Coherence: Dhivehi+English one-flow sell; price hints from our own 420-listing corpus + customs price data already in `research/maldives-customs/` |
| Island stated + honest condition grade (S2 video) | Al-Haqq truth, Ash-Shahid witness (3) | Al-Muhsi counting, Al-Basir seeing (3) | Al-Khabir awareness (2) | Defined: our "not stated" honesty [P] · Undefined: TradeMV has island+video · Coherence: island picker + 15s video + condition grade = sight-unseen trust across atolls |
| In-app chat + WhatsApp deep-link (S10) | Al-Mujib answers, As-Sami hears (3) | Al-Hasib accounting of every conversation (2) | Al-Jami gathers (2) | Coherence: chat on-platform, one-tap WhatsApp handoff — meet Maldivian habit where it lives |
| Ferry-parcel label + protection (S7, S12) | Al-Hafiz preserves, As-Salam safety (3) | Al-Qayyum sustains ops (2) | Ar-Razzaq provision, Al-Wajid lacks-nothing (3) | Undefined locally · Coherence: book the scheduled ferry/dispatch leg at checkout, parcel protection fund priced into buyer fee |
| MVR pay: BML transfer-confirm / COD / card-lite | Al-Mu'min security (2) | Al-Hasib reckoning (3) | Al-Adl just exchange (2) | Undefined: our checkout is demo [P] · Coherence: transfer-slip confirm + COD by island, escrow only for shipped high-value |
| Store bulk-import + SKU portal (S3) | Al-Muqit nourishment of choice (2) | Al-Malik sovereignty, Al-Mu'akhkhir/Muqaddim priority (3) | Al-Fattah opens doors for shops (3) | Coherence: Male' shops imported in bulk = instant 100%-fill base stock |
| Wholesale + rental verticals (S4) | An-Nafi benefit (2) | Dhul-Jalali wal-Ikram dignity of scale (2) | Al-Basit abundance (3) | Coherence: resort/guesthouse/boat procurement lane, quoted MOQs |
| Groceries/food repeat lane (S5) | Al-Muqit sustenance (3) | Al-Baqi everlasting demand (3) | Ar-Razzaq daily provision (3) | Coherence: weekly-needs subscriptions from island shops smooth seasonality |
| Live supply counters + atoll fill-map (S6) | Az-Zahir manifest (2) | Al-Muhsi counts all (3) | Al-Warith continuity (2) | Coherence: public "Listings per island" atlas — turns fill-rate into the marketing flywheel |
| Price-drop + saved-search alerts (S9) | Al-Mujib responsiveness (2) | As-Sabur patience converted to retention (2) | Al-Ba'ith reviver of dead listings (3) | Coherence: alerts resurrect stale stock weekly |
| Bump paid visibility (S8) | Al-Majid glory/honour done honestly (1) | Al-Mughni enriches owner (3) | Al-Muqsit fairness — paid queue is labelled (2) | Coherence: the *only* individual fee, optional, labelled |
| Ratings + verified seller (phone/ID) | Al-Wakil trustee (3) | Al-Hafiz protection (3) | Al-Mani harm held back (2) | Coherence: verified badge + ratings, fraud reports feed L4 critic queue |
| Dhivehi-first UI + voice-note listing | Ar-Ra'uf kindness, Al-Wadud warmth (2) | Al-Hakim wisdom of fit (2) | Al-Latif subtle fit (3) | Coherence: sell by voice note → auto-transcribed draft; language is the moat global apps won't copy |

**Layer 4 — Adversarial discussion (what's still missing, the perpetual critic):**
- *Exhausted Customer:* "Your form is honest but checkout is fake [P]; island shipping is 'arranged with seller' — that's homework, not delivery."
- *Margin-Squeezed Owner:* "0% fees + free shipping protection = who pays? Bump + stores must carry it; run the numbers before promising."
- *Bottlenecked Supplier:* "Ferry schedules/weather cap step-12; a label doesn't move a parcel in a storm — fallback legs and cut-off times must be in the data model."
- *Adversarial Auditor:* "'100% full year-round' is a slogan, not a metric — define fill-rate per island (live listings ÷ households), measure weekly, publish it (S6). Search interest ≠ sales [H]: validate with paid orders per cluster pilot before scaling ads."
Every complaint above becomes a build task in §6 with an owner-layer and a patch — the critic never signs off.

---

## 5. The Maldives-cluster engine (100% full, all year, no headache)

**Clusters** (fulfilment + supply natural units — each gets a fill target, a hub island, and collection runs):
1. **Greater Malé** (Malé · Hulhumalé · Villingili) — density hub, same-day dispatch; bulk-import shops (S3) land here first.
2. **North** (Haa Alifu→Lhaviyani) — resort belt + fishing; island council/shop champions.
3. **North-Central** (Noonu · Raa · Baa · Kaafu) — resort surplus pipeline (used furniture/equipment/boats) [H: validate volumes with 3 resort pilots].
4. **Central** (Alif Alif · Alif Dhaal · Vaavu · Meemu · Faafu · Dhaal) — guesthouse islands; rental vertical (S4) fits here.
5. **South-Central + Addu** (Thaa · Laamu · Gaafu Alif/Dhaalu · Addu City) — Addu as second fulfilment hub; hardest logistics, highest loyalty payoff.

**Easy-sell flow (the whole product in one screen):** photo → auto-category + price hint (from our corpus) → condition grade + optional 15s video → island (GPS-suggested, editable) → "who pays shipping" toggle (S12) → publish. Seller keeps 100% (S1). Share card to WhatsApp/Facebook (S11). Dhivehi + English; voice-note draft for low-literacy sellers.

**Year-round fill flywheel (no seasonality cliff):**
- *Supply events that recur:* resort staff contract turnovers & resort refits [H], expat departures, guesthouse stock rotation, boat refit seasons, school-year hand-me-downs (electronics/uniforms cycles), pre-Ramadan stocking + post-Eid surplus (dates shift yearly — calendar must be computed, not hardcoded) [H].
- *Demand that recurs:* groceries/food weekly lane (S5), rentals (S4), price-drop alerts (S9) burning stale stock, wholesale resort procurement (S4).
- *Trust that compounds:* island stated + video + verified seller + protected ferry parcels (S2/S7) → inter-island buyers finally dare to buy → fill-rate atlas (S6) proves momentum → more sellers.
- **Fill metric (Auditor's demand):** `live listings per island ÷ households`, by cluster, weekly; target = every inhabited island ≥ threshold, published publicly. "100% full" = no island below threshold for 4 consecutive weeks — a checkable claim, not a slogan.

**Money without head-break:** individuals free (S1) · sellers optionally Bump (S8) · shops pay for bulk-import/SKU portal (S3) · wholesale/rental quotes (S4) · buyer-side protection fee on shipped orders (S7, Vinted-model). No listing fees, no forced buy-box, no ads arms race.

---

## 6. Build roadmap (99× spec → tasks, each critic-reviewed)

- **P0 Trust core:** island-required sell flow over the existing demo form [P], condition grades, seller phone-verification, fill-rate atlas (S6). Accept: every new listing has island+condition; atlas live.
- **P1 Easy-sell + return loop:** photo auto-category/price hint, 15s video (S2), in-app chat + WhatsApp handoff (S10), saved-search & price-drop alerts (S9). Accept: median time-to-listed < 2 min in pilot; alert→view rate measured.
- **P2 Money & movement:** 0%-seller-fee checkout with buyer fee (S1/S7), BML-transfer confirm + COD, ferry-parcel label + protection pool (S12), labelled Bump (S8). Accept: inter-island shipped order completes end-to-end in pilot cluster.
- **P3 Business lanes:** store bulk-import + SKU portal (S3), wholesale/rental verticals (S4), groceries/food lane (S5). Accept: 10 Male' shops imported; 1 wholesale RFQ closed.
- **P4 100%-fill ops:** per-cluster champions, resort-surplus pipeline, seasonal calendar engine, public fill-rate dashboard with the 4-week rule. Accept: all inhabited islands ≥ threshold, 4 consecutive weeks.

**Limitations & next evidence:** island household counts, resort-surplus volumes, ferry capacities/costs and true willingness-to-pay are [H] until the P0/P1 pilots land paid orders — per atoll-market-intelligence rules, no TAM number is asserted here. Re-verify [G] items (Facebook/Carousell mechanics) against official help pages before building on them.

**Sources:** trademv.com, atollbuy.com, atollmart.com, atoo.mv (Agent-Reach web read, 2026-12-09) · vinteer.io Vinted-vs-Mercari (official-page figures, read 2026-10-23, fetched 2026-12-09) · r/maldives threads (titles via public-web search, 2026-12-09; full threads login/block-gated) · repo `PRODUCT.md` [P].
