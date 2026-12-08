# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

People in the Maldives buying and selling second-hand and new goods: cameras, phones, home items, vehicles, collectibles and gifts. Primary job: find a trustworthy local listing quickly, or post one's own item for sale. They scan by shelf, search by keyword, and want price, condition and seller clearly stated before they commit.

## Product Purpose

Mal.Div reimagines the Maldives online market (imported from iBay listings) as a calm, well-organised marketplace. Success: a visitor finds a relevant listing in seconds and understands exactly what is known about it — and what is not.

## Positioning

Real listings from a Maldivian marketplace, reorganised into six honest shelves. Unlike the sprawling source, Mal.Div shows condition before price, keeps MVR pricing, and never invents an island or seller identity when the source did not state one.

## Operating Context

Web browser, desktop and phone. Static site served from Vercel. Listings are read-only imports plus demo listings a visitor creates in their own browser (localStorage). Checkout is explicitly a concept demo — no payment is taken.

## Capabilities and Constraints

- Six shelves, keyword search, sort, price/condition display, saved items, cart drawer and product detail pages.
- 420 imported listings with local images; some prices unparseable → shown as "Ask price".
- Imported listings often lack seller name (303/420) and never state island; UI must say "not stated" rather than fabricate.
- Static HTML/CSS/JS, no build step, no framework. Must keep working on file:// and as a deployed static site.
- Controls: search, shelf filters, sort, save heart, add-to-cart, cart/saved views, sell form.

## Brand Commitments

Name **Mal.Div**. Voice: plain, calm, specific, Maldivian. MVR currency. Truthful data — no invented islands, seller identities, prices, testimonials or commercial claims.

## Evidence on Hand

- `app/assets/data.js` — 420 scraped listings, 420 local images in `app/assets/img/`.
- `craft.json` — original request and deployment metadata.
- Live URL: https://app-eta-jet-86.vercel.app
- `maldiv-agent/data/inventory.sqlite3` — structured inventory collector output.
- Absent: per-listing island data, reliable seller identity for most listings, real payment/checkout.

## Product Principles

1. Truth over decoration — every claim traces to imported data or to the visitor's own input.
2. Scan before scroll — shelf, price, condition and seller readable at a glance.
3. Depth through hierarchy, not ornament — layers and motion clarify state.
4. Native, accessible controls — keyboard, focus, reduced motion, semantic markup.
5. Small, fast, resilient — static assets, local images, no runtime dependency.

## Accessibility & Inclusion

Target WCAG 2.2 AA. Visible focus, keyboard-operable modal/drawer, alt text, labels, reduced-motion support, responsive reflow to 390 px.
