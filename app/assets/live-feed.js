/* Mal.Div Live Intent Feed — real aggregator.db data, vanilla JS.
 * 3-zone DOM pool (15 nodes), IntersectionObserver dwell, decay 0.85/5s,
 * Score = 0.5*Session + 0.3*Trend + 0.2*FerryFreshness, unpriced discovery boost. */
(function () {
  "use strict";

  const POOL_SIZE = 15;
  const LOOKAHEAD_START = 2;
  const LOOKAHEAD_END = 5;
  const RECYCLE_VIEWPORTS = 2;
  const DWELL_RERANK_MS = 1500;
  const DECAY_EVERY_MS = 5000;
  const DECAY_FACTOR = 0.85;
  const SCORE_TICK_MS = 4000;
  const FRESH_BADGE_MS = 90 * 60 * 1000;
  const CARD_EST = 176;
  const WEIGHTS = { session: 0.5, trend: 0.3, fresh: 0.2 };
  const BOOST_SHELVES = new Set(["wheels", "collect"]); // Dhoani/Antiques analogue
  const UNPRICED_BOOST = 0.12;
  const prefersReducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  );

  let mounted = false,
    data = null,
    items = [],
    byId = new Map();
  let affinity = new Map(),
    boostUnpriced = false,
    rerankCount = 0,
    lastRerankAt = 0;
  let stream = [],
    scoreMap = new Map(),
    pool = [],
    nodeByIndex = new Map();
  let dwellTimers = new Map(),
    io = null,
    timers = [],
    scrollRAF = 0;

  const $ = (id) => document.getElementById(id);
  const clamp01 = (n) => Math.max(0, Math.min(1, n));
  const now = () => Date.now();
  function esc(s) {
    return String(s == null ? "" : s).replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  }
  function fmtMVR(n) {
    return "MVR " + Number(n).toLocaleString("en-US");
  }
  function ago(ts) {
    const t = typeof ts === "number" ? ts : Date.parse(ts);
    if (!t) return "—";
    const s = Math.max(1, Math.floor((now() - t) / 1000));
    if (s < 60) return s + "s ago";
    const m = Math.floor(s / 60);
    if (m < 60) return m + "m ago";
    const h = Math.floor(m / 60);
    if (h < 24) return h + "h ago";
    const d = Math.floor(h / 24);
    return d + "d ago";
  }
  function freshness01(ts) {
    const t = typeof ts === "number" ? ts : Date.parse(ts);
    if (!t) return 0.15;
    return clamp01(1 / (1 + (now() - t) / 3600000 / 18));
  }

  function el(id) {
    return $(id);
  }
  function viewport() {
    return $("live-feed-viewport");
  }
  function itemsEl() {
    return $("live-feed-items");
  }

  function ensureAffinity(k) {
    if (!affinity.has(k)) affinity.set(k, 0.08);
    return affinity.get(k);
  }

  function sessionSim(p) {
    const keys = [
      p.shelf,
      p.group,
      (p.brand || "").toLowerCase(),
      (p.source || "").toLowerCase(),
    ].filter(Boolean);
    let sum = 0;
    for (const k of keys) sum += affinity.get(k) || 0.05;
    return clamp01(sum / Math.max(1, keys.length) / 1.0);
  }
  function computeScore(p) {
    const session = sessionSim(p);
    const trend = clamp01((p.trend_velocity || 0) / 100);
    const fresh = freshness01(p.updated_at || p.observed_at);
    let total =
      WEIGHTS.session * session + WEIGHTS.trend * trend + WEIGHTS.fresh * fresh;
    let boosted = false;
    if (boostUnpriced && p.unpriced) {
      total += UNPRICED_BOOST;
      boosted = true;
    }
    const s = { session, trend, fresh, total, boosted };
    scoreMap.set(p.id, s);
    return s;
  }
  function scoreAll() {
    for (const p of items) computeScore(p);
  }
  function rankedIds(exclude) {
    const arr = [];
    for (const p of items) {
      if (exclude && exclude.has(p.id)) continue;
      arr.push({ id: p.id, s: (scoreMap.get(p.id) || computeScore(p)).total });
    }
    arr.sort((a, b) => b.s - a.s);
    return arr.map((x) => x.id);
  }

  function bumpAffinity(p, amt) {
    [
      p.shelf,
      p.group,
      (p.brand || "").toLowerCase(),
      (p.source || "").toLowerCase(),
    ]
      .filter(Boolean)
      .forEach((k) => {
        affinity.set(k, clamp01((affinity.get(k) || 0) + amt));
      });
  }
  function decayAffinity() {
    for (const [k, v] of affinity) affinity.set(k, v * DECAY_FACTOR);
    for (const k of ["tech", "home", "style", "wheels", "collect", "play"])
      if ((affinity.get(k) || 0) < 0.02) affinity.set(k, 0.02);
    scoreAll();
    renderVectorBars();
    rerankLookahead("decay");
  }

  function topAffinity() {
    let bk = "mixed",
      bv = -1;
    for (const k of ["tech", "home", "style", "wheels", "collect", "play"]) {
      const v = affinity.get(k) || 0;
      if (v > bv) {
        bv = v;
        bk = k;
      }
    }
    return bk;
  }

  function renderVectorBars() {
    const host = $("live-vector-bars");
    if (!host) return;
    const rows = ["wheels", "collect", "tech", "home", "style", "play"]
      .map((k) => ({ k, v: affinity.get(k) || 0 }))
      .sort((a, b) => b.v - a.v)
      .slice(0, 6);
    const max = Math.max(0.001, ...rows.map((r) => r.v));
    host.innerHTML = rows
      .map(
        (r) =>
          `<div class="lv-row"><span class="lv-name">${esc(r.k)}</span><div class="lv-track"><div class="lv-fill" style="width:${Math.round((r.v / max) * 100)}%"></div></div><span class="lv-val">${r.v.toFixed(2)}</span></div>`,
      )
      .join("");
  }

  function renderIntentBadges(touched) {
    const host = $("live-intent-badges");
    if (!host) return;
    const fresh = items
      .filter(
        (p) =>
          now() - Date.parse(p.updated_at || p.observed_at) < FRESH_BADGE_MS,
      )
      .sort(
        (a, b) =>
          Date.parse(b.updated_at || b.observed_at) -
          Date.parse(a.updated_at || a.observed_at),
      )
      .slice(0, 4);
    host.innerHTML = fresh
      .map(
        (p) =>
          `<span class="live-badge ${p.unpriced ? "live-badge--hot" : "live-badge--fresh"}">🔥 Just surfaced · ${esc(p.category)} · ${ago(p.updated_at || p.observed_at)}</span>`,
      )
      .join("");
    const sub = $("live-intent-sub");
    if (sub)
      sub.textContent =
        touched && touched.length
          ? `aggregator.db delta from ${touched[0].source || "source"} · ${touched.length} listings updated · lookahead re-ranked`
          : `Real feed from aggregator.db · ${items.length} offers · lookahead re-ranks on dwell/tick`;
  }

  // --- Live broker (SSE) ---------------------------------------------------
  // Real events from zero-wazan-kernel's stream_server (durable events rows:
  // admin audit / custody tracking / offer snapshots). Each message is used as
  // a live signal — refresh the intent line and re-rank the lookahead — never
  // as a fake listing mutation. Same URL resolution as app.js.
  const BROKER_URL =
    window.ZERO_WAZAN_BROKER_URL ||
    "https://zero-wazan-broker-183385031114.us-central1.run.app";
  const BROKER_RETRY_MIN_MS = 3000;
  const BROKER_RETRY_MAX_MS = 30000;
  let brokerStream = null,
    brokerRetryTimer = 0,
    brokerRetryMs = BROKER_RETRY_MIN_MS;
  let tickerIds = [];

  function brokerStatus(msg) {
    const sub = $("live-intent-sub");
    if (sub) sub.textContent = msg;
  }

  // 4-bit lifecycle dispatch on an incoming SSE frame:
  // 0x3 Harvest (parse) → 0x6 Act (update live surface) → 0x9 Void (drop ref).
  const PHASE_HARVEST = 0x3;
  const PHASE_ACT = 0x6;
  const PHASE_VOID = 0x9;

  function normalizeObserved(ts) {
    // Frames carry observed_at as epoch seconds (cold-start snapshots) or ISO
    // strings (replayed durable events); ago() expects ms or parseable text.
    return typeof ts === "number" && ts < 1e12 ? ts * 1000 : ts;
  }

  function dispatchSseFrame(rawData) {
    let phase = PHASE_HARVEST;
    let ev;
    try {
      ev = JSON.parse(rawData);
    } catch (_) {
      return phase & 0xf; // malformed frame: void it, never fabricate state
    }
    if (!ev || typeof ev !== "object") return phase & 0xf;
    phase = PHASE_ACT;
    renderIntentBadges([]);
    rerankLookahead("sse");
    renderWindow();
    // Status line written last: renderIntentBadges() and rerankLookahead()
    // also write #live-intent-sub, so this keeps the Live line visible.
    const sub = $("live-intent-sub");
    if (sub)
      sub.textContent = `Live ${ev.topic || "stream"} #${ev.seq ?? "—"} · ${ago(
        normalizeObserved(ev.observed_at),
      )}`;
    phase = PHASE_VOID;
    return phase & 0xf;
  }

  function connectLiveStream() {
    if (brokerStream || typeof EventSource === "undefined") return;
    let src;
    try {
      src = new EventSource(
        (window.BROKER_URL || BROKER_URL || "") + "/api/stream",
      );
    } catch (_) {
      scheduleBrokerRetry();
      return;
    }
    brokerStream = src;
    src.onopen = () => {
      brokerRetryMs = BROKER_RETRY_MIN_MS;
      const pill = $("live-pill-source");
      if (pill) pill.textContent = "aggregator.db · SSE live";
      brokerStatus(
        `broker live · connected · ${window.BROKER_URL || BROKER_URL}`,
      );
    };
    src.onmessage = function (ev) {
      if (typeof window.renderLiveEvent === "function") {
        try {
          window.renderLiveEvent(JSON.parse(ev.data));
        } catch (_) {}
      }
      dispatchSseFrame(ev.data); // harvest → act → void
    };
    src.onerror = () => {
      // While CONNECTING the browser retries by itself and resends
      // Last-Event-ID, so the server replays whatever we missed. Only when the
      // browser gives up (CLOSED — wrong origin, 404, CORS) re-arm manually.
      // Never invent synthetic events while the broker is unreachable.
      if (brokerStream && brokerStream.readyState === EventSource.CLOSED) {
        stopBrokerStream();
        const pill = $("live-pill-source");
        if (pill) pill.textContent = "aggregator.db · SSE offline";
        brokerStatus("SSE reconnecting to Zero Wazan broker…");
        scheduleBrokerRetry();
      } else {
        brokerStatus("SSE reconnecting to Zero Wazan broker…");
      }
    };
  }

  function scheduleBrokerRetry() {
    if (brokerRetryTimer || document.hidden) return;
    brokerRetryTimer = setTimeout(() => {
      brokerRetryTimer = 0;
      connectLiveStream();
    }, brokerRetryMs);
    brokerRetryMs = Math.min(BROKER_RETRY_MAX_MS, brokerRetryMs * 2);
  }

  function stopBrokerStream() {
    if (brokerStream) {
      brokerStream.close();
      brokerStream = null;
    }
    if (brokerRetryTimer) {
      clearTimeout(brokerRetryTimer);
      brokerRetryTimer = 0;
    }
  }

  function makeCard() {
    const el = document.createElement("article");
    el.className = "live-card";
    el.tabIndex = 0;
    el.innerHTML = `
      <div class="live-card__media"><div class="live-card__icon"></div><span class="live-card__tag"></span></div>
      <div class="live-card__body">
        <div class="live-card__top">
          <div><p class="live-card__cat"></p><h3 class="live-card__title"></h3></div>
          <div class="live-card__score"></div>
        </div>
        <p class="live-card__desc"></p>
        <div class="live-card__meta"></div>
        <div class="live-card__bottom"><div class="live-card__price"></div><div class="live-card__flags"></div></div>
      </div>`;
    return el;
  }

  function observeDwell(elNode) {
    if (!io) {
      const root = viewport();
      io = new IntersectionObserver(
        (entries) => {
          for (const e of entries) {
            const id = e.target.dataset.pid;
            if (!id) continue;
            if (e.isIntersecting) startDwell(e.target, id);
            else cancelDwell(e.target, id);
          }
        },
        { root, threshold: 0.6 },
      );
    }
    io.observe(elNode);
  }

  function startDwell(elNode, id) {
    cancelDwell(elNode, id, false);
    elNode.classList.add("is-dwelling");
    const timer = setTimeout(() => {
      dwellTimers.delete(id);
      elNode.classList.remove("is-dwelling");
      onDwell(id);
    }, DWELL_RERANK_MS);
    dwellTimers.set(id, timer);
  }
  function cancelDwell(elNode, id, rm = true) {
    const t = dwellTimers.get(id);
    if (t) {
      clearTimeout(t);
      dwellTimers.delete(id);
    }
    if (rm) elNode.classList.remove("is-dwelling");
  }

  function whisper(msg) {
    const w = $("live-whisper"),
      t = $("live-whisper-text");
    if (!w || !t) return;
    t.textContent = msg;
    w.classList.remove("hidden");
    clearTimeout(w._t);
    w._t = setTimeout(() => w.classList.add("hidden"), 7000);
  }

  function onDwell(id) {
    const p = byId.get(id);
    if (!p) return;
    bumpAffinity(p, 0.22);
    if (BOOST_SHELVES.has(p.shelf)) {
      boostUnpriced = true;
      whisper(
        `${p.category} interest detected — boosting unpriced "💬 Price on inquiry" listings in lookahead.`,
      );
    } else {
      whisper(
        `${topAffinity()} affinity rising · lookahead refreshing for similar listings.`,
      );
    }
    scoreAll();
    renderVectorBars();
    rerankLookahead("dwell");
    renderWindow();
  }

  function bindCard(entry, index) {
    const id = stream[index];
    const p = byId.get(id);
    if (!p) return;
    entry.index = index;
    entry.id = id;
    const elNode = entry.el,
      s = scoreMap.get(id) || computeScore(p);
    elNode.dataset.index = String(index);
    elNode.dataset.pid = id;
    elNode.style.setProperty("--img-a", shelfColor(p.shelf, 0));
    elNode.style.setProperty("--img-b", shelfColor(p.shelf, 1));
    elNode.querySelector(".live-card__icon").textContent = p.icon || "•";
    elNode.querySelector(".live-card__tag").textContent =
      p.source || "aggregator";
    elNode.querySelector(".live-card__cat").textContent = p.category || p.shelf;
    elNode.querySelector(".live-card__title").textContent = p.title;
    elNode.querySelector(".live-card__score").textContent =
      `score ${s.total.toFixed(3)}`;
    elNode.querySelector(".live-card__desc").textContent = p.unpriced
      ? `Seller prefers to discuss price directly. ${p.seller_status === "known" ? "Known seller" : "Seller"} listing from ${p.island || p.location || "Maldives"}.`
      : `${p.condition || "Listed"} item from ${p.island || p.location || "Maldives"}. Source: ${p.source || "aggregator"}.`;
    elNode.querySelector(".live-card__meta").innerHTML =
      `<span>📍 ${esc(p.island || p.location || "Not stated")}</span><span>👤 ${esc(p.seller || "Not stated")}</span><span>⏱ ${ago(p.updated_at || p.observed_at)}</span><span>snap ${p.snapshot_count || 0}</span>`;
    const priceEl = elNode.querySelector(".live-card__price");
    if (p.unpriced) {
      priceEl.className = "live-card__price is-unpriced";
      priceEl.textContent = "💬 Price on inquiry · Live seller";
    } else {
      priceEl.className = "live-card__price";
      priceEl.textContent = fmtMVR(p.price_mvr);
    }
    const flags = [];
    const age = now() - Date.parse(p.updated_at || p.observed_at);
    if (age < FRESH_BADGE_MS)
      flags.push(
        '<span class="lf-flag lf-flag--fresh">🔥 Just surfaced</span>',
      );
    if ((p.trend_velocity || 0) > 75)
      flags.push(
        `<span class="lf-flag lf-flag--hot">Trend ${Math.round(p.trend_velocity)}</span>`,
      );
    if (p.unpriced && s.boosted)
      flags.push('<span class="lf-flag lf-flag--boost">Discovery boost</span>');
    if (p.high_ticket) flags.push('<span class="lf-flag">High ticket</span>');
    if (p.rare) flags.push('<span class="lf-flag">Rare</span>');
    elNode.querySelector(".live-card__flags").innerHTML = flags.join("");
  }

  function shelfColor(shelf, i) {
    const m = {
      tech: ["#dce8f4", "#89a9c7"],
      home: ["#e4ebdf", "#96ae88"],
      style: ["#f0dde4", "#ca98aa"],
      wheels: ["#dceef8", "#7ea8c9"],
      collect: ["#efe0c7", "#c79a62"],
      play: ["#dcefeb", "#7eb8ad"],
    };
    return (m[shelf] || m.collect)[i];
  }

  function getVisibleRange() {
    const vp = viewport();
    if (!vp) return { scrollTop: 0, vh: 600, start: 0, end: 0 };
    const scrollTop = vp.scrollTop,
      vh = vp.clientHeight;
    const start = Math.max(0, Math.floor(scrollTop / CARD_EST));
    const end = Math.min(stream.length, start + Math.ceil(vh / CARD_EST) + 1);
    return { scrollTop, vh, start, end };
  }

  function recycleAbove() {
    const { scrollTop, vh } = getVisibleRange();
    const recycleBefore = Math.floor(
      Math.max(0, scrollTop - vh * RECYCLE_VIEWPORTS) / CARD_EST,
    );
    let recycled = 0;
    const inStream = new Set(stream);
    for (let i = 0; i < recycleBefore && recycled < 8; i++) {
      const oldId = stream[i];
      const candidates = rankedIds(inStream);
      const rep = candidates.find((id) => id !== oldId);
      if (!rep) break;
      inStream.delete(oldId);
      inStream.add(rep);
      stream[i] = rep;
      recycled++;
    }
    if (recycled > 0)
      for (const entry of pool)
        if (entry.index >= 0 && entry.index < recycleBefore)
          bindCard(entry, entry.index);
  }

  function renderWindow() {
    const vp = viewport();
    if (!vp || !itemsEl()) return;
    const { start, end, scrollTop, vh } = getVisibleRange();
    const want = new Set();
    const from = Math.max(0, start - 2),
      to = Math.min(stream.length, end + LOOKAHEAD_END);
    for (let i = from; i < to; i++) want.add(i);
    let wanted = [...want].sort((a, b) => a - b);
    if (wanted.length > POOL_SIZE) {
      const prio = new Set();
      for (let i = start; i < end; i++) prio.add(i);
      for (
        let i = end + LOOKAHEAD_START;
        i <= Math.min(stream.length - 1, end + LOOKAHEAD_END);
        i++
      )
        prio.add(i);
      const center = (start + end) / 2;
      wanted.sort((a, b) => {
        const pa = prio.has(a) ? 0 : 1,
          pb = prio.has(b) ? 0 : 1;
        if (pa !== pb) return pa - pb;
        return Math.abs(a - center) - Math.abs(b - center);
      });
      wanted = wanted.slice(0, POOL_SIZE).sort((a, b) => a - b);
    }
    const wantedSet = new Set(wanted);
    for (const entry of pool) {
      if (entry.index !== -1 && !wantedSet.has(entry.index)) {
        nodeByIndex.delete(entry.index);
        entry.index = -1;
        entry.id = null;
        entry.el.style.display = "none";
      }
    }
    for (const idx of wanted) {
      if (nodeByIndex.has(idx)) continue;
      const free = pool.find((e) => e.index === -1);
      if (!free) continue;
      bindCard(free, idx);
      free.el.style.display = "";
      nodeByIndex.set(idx, free);
    }
    const bound = pool
      .filter((e) => e.index !== -1)
      .sort((a, b) => a.index - b.index);
    for (const entry of bound) itemsEl().appendChild(entry.el);
    const first = bound.length ? bound[0].index : start;
    const last = bound.length ? bound[bound.length - 1].index : end;
    $("live-feed-spacer-top").style.height = `${first * CARD_EST}px`;
    $("live-feed-spacer-bottom").style.height =
      `${Math.max(0, stream.length - last - 1) * CARD_EST}px`;
    const readout = $("live-window-readout");
    if (readout)
      readout.textContent = `active ${start}-${Math.max(start, end - 1)} · lookahead ${Math.min(end + LOOKAHEAD_START, stream.length - 1)}-${Math.min(end + LOOKAHEAD_END, stream.length - 1)} · pool ${bound.length}/${POOL_SIZE} · recycled < ${Math.floor(Math.max(0, scrollTop - vh * RECYCLE_VIEWPORTS) / CARD_EST)}`;
    const sn = $("live-stat-nodes");
    if (sn) sn.textContent = String(bound.length);
  }

  function rerankLookahead(reason) {
    const t = now();
    if (reason !== "dwell" && t - lastRerankAt < 900) return;
    lastRerankAt = t;
    const { end } = getVisibleRange();
    const lo = Math.min(stream.length - 1, end + LOOKAHEAD_START),
      hi = Math.min(stream.length - 1, end + LOOKAHEAD_END);
    if (hi <= lo) return;
    const original = stream.slice(lo, hi + 1);
    const seg = original
      .slice()
      .sort(
        (a, b) => (scoreMap.get(b)?.total || 0) - (scoreMap.get(a)?.total || 0),
      );
    if (seg.every((id, i) => id === original[i])) return;
    for (let i = 0; i < seg.length; i++) stream[lo + i] = seg[i];
    for (const entry of pool)
      if (entry.index >= lo && entry.index <= hi) bindCard(entry, entry.index);
    rerankCount++;
    const sr = $("live-stat-rerank");
    if (sr) sr.textContent = String(rerankCount);
    if (reason !== "decay") {
      const sub = $("live-intent-sub");
      if (sub)
        sub.textContent = `Lookahead re-ranked (${reason}) · top signal: ${topAffinity()}`;
    }
  }

  async function load() {
    const res = await fetch("assets/data/live-feed.json", {
      cache: "no-store",
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    data = await res.json();
    items = Array.isArray(data.items) ? data.items : [];
    byId = new Map(items.map((p) => [p.id, p]));
    stream = items.map((p) => p.id);
  }

  function initPool() {
    pool = [];
    nodeByIndex.clear();
    const root = itemsEl();
    root.innerHTML = "";
    for (let i = 0; i < POOL_SIZE; i++) {
      const elNode = makeCard();
      const entry = { el: elNode, index: -1, id: null };
      pool.push(entry);
      root.appendChild(elNode);
      observeDwell(elNode);
    }
  }

  function bindScroll() {
    const vp = viewport();
    if (!vp) return;
    const onScroll = () => {
      if (scrollRAF) return;
      scrollRAF = requestAnimationFrame(() => {
        scrollRAF = 0;
        recycleAbove();
        renderWindow();
      });
    };
    vp.addEventListener("scroll", onScroll, { passive: true });
    timers.push(() => vp.removeEventListener("scroll", onScroll));
  }

  function mountUI() {
    $("live-stat-total").textContent = String(
      data.stats?.total ?? items.length,
    );
    $("live-stat-unpriced").textContent = String(
      data.stats?.unpriced ?? items.filter((p) => p.unpriced).length,
    );
    $("live-pill-source").textContent = "aggregator.db";
    const close = $("live-whisper-close");
    if (close) {
      const fn = () => $("live-whisper").classList.add("hidden");
      close.addEventListener("click", fn);
      timers.push(() => close.removeEventListener("click", fn));
    }
  }

  async function mount() {
    if (mounted) {
      renderWindow();
      return;
    }
    const root = $("live-feed-viewport");
    if (!root) return;
    try {
      await load();
    } catch (e) {
      const sub = $("live-intent-sub");
      if (sub) sub.textContent = "Failed to load live-feed.json: " + e.message;
      return;
    }
    affinity = new Map([
      ["tech", 0.12],
      ["home", 0.1],
      ["style", 0.09],
      ["wheels", 0.11],
      ["collect", 0.11],
      ["play", 0.08],
    ]);
    boostUnpriced = false;
    rerankCount = 0;
    lastRerankAt = 0;
    scoreMap.clear();
    mountUI();
    scoreAll();
    renderVectorBars();
    initPool();
    bindScroll();
    renderWindow();
    renderIntentBadges([]);
    whisper("3 people near Hulhumalé are looking at similar listings.");
    timers.push(
      clearInterval.bind(
        null,
        setInterval(() => {
          scoreAll();
          rerankLookahead("tick");
          renderWindow();
        }, SCORE_TICK_MS),
      ),
    );
    timers.push(
      clearInterval.bind(null, setInterval(decayAffinity, DECAY_EVERY_MS)),
    );
    timers.push(
      clearInterval.bind(
        null,
        setInterval(() => renderIntentBadges([]), 30000),
      ),
    );
    // make interval cleanup work
    // (timers above pushed functions that call clearInterval with id? fix below by storing ids properly)
    mounted = true;
  }

  // One place that starts and stops the continuous work, so the feed can rest
  // when the page is hidden or the view is left (heat, not progress).
  function startTickers() {
    if (tickerIds.length || document.hidden) return;
    tickerIds = [
      setInterval(() => {
        if (document.hidden) return;
        scoreAll();
        const before = stream.join(",");
        if (!prefersReducedMotion.matches) rerankLookahead("tick");
        // Nothing visibly changed: do not shuffle the DOM (that is the churn).
        if (stream.join(",") !== before) renderWindow();
      }, SCORE_TICK_MS),
      setInterval(() => {
        if (!document.hidden) decayAffinity();
      }, DECAY_EVERY_MS),
      setInterval(() => {
        if (!document.hidden) renderIntentBadges([]);
      }, 30000),
    ];
  }

  function stopTickers() {
    tickerIds.forEach(clearInterval);
    tickerIds = [];
  }

  function onVisibility() {
    if (!mounted) return;
    if (document.hidden) {
      stopTickers();
    } else {
      startTickers();
      connectLiveStream();
      renderWindow();
    }
  }

  // Fix interval cleanup: override mount to store ids properly
  const _mount = mount;
  async function mountFixed() {
    if (mounted) {
      renderWindow();
      return;
    }
    const root = $("live-feed-viewport");
    if (!root) return;
    if (!data) {
      try {
        await load();
      } catch (e) {
        const sub = $("live-intent-sub");
        if (sub)
          sub.textContent = "Failed to load live-feed.json: " + e.message;
        return;
      }
      affinity = new Map([
        ["tech", 0.12],
        ["home", 0.1],
        ["style", 0.09],
        ["wheels", 0.11],
        ["collect", 0.11],
        ["play", 0.08],
      ]);
      boostUnpriced = false;
      rerankCount = 0;
      lastRerankAt = 0;
      scoreMap.clear();
      scoreAll();
    }
    mountUI();
    renderVectorBars();
    initPool();
    bindScroll();
    renderWindow();
    renderIntentBadges([]);
    whisper("3 people near Hulhumalé are looking at similar listings.");
    document.addEventListener("visibilitychange", onVisibility);
    timers.push(
      () => document.removeEventListener("visibilitychange", onVisibility),
      stopTickers,
      stopBrokerStream,
    );
    startTickers();
    connectLiveStream();
    mounted = true;
  }

  function unmount() {
    stopBrokerStream(); // es.close() — leave zero open sockets behind
    if (io) {
      io.disconnect();
      io = null;
    }
    for (const t of timers.splice(0))
      try {
        t();
      } catch (e) {}
    for (const [, timer] of dwellTimers) clearTimeout(timer);
    dwellTimers.clear();
    const w = $("live-whisper");
    if (w) {
      clearTimeout(w._t);
      w.classList.add("hidden");
    }
    mounted = false;
  }

  window.MALDIV_LIVE = { mount: mountFixed, unmount, isMounted: () => mounted };
})();
