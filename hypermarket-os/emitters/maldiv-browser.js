/* Mal.Div browser emitter — drop-in snippet for the static app (app/index.html).
 *
 * Why: Mal.Div runs on file:// / static hosting with localStorage listings, so the
 * browser is the only place sell-form/order events exist. This emitter queues them
 * offline-first (localStorage) and flushes to the hypermarket OS API when reachable,
 * each with a stable client_event_id (idempotent — retries never double-count).
 *
 * Usage: <script src="emitters/maldiv-browser.js"></script>
 * Then:  MalDivEmit('listing_created', {island:'MALE', category:'electronics', amount_mvr:2500, ref:listingId})
 *        MalDivEmit('order_placed',    {island:'HITHADHOO', category:'boats', amount_mvr:4500, ref:orderId})
 */
(function () {
  var Q = "maldiv.hyper.queue.v1";
  var scriptEl = document.currentScript;
  var ENDPOINT =
    window.MALDIV_HYPER_ENDPOINT ||
    (scriptEl && scriptEl.dataset && scriptEl.dataset.hyperEndpoint) ||
    "http://127.0.0.1:8104/events"; // deployed: set window.MALDIV_HYPER_ENDPOINT or data-hyper-endpoint on the script tag
  function queue() {
    try {
      return JSON.parse(localStorage.getItem(Q) || "[]");
    } catch (e) {
      return [];
    }
  }
  function save(q) {
    try {
      localStorage.setItem(Q, JSON.stringify(q));
    } catch (e) {
      /* private mode: drop */
    }
  }
  function uuid() {
    return (
      "web-" +
      Date.now().toString(36) +
      "-" +
      Math.random().toString(36).slice(2, 10)
    );
  }
  window.MalDivEmit = function (type, fields) {
    var ev = Object.assign(
      { client_event_id: uuid(), type: type },
      fields || {},
    );
    var q = queue();
    q.push(ev);
    save(q);
    flush();
    return ev.client_event_id;
  };
  function flush() {
    var q = queue();
    if (!q.length || !navigator.onLine) return;
    var ev = q[0];
    fetch(ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(ev),
    })
      .then(function (r) {
        if (r.ok) {
          q.shift();
          save(q);
          flush();
        }
      })
      .catch(function () {
        /* stay queued; next online event retries — idempotent by client_event_id */
      });
  }
  window.addEventListener("online", flush);
  document.addEventListener("DOMContentLoaded", flush);
})();
