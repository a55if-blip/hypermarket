/* ============================================================
   Mal.Div — client app
   Static, dependency-free. Data comes from assets/data.js.
   ============================================================ */
(function () {
  "use strict";

  const DATA = window.MALDIV;
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) =>
    Array.from((root || document).querySelectorAll(sel));

  const LS = {
    cart: "maldiv.cart.v1",
    saved: "maldiv.saved.v1",
    listings: "maldiv.listings.v1",
  };

  const ISLANDS = [
    { slug: "male", name: "Malé", atoll: "Kaafu Atoll" },
    { slug: "hulhumale", name: "Hulhumalé", atoll: "Kaafu Atoll" },
    { slug: "addu", name: "Addu City", atoll: "Addu Atoll" },
    { slug: "fuvahmulah", name: "Fuvahmulah", atoll: "Gnaviyani Atoll" },
    {
      slug: "kulhudhuffushi",
      name: "Kulhudhuffushi",
      atoll: "Haa Dhaalu Atoll",
    },
    { slug: "thinadhoo", name: "Thinadhoo", atoll: "Gaafu Dhaalu Atoll" },
    { slug: "naifaru", name: "Naifaru", atoll: "Lhaviyani Atoll" },
    { slug: "eydhafushi", name: "Eydhafushi", atoll: "Baa Atoll" },
  ];

  const GROUP_LABEL = {};
  DATA.groups.forEach((g) => (GROUP_LABEL[g.id] = g.name));

  /* ---------- storage ---------- */

  function read(key, fallback) {
    try {
      const v = JSON.parse(localStorage.getItem(key));
      return v == null ? fallback : v;
    } catch (e) {
      return fallback;
    }
  }
  function write(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch (e) {
      /* private mode: keep going in memory */
    }
  }

  let userListings = read(LS.listings, []);
  let saved = new Set(read(LS.saved, []));
  let cart = read(LS.cart, {});
  if (typeof cart !== "object" || Array.isArray(cart)) cart = {};

  function allProducts() {
    return userListings.concat(DATA.products);
  }
  function byId(id) {
    return allProducts().find((p) => String(p.id) === String(id));
  }

  /* ---------- helpers ---------- */

  const nf = new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  function money(value) {
    if (value == null || isNaN(value)) return "Ask price";
    return "MVR " + nf.format(Number(value));
  }
  function condShort(c) {
    return (c || "New")
      .replace(/^Used\s*[—-]\s*/i, "Used · ")
      .replace(/\s+/g, " ")
      .trim();
  }
  function esc(str) {
    return String(str == null ? "" : str).replace(
      /[&<>"']/g,
      (m) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[m],
    );
  }
  function sellerOf(p) {
    const s = String(p.seller || p.loc || "").trim();
    return s || null;
  }
  function placeOf(p) {
    // Only user-created listings on Mal.Div carry a real island. Imported
    // listings from iBay do NOT, and we never invent one.
    if (p.island) {
      const i = ISLANDS.find((x) => x.slug === p.island);
      if (i) return i;
    }
    return null;
  }
  function sellerOrPlace(p) {
    const place = placeOf(p);
    if (place) return place.name;
    const s = sellerOf(p);
    return s || "Seller not stated";
  }
  function sellerSlug(s) {
    return String(s)
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "");
  }
  const ICONS = {
    tech: '<rect x="3" y="7" width="18" height="13" rx="2"/><circle cx="12" cy="13.5" r="3.5"/><path d="M8 7l1.2-2h5.6L16 7"/>',
    home: '<path d="M3 11 12 4l9 7"/><path d="M5.5 9.5V20h13V9.5"/><path d="M10 20v-6h4v6"/>',
    style: '<path d="M8 4 4 7l2 4 2-1v10h8V10l2 1 2-4-4-3-2 2h-4Z"/>',
    wheels:
      '<path d="M3 15h18l-2-6H6l-3 6Z"/><circle cx="7" cy="17" r="1.8"/><circle cx="17" cy="17" r="1.8"/>',
    collect:
      '<path d="M8 3h8l-1 5c2 2 3 4 3 7a5 5 0 0 1-10 0c0-3 1-5 3-7L8 3Z"/>',
    play: '<circle cx="12" cy="12" r="8"/><path d="M12 4c3 3 3 13 0 16M4 12h16"/>',
  };
  function iconSvg(id) {
    return (
      '<svg viewBox="0 0 24 24" fill="none" stroke="#1d1d1f" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">' +
      (ICONS[id] || ICONS.collect) +
      "</svg>"
    );
  }
  function placeholder(p) {
    const tint =
      {
        tech: "#e2eefb",
        home: "#fdf0dd",
        style: "#fbe4ec",
        wheels: "#dcf3f0",
        collect: "#efe8fb",
        play: "#e9f7dd",
      }[p.group] || "#eef2f1";
    const svg =
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">' +
      '<rect width="400" height="300" fill="' +
      tint +
      '"/>' +
      '<g transform="translate(160 90) scale(3.4)" fill="none" stroke="#6e6e73" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round">' +
      (ICONS[p.group] || ICONS.collect) +
      "</g>" +
      '<text x="200" y="215" font-size="14" text-anchor="middle" fill="#5d7078" font-family="Inter, sans-serif">Your listing</text>' +
      "</svg>";
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  }
  function imgOf(p) {
    return p.img || placeholder(p);
  }

  /* ---------- toast ---------- */

  let toastTimer = null;
  function toast(msg) {
    const el = $("[data-toast]");
    el.innerHTML = msg;
    el.hidden = false;
    requestAnimationFrame(() => el.classList.add("is-visible"));
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.classList.remove("is-visible");
      setTimeout(() => (el.hidden = true), 220);
    }, 2600);
  }

  /* ---------- cards ---------- */

  function cardHTML(p) {
    const on = saved.has(String(p.id));
    return (
      '<article class="product-card" data-card="' +
      esc(p.id) +
      '">' +
      '<a class="product-card__media" href="#/p/' +
      encodeURIComponent(p.id) +
      '" aria-label="' +
      esc(p.title) +
      '">' +
      '<img src="' +
      imgOf(p) +
      '" alt="' +
      esc(p.title) +
      " — " +
      esc(condShort(p.cond)) +
      '" width="400" height="300" loading="lazy" decoding="async" />' +
      "</a>" +
      '<span class="product-card__cond">' +
      esc(condShort(p.cond)) +
      "</span>" +
      '<button class="product-card__save' +
      (on ? " is-on" : "") +
      '" type="button" data-save="' +
      esc(p.id) +
      '" aria-pressed="' +
      on +
      '" aria-label="' +
      (on ? "Remove from saved" : "Save to saved") +
      '">' +
      '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path fill="' +
      (on ? "currentColor" : "none") +
      '" stroke="currentColor" stroke-width="1.8" d="M12 20.2 5.1 13.3a4.7 4.7 0 0 1 6.7-6.6l.2.2.2-.2a4.7 4.7 0 0 1 6.7 6.6Z"/></svg>' +
      "</button>" +
      (p.user ? '<span class="product-card__owned">Yours</span>' : "") +
      '<div class="product-card__body">' +
      '<p class="product-card__price">' +
      (p.price == null
        ? "Ask price"
        : "<small>MVR</small>" + nf.format(Number(p.price))) +
      "</p>" +
      '<a class="product-card__title" href="#/p/' +
      encodeURIComponent(p.id) +
      '">' +
      esc(p.title) +
      "</a>" +
      '<div class="product-card__meta">' +
      "<span>" +
      esc(sellerOrPlace(p)) +
      " · " +
      esc(GROUP_LABEL[p.group] || "Market") +
      "</span>" +
      '<button class="product-card__add" type="button" data-add="' +
      esc(p.id) +
      '">Add</button>' +
      "</div>" +
      "</div>" +
      "</article>"
    );
  }

  function gridHTML(list) {
    return list.map(cardHTML).join("");
  }

  /* ---------- home ---------- */

  let findState = { group: "all", q: "", sort: "new", limit: 12 };

  function renderHome() {
    const products = allProducts();

    // hero floats
    const withImg = DATA.products.filter((p) => p.img).slice(0, 3);
    withImg.forEach((p, i) => {
      const img = $('[data-hero-img="' + i + '"]');
      const cap = $('[data-hero-price="' + i + '"]');
      if (img) {
        img.src = p.img;
        img.alt = p.title;
      }
      if (cap) cap.textContent = money(p.price);
    });

    // stats
    const setStat = (key, val) => {
      const el = $('[data-stat="' + key + '"]');
      if (el) el.textContent = val;
    };
    setStat("listings", nf.format(DATA.stats.listings).replace(".00", ""));
    setStat("islands", DATA.stats.islands);
    setStat("atolls", DATA.stats.atolls);
    setStat("finds", DATA.stats.finds);

    // groups
    $("[data-groups]").innerHTML = DATA.groups
      .map(
        (g) =>
          '<button class="cat-card" type="button" data-group-link="' +
          g.id +
          '" data-group="' +
          g.id +
          '">' +
          '<span class="cat-card__icon" aria-hidden="true">' +
          iconSvg(g.id) +
          "</span>" +
          '<span class="cat-card__body">' +
          '<span class="cat-card__name">' +
          esc(g.name) +
          "</span>" +
          '<span class="cat-card__desc">' +
          esc(g.desc) +
          "</span>" +
          '<span class="cat-card__meta">' +
          g.count +
          " finds" +
          (g.total
            ? " · " + nf.format(g.total).replace(".00", "") + " on iBay"
            : "") +
          "</span>" +
          "</span>" +
          '<span class="cat-card__arrow" aria-hidden="true">→</span>' +
          "</button>",
      )
      .join("");

    // filters
    const filters = $(".filters");
    filters.innerHTML =
      '<button class="filter is-active" type="button" data-filter="all">All shelves</button>' +
      DATA.groups
        .map(
          (g) =>
            '<button class="filter" type="button" data-filter="' +
            g.id +
            '">' +
            esc(g.name) +
            "</button>",
        )
        .join("");

    // sellers — real shop names from the imported listings. Nothing invented.
    const sellerCounts = new Map();
    products.forEach((p) => {
      const s = sellerOf(p);
      if (!s) return;
      sellerCounts.set(s, (sellerCounts.get(s) || 0) + 1);
    });
    const sellers = Array.from(sellerCounts.entries())
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, 8);
    $("[data-islands]").innerHTML = sellers
      .map(
        ([name, count]) =>
          '<button class="island-card" type="button" data-seller-link="' +
          esc(sellerSlug(name)) +
          '">' +
          '<span class="island-card__wave" aria-hidden="true"></span>' +
          '<span class="island-card__name">' +
          esc(name) +
          "</span>" +
          '<span class="island-card__atoll">' +
          "Seller on iBay" +
          "</span>" +
          '<span class="island-card__count">' +
          count +
          " find" +
          (count === 1 ? "" : "s") +
          " →</span>" +
          "</button>",
      )
      .join("");

    $("[data-year]").textContent = new Date().getFullYear();
    renderFinds();
  }

  function filteredFinds() {
    let list = allProducts().slice();
    if (findState.group !== "all")
      list = list.filter((p) => p.group === findState.group);
    if (findState.q) {
      const q = findState.q.toLowerCase();
      list = list.filter((p) =>
        (
          p.title +
          " " +
          (GROUP_LABEL[p.group] || "") +
          " " +
          (sellerOf(p) || "") +
          " " +
          p.cond
        )
          .toLowerCase()
          .includes(q),
      );
    }
    switch (findState.sort) {
      case "low":
        list.sort(
          (a, b) =>
            (a.price == null ? Infinity : a.price) -
            (b.price == null ? Infinity : b.price),
        );
        break;
      case "high":
        list.sort(
          (a, b) =>
            (b.price == null ? -1 : b.price) - (a.price == null ? -1 : a.price),
        );
        break;
      case "az":
        list.sort((a, b) => a.title.localeCompare(b.title));
        break;
      default: {
        // "Newest first", but woven across shelves so the first screen shows the
        // whole market instead of one category's newest twelve listings.
        const mine = list.filter((p) => p.user);
        const buckets = {};
        list
          .filter((p) => !p.user)
          .sort((a, b) => Number(b.id) - Number(a.id))
          .forEach((p) => {
            (buckets[p.group] = buckets[p.group] || []).push(p);
          });
        const order = DATA.groups.map((g) => g.id);
        const woven = [];
        const total = list.length - mine.length;
        for (let i = 0; woven.length < total; i++) {
          let added = false;
          order.forEach((g) => {
            if (buckets[g] && buckets[g][i]) {
              woven.push(buckets[g][i]);
              added = true;
            }
          });
          if (!added) break;
        }
        list = mine.concat(woven);
      }
    }
    return list;
  }

  function shelfFiltersHTML() {
    return (
      '<button class="filter' +
      (findState.group === "all" ? " is-active" : "") +
      '" type="button" data-filter="all">All shelves</button>' +
      DATA.groups
        .map(
          (g) =>
            '<button class="filter' +
            (findState.group === g.id ? " is-active" : "") +
            '" type="button" data-filter="' +
            g.id +
            '">' +
            esc(g.name) +
            "</button>",
        )
        .join("")
    );
  }

  function findsLine(list, shown) {
    const shelf =
      findState.group === "all" ? "all shelves" : GROUP_LABEL[findState.group];
    return (
      "Showing " +
      shown.length +
      " of " +
      list.length +
      " finds" +
      (findState.q ? ' for "' + findState.q + '"' : "") +
      " in " +
      shelf +
      "."
    );
  }

  function renderFinds() {
    const list = filteredFinds();
    const shown = list.slice(0, findState.limit);
    const filtersHost = $(".filters");
    if (filtersHost) filtersHost.innerHTML = shelfFiltersHTML();
    const grid = $("[data-product-grid]");
    if (grid) grid.innerHTML = gridHTML(shown);
    const line = $("[data-result-line]");
    if (line) line.textContent = findsLine(list, shown);
    const more = $("[data-load-more]");
    if (more) more.hidden = list.length <= shown.length;
    if (grid && !list.length) {
      grid.innerHTML =
        '<div class="empty" style="grid-column:1/-1"><h2>Nothing on this shelf yet</h2><p>Try another shelf or a broader search.</p></div>';
    }
  }

  function renderFindsPage() {
    const grid = $("[data-finds-grid]");
    if (!grid) return;
    const list = filteredFinds();
    const shown = list.slice(0, findState.limit);
    const filtersHost = $("[data-finds-filters]");
    if (filtersHost) filtersHost.innerHTML = shelfFiltersHTML();
    grid.innerHTML = gridHTML(shown);
    const line = $("[data-finds-line]");
    if (line) line.textContent = findsLine(list, shown);
    const more = $("[data-finds-more]");
    if (more) more.hidden = list.length <= shown.length;
    const sort = $("[data-finds-sort]");
    if (sort) sort.value = findState.sort;
    if (!list.length) {
      grid.innerHTML =
        '<div class="empty" style="grid-column:1/-1"><h2>Nothing on this shelf yet</h2><p>Try another shelf or a broader search.</p></div>';
    }
  }

  /* ---------- product page ---------- */

  function renderProduct(id) {
    const p = byId(id);
    const host = $('[data-view="product"]');
    if (!p) {
      host.innerHTML =
        '<section class="section"><div class="wrap"><div class="empty"><h2>Listing not found</h2><p>It may have been removed.</p><a class="btn btn--primary" href="#/finds">Back to finds</a></div></div></section>';
      return;
    }
    const seller = sellerOf(p);
    const place = placeOf(p);
    const related = allProducts()
      .filter((x) => x.group === p.group && String(x.id) !== String(p.id))
      .slice(0, 4);
    const on = saved.has(String(p.id));
    const desc = p.note
      ? esc(p.note)
      : "Imported from the original iBay listing and re-shelved for Mal.Div. Condition is listed as " +
        esc(p.cond) +
        ". Delivery, inspection and payment are arranged directly with the seller.";

    host.innerHTML =
      '<section class="section">' +
      '<div class="wrap">' +
      '<p class="eyebrow"><a href="#/">Home</a> / <a href="#browse">' +
      esc(GROUP_LABEL[p.group] || "Market") +
      "</a> / Listing</p>" +
      '<div class="pd">' +
      '<div class="pd__media">' +
      '<img src="' +
      imgOf(p) +
      '" alt="' +
      esc(p.title) +
      '" />' +
      '<div class="pd__thumbs"><span><img src="' +
      imgOf(p) +
      '" alt="" /></span><span>Photo 1 of 1</span></div>' +
      "</div>" +
      '<div class="pd__info">' +
      '<p class="eyebrow">' +
      (p.user ? "Your listing" : "Mal.Div listing") +
      (place ? " · " + esc(place.name) : seller ? " · " + esc(seller) : "") +
      "</p>" +
      '<h1 class="pd__title">' +
      esc(p.title) +
      "</h1>" +
      '<p class="pd__price">' +
      (p.price == null
        ? "Ask price"
        : "<small>MVR</small> " + nf.format(Number(p.price))) +
      "</p>" +
      '<p class="pd__note">' +
      (p.user
        ? "Saved in this browser. Not published to a server."
        : "Imported listing · no buyer fee on Mal.Div") +
      "</p>" +
      '<div class="pd__badges">' +
      '<span class="badge badge--mint">' +
      esc(p.cond) +
      "</span>" +
      '<span class="badge">' +
      esc(GROUP_LABEL[p.group] || "Market") +
      "</span>" +
      (place
        ? '<span class="badge">' +
          esc(place.name) +
          " · " +
          esc(place.atoll) +
          "</span>"
        : "") +
      "</div>" +
      '<div class="pd__desc"><p>' +
      desc +
      "</p><p>Ask the seller for ferry or dhoani freight before committing — inter-atoll delivery is usually the deciding cost.</p></div>" +
      '<div class="pd__actions">' +
      '<button class="btn btn--primary" type="button" data-add="' +
      esc(p.id) +
      '">Add to cart</button>' +
      '<button class="btn btn--ghost" type="button" data-save="' +
      esc(p.id) +
      '" aria-pressed="' +
      on +
      '">' +
      (on ? "♥ Saved" : "♡ Save") +
      "</button>" +
      "</div>" +
      '<div class="pd__seller">' +
      '<span class="pd__avatar" aria-hidden="true">' +
      esc((p.user ? "You" : seller || "M").charAt(0).toUpperCase()) +
      "</span>" +
      "<div><strong>" +
      esc(p.user ? "You" : seller || "Seller not stated") +
      "</strong><span>" +
      esc(
        p.user
          ? "Your listing on Mal.Div"
          : seller
            ? "Seller name from the original listing · island not stated"
            : "Island and seller details not stated on the original listing",
      ) +
      (place ? " · Selling from " + esc(place.name) : "") +
      "</span></div>" +
      "</div>" +
      '<dl class="specs">' +
      "<div><dt>Condition</dt><dd>" +
      esc(p.cond) +
      "</dd></div>" +
      "<div><dt>Shelf</dt><dd>" +
      esc(GROUP_LABEL[p.group] || "Market") +
      "</dd></div>" +
      "<div><dt>Island</dt><dd>" +
      esc(place ? place.name : "Not stated") +
      "</dd></div>" +
      "<div><dt>Seller</dt><dd>" +
      esc(seller || (p.user ? "You" : "Not stated")) +
      "</dd></div>" +
      "<div><dt>Reference</dt><dd>#" +
      esc(p.id) +
      "</dd></div>" +
      "</dl>" +
      "</div>" +
      "</div>" +
      '<div class="related">' +
      '<div class="section__head"><div><p class="eyebrow">Same shelf</p><h2 class="section__title">You may also like</h2></div></div>' +
      '<div class="product-grid">' +
      gridHTML(related) +
      "</div>" +
      "</div>" +
      "</div>" +
      "</section>";
  }

  /* ---------- saved / search / cart / island ---------- */

  function renderSaved() {
    const list = allProducts().filter((p) => saved.has(String(p.id)));
    $("[data-saved-grid]").innerHTML = gridHTML(list);
    $("[data-saved-empty]").hidden = list.length > 0;
    $("[data-saved-lede]").textContent = list.length
      ? list.length +
        " find" +
        (list.length === 1 ? "" : "s") +
        " kept on this device."
      : "Everything you have hearted, kept on this device.";
  }

  let searchToken = 0;

  function formatLiveRange(g) {
    if (g.min_price_mvr == null) return "Ask price";
    const lo = "MVR " + nf.format(Number(g.min_price_mvr));
    if (g.max_price_mvr != null && g.max_price_mvr !== g.min_price_mvr) {
      return lo + " – MVR " + nf.format(Number(g.max_price_mvr));
    }
    return lo;
  }

  function renderLiveSections(data) {
    const goods = Array.isArray(data.goods) ? data.goods : [];
    const services = Array.isArray(data.services) ? data.services : [];

    const goodsHtml = goods.length
      ? '<div class="live-search__grid">' +
        goods
          .map(
            (g) =>
              '<article class="live-search-card">' +
              '<p class="live-search-card__price">' +
              esc(formatLiveRange(g)) +
              "</p>" +
              '<h3 class="live-search-card__title">' +
              esc(g.title) +
              "</h3>" +
              '<p class="live-search-card__meta">' +
              (g.brand ? esc(g.brand) + " · " : "") +
              (g.seller_count || 0) +
              " seller" +
              ((g.seller_count || 0) === 1 ? "" : "s") +
              (g.unpriced ? " · " + g.unpriced + " ask price" : "") +
              "</p>" +
              "</article>",
          )
          .join("") +
        "</div>"
      : '<p class="live-search__empty">(none for this query)</p>';

    const servicesHtml = services.length
      ? '<div class="live-search__grid">' +
        services
          .map((s) => {
            const rate =
              s.price_mvr != null
                ? money(s.price_mvr)
                : s.typical_rate_mvr != null
                  ? money(s.typical_rate_mvr)
                  : "Rate on inquiry";
            const contact =
              s.contact_mobile || s.contact_email || "Contact via broker";
            return (
              '<article class="live-search-card live-search-card--service">' +
              '<p class="live-search-card__price">' +
              esc(rate) +
              "</p>" +
              '<h3 class="live-search-card__title">' +
              esc(s.title || s.scope) +
              "</h3>" +
              '<p class="live-search-card__meta">' +
              esc(s.provider_name || "Provider not stated") +
              " · " +
              esc(s.scope || "Service") +
              (s.island ? " · " + esc(s.island) : "") +
              "</p>" +
              '<p class="live-search-card__contact">Contact: ' +
              esc(contact) +
              "</p>" +
              "</article>"
            );
          })
          .join("") +
        "</div>"
      : '<p class="live-search__empty">(none for this query)</p>';

    return (
      '<div class="live-search__section">' +
      '<h2 class="live-search__head">Goods from Zero Wazan</h2>' +
      goodsHtml +
      "</div>" +
      '<div class="live-search__section">' +
      '<h2 class="live-search__head">Services</h2>' +
      servicesHtml +
      "</div>"
    );
  }

  function renderSearch(q, sellerSlugArg) {
    const host = $('[data-view="search"]');
    const liveHost = $("[data-live-search]");
    const token = ++searchToken;
    let list = allProducts();
    let label = "";
    if (sellerSlugArg) {
      const wanted = sellerSlugArg.toLowerCase();
      list = list.filter(
        (p) => sellerOf(p) && sellerSlug(sellerOf(p)).toLowerCase() === wanted,
      );
      const name =
        list.length && sellerOf(list[0]) ? sellerOf(list[0]) : "Seller";
      label = "Sold by " + name;
      $("[data-search-title]").textContent = name;
      $("[data-search-line]").textContent =
        list.length +
        " find" +
        (list.length === 1 ? "" : "s") +
        " from this seller.";
      if (liveHost) {
        liveHost.hidden = true;
        liveHost.innerHTML = "";
      }
    } else {
      const cleanQ = (q || "").trim();
      const needle = cleanQ.toLowerCase();
      list = list.filter((p) =>
        (p.title + " " + (GROUP_LABEL[p.group] || "") + " " + p.cond)
          .toLowerCase()
          .includes(needle),
      );
      label = q;
      const baseLine =
        list.length +
        " find" +
        (list.length === 1 ? "" : "s") +
        " across all shelves.";
      $("[data-search-title]").textContent = 'Results for "' + (q || "") + '"';
      $("[data-search-line]").textContent = baseLine;

      if (liveHost) {
        if (!cleanQ) {
          liveHost.hidden = true;
          liveHost.innerHTML = "";
        } else {
          liveHost.hidden = false;
          liveHost.innerHTML =
            '<p class="live-search__note">Checking Zero Wazan live goods &amp; services…</p>';
          fetch(BROKER_URL + "/api/search?q=" + encodeURIComponent(cleanQ))
            .then((res) => {
              if (!res.ok) throw new Error("HTTP " + res.status);
              return res.json();
            })
            .then((data) => {
              if (token !== searchToken) return;
              const gc = Number(data.goods_count || 0);
              const sc = Number(data.service_count || 0);
              $("[data-search-line]").textContent =
                baseLine +
                " · " +
                gc +
                " live goods · " +
                sc +
                " live services";
              liveHost.innerHTML = renderLiveSections(data);
              if (gc > 0 || sc > 0) {
                $("[data-search-empty]").hidden = true;
              }
            })
            .catch(() => {
              if (token !== searchToken) return;
              liveHost.innerHTML =
                '<p class="live-search__note">Live results unavailable — showing local catalog.</p>';
            });
        }
      }
    }
    $("[data-search-grid]").innerHTML = gridHTML(list);
    $("[data-search-empty]").hidden = list.length > 0;
    host.hidden = false;
    void label;
  }

  function cartItems() {
    return Object.keys(cart)
      .map((id) => ({ p: byId(id), qty: cart[id] }))
      .filter((x) => x.p);
  }

  function renderCart() {
    const items = cartItems();
    const subtotal = items.reduce(
      (sum, x) => sum + (x.p.price || 0) * x.qty,
      0,
    );
    const qty = items.reduce((n, x) => n + x.qty, 0);

    const row = (x, withEnd) =>
      '<div class="cart-item">' +
      '<a href="#/p/' +
      encodeURIComponent(x.p.id) +
      '"><img src="' +
      imgOf(x.p) +
      '" alt="' +
      esc(x.p.title) +
      '" /></a>' +
      "<div>" +
      '<a class="cart-item__title" href="#/p/' +
      encodeURIComponent(x.p.id) +
      '">' +
      esc(x.p.title) +
      "</a>" +
      '<p class="cart-item__meta">' +
      esc(GROUP_LABEL[x.p.group] || "Market") +
      " · " +
      esc(sellerOrPlace(x.p)) +
      " · Qty " +
      x.qty +
      "</p>" +
      "</div>" +
      '<div class="cart-item__end">' +
      '<p class="cart-item__price">' +
      money((x.p.price || 0) * x.qty) +
      "</p>" +
      '<button class="link-btn" type="button" data-remove="' +
      esc(x.p.id) +
      '">Remove</button>' +
      "</div>" +
      "</div>";

    const host = $("[data-cart-items]");
    if (host) {
      host.innerHTML = items.length
        ? items.map((x) => row(x, true)).join("")
        : '<div class="empty"><p class="empty__icon">◌</p><h2>Your cart is empty</h2><p>Add a find from any shelf and it lands here.</p><a class="btn btn--primary" href="#/finds">Browse finds</a></div>';
    }
    const drawer = $("[data-drawer-items]");
    if (drawer) {
      drawer.innerHTML = items.length
        ? items.map((x) => row(x, false)).join("")
        : '<p class="drawer__empty">Nothing here yet. Add a find and it will wait for you.</p>';
    }
    const setText = (sel, v) => $$(sel).forEach((el) => (el.textContent = v));
    setText("[data-cart-subtotal]", money(subtotal));
    setText("[data-cart-qty]", qty);
    setText("[data-drawer-subtotal]", money(subtotal));
    setText("[data-cart-count]", qty);
    const sCount = $("[data-saved-count]");
    sCount.textContent = saved.size;
    sCount.hidden = saved.size === 0;
  }

  /* ---------- actions ---------- */

  function addToCart(id, silent) {
    const p = byId(id);
    if (!p) return;
    if (cart[String(id)]) {
      if (!silent) toast("Already in your cart — <b>" + esc(p.title) + "</b>");
      return;
    }
    cart[String(id)] = 1;
    write(LS.cart, cart);
    renderCart();
    if (!silent) toast("<b>" + esc(p.title) + "</b> added to cart");
  }

  function removeFromCart(id) {
    delete cart[String(id)];
    write(LS.cart, cart);
    renderCart();
    toast("Removed from cart");
  }

  function toggleSave(id) {
    const key = String(id);
    if (saved.has(key)) {
      saved.delete(key);
      toast("Removed from saved");
    } else {
      saved.add(key);
      toast("Saved for later");
    }
    write(LS.saved, Array.from(saved));
    // refresh heart states
    $$("[data-save]").forEach((btn) => {
      if (btn.getAttribute("data-save") !== key) return;
      const on = saved.has(key);
      btn.setAttribute("aria-pressed", String(on));
      btn.classList.toggle("is-on", on);
    });
    renderCart();
    if (!$('[data-view="saved"]').hidden) renderSaved();
  }

  /* ---------- routing ---------- */

  const views = () => $$("[data-view]");
  function showOnly(name) {
    views().forEach((v) => {
      const off = v.getAttribute("data-view") !== name;
      v.hidden = off;
      v.inert = off;
    });
  }

  function parseHash() {
    const raw = location.hash || "";
    if (!raw.startsWith("#/")) return null;
    const body = raw.slice(2);
    const [path, query] = body.split("?");
    const parts = path.split("/").filter(Boolean);
    return { parts, query: new URLSearchParams(query || "") };
  }

  function route() {
    const parsed = parseHash();
    closeAll();
    const goingLive = !!(parsed && parsed.parts[0] === "live");
    if (!goingLive && window.MALDIV_LIVE && window.MALDIV_LIVE.isMounted()) {
      window.MALDIV_LIVE.unmount();
    }
    if (!parsed) {
      showOnly("home");
      renderHome();
      if (location.hash && location.hash.length > 1) {
        const el = document.getElementById(location.hash.slice(1));
        if (el)
          requestAnimationFrame(() =>
            el.scrollIntoView({ behavior: "smooth", block: "start" }),
          );
      } else {
        window.scrollTo({
          top: 0,
          behavior: "instant" in window ? "instant" : "auto",
        });
      }
      return;
    }
    const [head, arg] = parsed.parts;
    if (head === "p" && arg) {
      showOnly("product");
      renderProduct(decodeURIComponent(arg));
    } else if (head === "saved") {
      showOnly("saved");
      renderSaved();
    } else if (head === "cart") {
      showOnly("cart");
      renderCart();
    } else if (head === "live") {
      showOnly("live");
      if (window.MALDIV_LIVE) window.MALDIV_LIVE.mount();
    } else if (head === "search") {
      showOnly("search");
      renderSearch(parsed.query.get("q") || "", null);
    } else if (head === "s" && arg) {
      showOnly("search");
      renderSearch("", arg);
    } else if (head === "finds") {
      showOnly("finds");
      renderFindsPage();
    } else {
      showOnly("home");
      renderHome();
    }
    window.scrollTo({ top: 0 });
  }

  function goSearch(q) {
    if (!q || !q.trim()) return;
    location.hash = "#/search?q=" + encodeURIComponent(q.trim());
  }

  /* ---------- drawer + modal ---------- */

  let lastFocus = null;
  const prefersReducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  );

  // Exit is a fast transition (140 ms) with focus restored immediately; under
  // reduced motion the panel hides at once. A timer is the fallback in case
  // transitionend never fires (display changes, older engines).
  function dismissWithMotion(container, panel, restoreFocus) {
    const finish = () => {
      if (container.hidden) return;
      container.hidden = true;
      container.classList.remove("is-open", "is-closing");
      document.body.style.overflow = "";
      if (restoreFocus && restoreFocus.focus) restoreFocus.focus();
    };
    if (prefersReducedMotion.matches) {
      finish();
      return;
    }
    container.classList.remove("is-open");
    container.classList.add("is-closing");
    let done = false;
    const cleanup = () => {
      if (done) return;
      done = true;
      panel.removeEventListener("transitionend", onEnd);
      clearTimeout(timer);
      finish();
    };
    const onEnd = (event) => {
      if (event.target === panel) cleanup();
    };
    panel.addEventListener("transitionend", onEnd);
    const timer = setTimeout(cleanup, 200);
  }

  function openCartDrawer() {
    const d = $("[data-cart-drawer]");
    lastFocus = document.activeElement;
    d.hidden = false;
    d.classList.remove("is-closing");
    void d.offsetWidth; // commit the closed state so the open transition runs
    d.classList.add("is-open");
    document.body.style.overflow = "hidden";
    const panel = $(".drawer__panel", d);
    panel.focus();
    bindFocusTrap(panel);
  }
  function closeCartDrawer() {
    const d = $("[data-cart-drawer]");
    if (d.hidden) return;
    dismissWithMotion(d, $(".drawer__panel", d), lastFocus);
  }

  function openSell() {
    const m = $("[data-sell-modal]");
    lastFocus = document.activeElement;
    m.hidden = false;
    m.classList.remove("is-closing");
    void m.offsetWidth;
    m.classList.add("is-open");
    document.body.style.overflow = "hidden";
    const first = $("input[name=title]", m);
    if (first) setTimeout(() => first.focus(), 30);
    bindFocusTrap($(".modal__panel", m));
  }
  function closeSell() {
    const m = $("[data-sell-modal]");
    if (m.hidden) return;
    dismissWithMotion(m, $(".modal__panel", m), lastFocus);
  }
  function closeAll() {
    closeCartDrawer();
    closeSell();
  }

  function bindFocusTrap(panel) {
    // Bind once per panel: reopening the drawer/modal must not stack listeners.
    if (panel.dataset.trapBound === "true") return;
    panel.dataset.trapBound = "true";
    panel.addEventListener("keydown", (e) => {
      if (e.key !== "Tab") return;
      const f = $$(
        'a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])',
        panel,
      ).filter((el) => el.offsetParent !== null);
      if (!f.length) return;
      const first = f[0];
      const last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    });
  }

  /* ---------- sell form ---------- */

  function fillSellForm() {
    const gsel = $("[data-sell-groups]");
    if (gsel && !gsel.options.length) {
      gsel.innerHTML = DATA.groups
        .map((g) => '<option value="' + g.id + '">' + esc(g.name) + "</option>")
        .join("");
    }
    const isel = $("[data-sell-islands]");
    if (isel && !isel.options.length) {
      isel.innerHTML = ISLANDS.map(
        (i) =>
          '<option value="' +
          i.slug +
          '">' +
          esc(i.name) +
          " — " +
          esc(i.atoll) +
          "</option>",
      ).join("");
    }
  }

  const BROKER_URL =
    window.ZERO_WAZAN_BROKER_URL ||
    "https://zero-wazan-broker-183385031114.us-central1.run.app";

  async function handleSellSubmit(e) {
    e.preventDefault();
    const form = e.target;
    const fd = new FormData(form);
    const title = String(fd.get("title") || "").trim();
    if (!title) return;
    const rawPrice = fd.get("price");
    const priceNum =
      rawPrice === "" || rawPrice == null ? null : Number(rawPrice);
    const kind = String(fd.get("kind") || "good");
    const seller = String(fd.get("seller") || "").trim() || null;
    const island = String(fd.get("island") || "male");
    const cond = String(fd.get("cond") || "New");
    const group = String(fd.get("group") || "home");
    const note = String(fd.get("note") || "").trim();

    const listing = {
      id: "u" + Date.now(),
      title,
      kind,
      seller,
      group,
      island,
      cond,
      price: Number.isFinite(priceNum) && priceNum > 0 ? priceNum : null,
      note,
      img: null,
      user: true,
    };
    userListings = [listing].concat(userListings);
    write(LS.listings, userListings);
    form.reset();
    closeSell();
    renderHome();
    location.hash = "#/p/" + encodeURIComponent(listing.id);

    try {
      const res = await fetch(BROKER_URL + "/api/sellers/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          kind,
          title,
          price_mvr: listing.price,
          seller,
          island,
          condition: cond,
          scope: GROUP_LABEL[group] || group,
          source: "maldiv_web_form",
        }),
      });
      if (res.ok) {
        toast("<b>" + esc(title) + "</b> published to Mal.Div broker");
      } else {
        toast("<b>" + esc(title) + "</b> saved locally (broker rejected)");
      }
    } catch (_err) {
      toast("<b>" + esc(title) + "</b> saved locally (broker unreachable)");
    }
  }

  function setSellTab(which) {
    $$("[data-sell-tab]").forEach((b) => {
      const on = b.getAttribute("data-sell-tab") === which;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-pressed", String(on));
    });
    $$("[data-sell-panel]").forEach((p) => {
      p.hidden = p.getAttribute("data-sell-panel") !== which;
    });
  }

  function bulkErrorLine(errors) {
    return (errors || [])
      .slice(0, 3)
      .map((x) => "row " + ((x.index || 0) + 1) + ": " + x.error)
      .join("; ");
  }

  async function handleBulkSubmit(e) {
    e.preventDefault();
    const form = e.target;
    const status = $("[data-bulk-status]");
    const text = String(new FormData(form).get("feed") || "").trim();
    if (!status || !text) return;
    const say = (msg) => {
      status.innerHTML = msg;
    };

    let body;
    let headers;
    if (text.charAt(0) === "[" || text.charAt(0) === "{") {
      try {
        JSON.parse(text);
      } catch (err) {
        say("<b>Invalid JSON:</b> " + esc(String(err.message || err)));
        return;
      }
      headers = { "Content-Type": "application/json" };
      body = text;
    } else {
      headers = { "Content-Type": "text/csv" };
      body = text;
    }

    say("Submitting to broker…");
    try {
      const res = await fetch(BROKER_URL + "/api/sellers/submit", {
        method: "POST",
        headers,
        body,
      });
      const data = await res.json().catch(() => null);
      if (res.ok && data && data.accepted) {
        const skipped = bulkErrorLine(data.errors);
        say(
          "<b>Ingested " +
            data.ingested +
            "</b> — " +
            data.goods +
            " good" +
            (data.goods === 1 ? "" : "s") +
            ", " +
            data.services +
            " service" +
            (data.services === 1 ? "" : "s") +
            (skipped ? " · skipped " + esc(skipped) : ""),
        );
        form.reset();
        toast(
          "Feed submitted — " +
            data.ingested +
            " item" +
            (data.ingested === 1 ? "" : "s") +
            " on the broker",
        );
      } else {
        const skipped = bulkErrorLine(data && data.errors);
        say(
          "<b>Rejected</b>" +
            (skipped ? " — " + esc(skipped) : " (HTTP " + res.status + ")"),
        );
      }
    } catch (_err) {
      say("<b>Broker unreachable</b> — check your connection and try again.");
    }
  }

  /* ---------- events ---------- */

  document.addEventListener("click", (e) => {
    const t = e.target.closest(
      "[data-add], [data-save], [data-remove], [data-open-cart], [data-open-sell], [data-close-drawer], [data-close-sell], [data-open-saved], [data-filter], [data-group-link], [data-seller-link], [data-term], [data-checkout], [data-load-more], [data-menu-toggle], [data-go-finds], [data-sell-tab]",
    );
    if (!t) return;

    if (t.hasAttribute("data-add")) {
      e.preventDefault();
      addToCart(t.getAttribute("data-add"));
    } else if (t.hasAttribute("data-save")) {
      e.preventDefault();
      toggleSave(t.getAttribute("data-save"));
    } else if (t.hasAttribute("data-remove")) {
      e.preventDefault();
      removeFromCart(t.getAttribute("data-remove"));
    } else if (t.hasAttribute("data-open-cart")) {
      e.preventDefault();
      renderCart();
      openCartDrawer();
    } else if (t.hasAttribute("data-open-sell")) {
      e.preventDefault();
      closeMenu();
      fillSellForm();
      openSell();
    } else if (t.hasAttribute("data-close-drawer")) {
      closeCartDrawer();
    } else if (t.hasAttribute("data-close-sell")) {
      closeSell();
    } else if (t.hasAttribute("data-sell-tab")) {
      e.preventDefault();
      setSellTab(t.getAttribute("data-sell-tab"));
    } else if (t.hasAttribute("data-open-saved")) {
      e.preventDefault();
      closeMenu();
      location.hash = "#/saved";
    } else if (t.hasAttribute("data-filter")) {
      findState.group = t.getAttribute("data-filter");
      findState.limit = 12;
      $$(".filter").forEach((b) => b.classList.toggle("is-active", b === t));
      renderFinds();
      renderFindsPage();
    } else if (t.hasAttribute("data-group-link")) {
      const g = t.getAttribute("data-group-link");
      findState.group = g;
      findState.limit = 12;
      showOnly("home");
      renderHome();
      $$(".filter").forEach((b) =>
        b.classList.toggle("is-active", b.getAttribute("data-filter") === g),
      );
      renderFinds();
      const el = document.getElementById("finds");
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    } else if (t.hasAttribute("data-seller-link")) {
      location.hash = "#/s/" + t.getAttribute("data-seller-link");
    } else if (t.hasAttribute("data-term")) {
      goSearch(t.getAttribute("data-term"));
    } else if (t.hasAttribute("data-checkout")) {
      toast("Concept build — no payment is taken and no order is placed.");
    } else if (t.hasAttribute("data-load-more")) {
      findState.limit += 12;
      renderFinds();
      renderFindsPage();
    } else if (t.hasAttribute("data-finds-more")) {
      findState.limit += 12;
      renderFindsPage();
    } else if (t.hasAttribute("data-menu-toggle")) {
      toggleMenu();
    } else if (t.hasAttribute("data-go-finds")) {
      e.preventDefault();
      location.hash = "#/finds";
    }
  });

  document.addEventListener("submit", (e) => {
    if (e.target.matches("#searchForm")) {
      e.preventDefault();
      goSearch($("#searchInput").value);
      closeMenu();
    } else if (e.target.matches("[data-hero-search]")) {
      e.preventDefault();
      goSearch($("#heroSearch").value);
    } else if (e.target.matches("[data-sell-form]")) {
      handleSellSubmit(e);
    } else if (e.target.matches("[data-bulk-form]")) {
      handleBulkSubmit(e);
    }
  });

  document.addEventListener("change", (e) => {
    if (e.target.id === "sortSelect") {
      findState.sort = e.target.value;
      renderFinds();
      renderFindsPage();
    }
    if (e.target.matches("[data-finds-sort]")) {
      findState.sort = e.target.value;
      renderFinds();
      renderFindsPage();
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeAll();
  });

  // menu
  const menuBtn = $("[data-menu-toggle]");
  const mobileNav = $("[data-mobile-nav]");
  function toggleMenu() {
    const open = menuBtn.getAttribute("aria-expanded") === "true";
    menuBtn.setAttribute("aria-expanded", String(!open));
    mobileNav.hidden = open;
  }
  function closeMenu() {
    if (!menuBtn) return;
    menuBtn.setAttribute("aria-expanded", "false");
    mobileNav.hidden = true;
  }
  mobileNav.addEventListener("click", (e) => {
    if (e.target.closest("a,button")) closeMenu();
  });

  // header shadow
  const header = $("#siteHeader");
  const onScroll = () =>
    header.classList.toggle("is-stuck", window.scrollY > 8);
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  window.addEventListener("hashchange", route);

  /* ---------- motion: one authored reveal, staggered within 0.05-0.10s ---------- */
  function initReveal() {
    if (!("IntersectionObserver" in window)) {
      $$(".product-card").forEach((c) => c.classList.add("is-in"));
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (!e.isIntersecting) return;
          e.target.classList.add("is-in");
          io.unobserve(e.target); // reveal once only
        });
      },
      { threshold: 0.06, rootMargin: "0px 0px -30px 0px" },
    );
    const armed = new WeakSet();
    function arm(node) {
      if (node.nodeType !== 1) return;
      const cards =
        node.matches && node.matches(".product-card")
          ? [node]
          : node.querySelectorAll
            ? node.querySelectorAll(".product-card")
            : [];
      cards.forEach((c, i) => {
        if (armed.has(c)) return;
        armed.add(c);
        c.style.setProperty("--i", String(Math.min(i, 7)));
        io.observe(c);
      });
    }
    arm(document.body);
    new MutationObserver((muts) =>
      muts.forEach((m) => m.addedNodes.forEach(arm)),
    ).observe(document.body, { childList: true, subtree: true });
  }

  function fillCatalogSelect(select, label, rows, valueOf, labelOf) {
    if (!select) return;
    const current = select.value;
    select.innerHTML =
      '<option value="">' + label + "</option>" +
      rows
        .map(
          (row) =>
            '<option value="' + esc(valueOf(row)) + '">' + esc(labelOf(row)) + "</option>",
        )
        .join("");
    select.value = current;
  }

  function loadCatalogFilters() {
    fetch(BROKER_URL + "/api/catalog/filters")
      .then((res) => {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then((data) => {
        fillCatalogSelect($("#catalog-seller"), "All sellers", data.sellers || [],
          (seller) => seller.seller_id, (seller) => seller.seller_name + " (" + seller.items + ")");
        fillCatalogSelect($("#catalog-island"), "All islands", data.islands || [],
          (island) => island.island, (island) => island.island + " (" + island.items + ")");
      })
      .catch(() => {});
  }

  /* ---------- seller catalog shelves ---------- */
  let catalogItems = [];
  let catalogCursor = null;
  let catalogTotal = 0;
  let catalogHistogram = [];
  let catalogPriceRange = null;

  function fillCatalogSelect(select, label, rows, valueOf, labelOf) {
    if (!select) return;
    const current = select.value;
    select.innerHTML =
      '<option value="">' + label + "</option>" +
      rows
        .map(
          (row) =>
            '<option value="' + esc(valueOf(row)) + '">' + esc(labelOf(row)) + "</option>",
        )
        .join("");
    select.value = current;
  }

  function renderCatalogHistogram() {
    const host = $("#catalog-histogram");
    if (!host) return;
    const max = Math.max(1, ...catalogHistogram.map((bucket) => bucket.count));
    host.innerHTML =
      catalogHistogram
        .filter((bucket) => bucket.count > 0)
        .map((bucket) => {
          const active =
            catalogPriceRange !== null &&
            String(catalogPriceRange.min) === String(bucket.min) &&
            (catalogPriceRange.max || "") === (bucket.max === null ? "" : String(bucket.max));
          return (
            '<button type="button" class="catalog-hist__row' + (active ? " is-active" : "") +
            '" data-min="' + bucket.min + '" data-max="' + (bucket.max === null ? "" : bucket.max) +
            '"><span class="catalog-hist__label">' + esc(bucket.label) +
            '</span><span class="catalog-hist__track"><span class="catalog-hist__fill" style="width:' +
            Math.round((bucket.count / max) * 100) + '%"></span></span>' +
            '<span class="catalog-hist__count">' + bucket.count + "</span></button>"
          );
        })
        .join("") || '<p class="live-panel__note">No priced items yet.</p>';
  }

  function loadCatalogFilters() {
    fetch(BROKER_URL + "/api/catalog/filters")
      .then((res) => {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then((data) => {
        fillCatalogSelect($("#catalog-seller"), "All sellers", data.sellers || [],
          (seller) => seller.seller_id, (seller) => seller.seller_name + " (" + seller.items + ")");
        fillCatalogSelect($("#catalog-island"), "All islands", data.islands || [],
          (island) => island.island, (island) => island.island + " (" + island.items + ")");
        catalogHistogram = data.price_histogram || [];
        renderCatalogHistogram();
      })
      .catch(() => {});
  }

  function updateCatalogMore() {
    const more = $("#catalog-more");
    const count = $("#catalog-count");
    if (count) {
      count.textContent = catalogTotal
        ? "Showing " + catalogItems.length + " of " + catalogTotal + " items"
        : "";
    }
    if (!more) return;
    more.hidden = catalogCursor === null;
    more.textContent = "Load more (" + catalogItems.length + " of " + catalogTotal + ")";
  }

  function renderCatalogShelves() {
    const host = $("#catalog-shelves");
    if (!host) return;
    const input = $("#catalog-filter");
    const query = ((input && input.value) || "").trim().toLowerCase();
    const items = catalogItems.filter(
      (item) =>
        !query ||
        [item.title, item.seller_name, item.island]
          .join(" ")
          .toLowerCase()
          .includes(query),
    );
    if (!items.length) {
      host.innerHTML =
        '<p class="live-panel__note">' +
        (catalogItems.length ? "No shelf items match." : "No catalog events yet.") +
        "</p>";
      return;
    }
    host.innerHTML = items
      .map(
        (item) =>
          '<a class="catalog-item" href="' + esc(item.url || "#") + '"' +
          (item.url ? "" : ' aria-disabled="true"') + ">" +
          '<span class="catalog-item__price' +
          (item.price_status === "not_listed" ? " is-unpriced" : "") + '">' +
          esc(item.price_label || "not listed") + "</span>" +
          '<span class="catalog-item__title">' + esc(item.title || "Untitled") + "</span>" +
          '<span class="catalog-item__seller">' + esc(item.seller_name || "Seller not stated") +
          " · " + esc(item.island || "island not stated") + "</span></a>",
      )
      .join("");
  }

  function loadCatalogShelves(append) {
    const host = $("#catalog-shelves");
    if (!host) return;
    const sellerSelect = $("#catalog-seller");
    const seller = (sellerSelect && sellerSelect.value) || "";
    const islandSelect = $("#catalog-island");
    const island = (islandSelect && islandSelect.value) || "";
    const priceSelect = $("#catalog-price");
    const preset = (priceSelect && priceSelect.value) || "";
    const [minPrice, maxPrice] = catalogPriceRange
      ? [catalogPriceRange.min, catalogPriceRange.max]
      : preset
        ? preset.split("-")
        : ["", ""];
    const cursor = append && catalogCursor ? catalogCursor : null;
    fetch(
      BROKER_URL + "/api/catalog?limit=8" +
        (cursor ? "&cursor=" + encodeURIComponent(cursor) : "&offset=0") +
        (seller ? "&seller=" + encodeURIComponent(seller) : "") +
        (island ? "&island=" + encodeURIComponent(island) : "") +
        (minPrice ? "&min_price=" + encodeURIComponent(minPrice) : "") +
        (maxPrice ? "&max_price=" + encodeURIComponent(maxPrice) : ""),
    )
      .then((res) => {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then((data) => {
        const items = data.items || [];
        catalogItems = append ? catalogItems.concat(items) : items;
        catalogCursor = data.next_cursor === undefined ? null : data.next_cursor;
        catalogTotal = data.total || catalogItems.length;
        renderCatalogShelves();
        updateCatalogMore();
      })
      .catch(() => {
        host.innerHTML = '<p class="live-panel__note">Catalog unavailable.</p>';
      });
  }

  /* ---------- boot ---------- */

  initReveal();
  fillSellForm();
  renderHome();
  renderCart();
  route();
  loadCatalogFilters();
  loadCatalogShelves(false);
  const catalogFilter = $("#catalog-filter");
  if (catalogFilter) catalogFilter.addEventListener("input", renderCatalogShelves);
  for (const id of ["#catalog-seller", "#catalog-island", "#catalog-price"]) {
    const select = $(id);
    if (select) {
      select.addEventListener("change", () => {
        if (id === "#catalog-price") {
          catalogPriceRange = null;
          renderCatalogHistogram();
        }
        loadCatalogShelves(false);
      });
    }
  }
  const catalogHistogramHost = $("#catalog-histogram");
  if (catalogHistogramHost) {
    catalogHistogramHost.addEventListener("click", (event) => {
      const row = event.target.closest("[data-min]");
      if (!row) return;
      const min = row.dataset.min;
      const max = row.dataset.max;
      const same = catalogPriceRange &&
        String(catalogPriceRange.min) === min &&
        (catalogPriceRange.max || "") === max;
      catalogPriceRange = same ? null : { min, max };
      const priceSelect = $("#catalog-price");
      if (priceSelect) priceSelect.value = "";
      renderCatalogHistogram();
      loadCatalogShelves(false);
    });
  }
  const catalogMore = $("#catalog-more");
  if (catalogMore) catalogMore.addEventListener("click", () => loadCatalogShelves(true));

  // QA hook for browser snapshots: ?demo=drawer|sell opens that panel on load.
  const demoPanel = new URLSearchParams(location.search).get("demo");
  if (demoPanel === "drawer") openCartDrawer();
  if (demoPanel === "sell") openSell();
})();
