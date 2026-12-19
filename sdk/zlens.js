/*!
 * zLens tracking SDK
 *
 * Usage:
 *   <script defer src="https://YOUR-ZLENS-HOST/zlens.js" data-site-id="zl_XXXXXXXXXXXX"></script>
 *
 * Custom events:
 *   zlens.track("signup", { plan: "pro" });            // from your own code
 *   <button data-zlens-event="cta_click">Buy</button>   // no-code: tracked on click
 *   <form data-zlens-event="contact_submit">…</form>    // no-code: tracked on submit
 *
 * Privacy: no cookies, no IP storage, no form values, no cross-site identifiers.
 * Safety:  every entry point is wrapped in try/catch so tracking can never break the page.
 */
(function () {
  "use strict";

  var SESSION_TIMEOUT_MS = 30 * 60 * 1000; // a session ends after 30 min of inactivity
  var MAX_QUEUE = 50;                      // events kept for retry if the server is unreachable
  var MAX_BATCH = 20;                      // must match the server's limit

  try {
    if (window.__zlens) return; // snippet pasted twice -> run once
    window.__zlens = true;

    var script =
      document.currentScript || document.querySelector("script[data-site-id]");
    var trackingId = script && script.getAttribute("data-site-id");
    if (!trackingId) {
      console.warn("[zLens] Missing data-site-id on the tracking script; nothing will be tracked.");
      return;
    }
    if (navigator.webdriver) return; // automated/headless browsers are not real visitors

    var endpoint =
      (script.getAttribute("data-api") || new URL(script.src).origin) + "/api/collect";

    // ------------------------------------------------------------------ storage helpers
    // localStorage can be blocked (private mode, strict settings). Fall back to memory:
    // tracking still works for this page, the visitor just looks "new" next time.
    var memory = {};
    function load(key) {
      try { return window.localStorage.getItem(key); } catch (e) { return memory[key] || null; }
    }
    function save(key, value) {
      try { window.localStorage.setItem(key, value); } catch (e) { memory[key] = value; }
    }

    function uuid() {
      if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
      var b = new Uint8Array(16);
      crypto.getRandomValues(b);
      b[6] = (b[6] & 0x0f) | 0x40;
      b[8] = (b[8] & 0x3f) | 0x80;
      var h = Array.prototype.map.call(b, function (x) { return (x + 256).toString(16).slice(1); }).join("");
      return h.slice(0, 8) + "-" + h.slice(8, 12) + "-" + h.slice(12, 16) + "-" + h.slice(16, 20) + "-" + h.slice(20);
    }

    // ------------------------------------------------------------------ identity
    // Visitor id: persistent and scoped to THIS site (key includes the tracking id).
    var VISITOR_KEY = "zl_vid_" + trackingId;
    var visitorId = load(VISITOR_KEY);
    if (!visitorId) { visitorId = uuid(); save(VISITOR_KEY, visitorId); }

    // Session: stored in localStorage (shared by all tabs, so 3 tabs = 1 session),
    // renewed on every event; a gap of more than 30 minutes starts a new session.
    var SESSION_KEY = "zl_sess_" + trackingId;
    function currentSessionId() {
      var now = Date.now();
      var s = null;
      try { s = JSON.parse(load(SESSION_KEY) || "null"); } catch (e) { s = null; }
      if (!s || !s.id || now - s.last > SESSION_TIMEOUT_MS) s = { id: uuid(), last: now };
      s.last = now;
      save(SESSION_KEY, JSON.stringify(s));
      return s.id;
    }

    // ------------------------------------------------------------------ transport
    var QUEUE_KEY = "zl_queue_" + trackingId;

    function body(events, sessionId) {
      return JSON.stringify({
        tracking_id: trackingId,
        visitor_id: visitorId,
        session_id: sessionId,
        events: events,
      });
    }

    function remember(events, sessionId) {
      // Server unreachable: keep a few events and resend on the next page load.
      try {
        var q = JSON.parse(load(QUEUE_KEY) || "[]");
        events.forEach(function (e) { q.push({ s: sessionId, e: e }); });
        save(QUEUE_KEY, JSON.stringify(q.slice(-MAX_QUEUE)));
      } catch (e) { /* ignore */ }
    }

    function send(events, sessionId, isUnloading) {
      var data = body(events, sessionId);
      // While the page is closing, sendBeacon is the most reliable delivery method.
      // text/plain is a "simple" CORS request: no extra preflight round-trip.
      if (isUnloading && navigator.sendBeacon) {
        try {
          if (navigator.sendBeacon(endpoint, new Blob([data], { type: "text/plain" }))) return;
        } catch (e) { /* fall through to fetch */ }
      }
      try {
        fetch(endpoint, {
          method: "POST",
          body: data,
          keepalive: true,
          credentials: "omit",
          headers: { "Content-Type": "text/plain" },
        }).then(function (res) {
          if (res.status >= 500) remember(events, sessionId); // 4xx = bad data, don't retry
        }).catch(function () { remember(events, sessionId); });
      } catch (e) { remember(events, sessionId); }
    }

    function flushQueue() {
      var q;
      try { q = JSON.parse(load(QUEUE_KEY) || "[]"); } catch (e) { q = []; }
      if (!q.length) return;
      save(QUEUE_KEY, "[]");
      var bySession = {};
      q.forEach(function (item) { (bySession[item.s] = bySession[item.s] || []).push(item.e); });
      Object.keys(bySession).forEach(function (sid) {
        var list = bySession[sid];
        for (var i = 0; i < list.length; i += MAX_BATCH) send(list.slice(i, i + MAX_BATCH), sid, false);
      });
    }

    function emit(event, isUnloading) {
      event.event_id = uuid(); // lets the server ignore duplicate deliveries
      event.url = event.url || location.href;
      event.client_ts = new Date().toISOString();
      send([event], currentSessionId(), isUnloading);
    }

    // ------------------------------------------------------------------ page views
    function pageKey() {
      // Same path + hash-route = same page (query-string changes are not new pages).
      var hashRoute = location.hash.indexOf("#/") === 0 ? location.hash : "";
      return location.pathname + hashRoute;
    }

    var page = null; // the page currently being viewed

    function scrollPercent() {
      var doc = document.documentElement;
      var scrollable = Math.max(doc.scrollHeight, document.body ? document.body.scrollHeight : 0);
      if (scrollable <= 0) return 100;
      var seen = (window.scrollY || doc.scrollTop || 0) + window.innerHeight;
      return Math.max(0, Math.min(100, Math.round((seen / scrollable) * 100)));
    }

    function startPage(referrer) {
      page = {
        id: uuid(),
        key: pageKey(),
        url: location.href,
        visibleMs: 0,
        visibleSince: document.visibilityState === "visible" ? Date.now() : null,
        maxScroll: scrollPercent(),
      };
      emit({
        type: "pageview",
        pageview_id: page.id,
        url: page.url,
        title: document.title || null,
        referrer: referrer || null,
        screen_width: window.screen ? window.screen.width : null,
      });
    }

    function pauseTimer() {
      if (page && page.visibleSince !== null) {
        page.visibleMs += Date.now() - page.visibleSince;
        page.visibleSince = null;
      }
    }

    // Sends the time actually spent looking at the page and how far it was scrolled.
    // May be sent more than once per page (each time the tab is hidden); the server
    // keeps the largest value per page view.
    function reportLeave(isUnloading) {
      if (!page) return;
      pauseTimer();
      emit({
        type: "leave",
        pageview_id: page.id,
        url: page.url,
        duration_ms: Math.round(page.visibleMs),
        scroll_depth: page.maxScroll,
      }, isUnloading);
    }

    var scrollScheduled = false;
    window.addEventListener("scroll", function () {
      if (scrollScheduled) return;
      scrollScheduled = true;
      requestAnimationFrame(function () {
        scrollScheduled = false;
        try { if (page) page.maxScroll = Math.max(page.maxScroll, scrollPercent()); } catch (e) { /* ignore */ }
      });
    }, { passive: true });

    document.addEventListener("visibilitychange", function () {
      try {
        if (document.visibilityState === "hidden") {
          // Tab hidden / browser minimised / page closing. Skip if pagehide already reported.
          if (page && page.visibleSince !== null) reportLeave(true);
        } else if (page && page.visibleSince === null) {
          page.visibleSince = Date.now();
        }
      } catch (e) { /* ignore */ }
    });
    window.addEventListener("pagehide", function () {
      try { if (page && page.visibleSince !== null) reportLeave(true); } catch (e) { /* ignore */ }
    });

    // ------------------------------------------------------------------ single-page apps
    function onRouteChange() {
      try {
        if (!page || pageKey() === page.key) return;
        var previousUrl = page.url;
        reportLeave(false);
        startPage(previousUrl);
      } catch (e) { /* ignore */ }
    }
    ["pushState", "replaceState"].forEach(function (method) {
      var original = history[method];
      if (typeof original !== "function") return;
      history[method] = function () {
        var result = original.apply(this, arguments);
        setTimeout(onRouteChange, 0);
        return result;
      };
    });
    window.addEventListener("popstate", onRouteChange);
    window.addEventListener("hashchange", onRouteChange);

    // ------------------------------------------------------------------ custom events
    function track(name, props) {
      try {
        if (typeof name !== "string" || !name) return;
        emit({ type: "custom", name: name.slice(0, 100), props: props || null, url: location.href });
      } catch (e) { /* ignore */ }
    }

    // No-code tracking. Only the event NAME is sent — never input values.
    document.addEventListener("click", function (ev) {
      try {
        var el = ev.target && ev.target.closest && ev.target.closest("[data-zlens-event]");
        if (el && el.tagName !== "FORM") track(el.getAttribute("data-zlens-event"));
      } catch (e) { /* ignore */ }
    }, true);
    document.addEventListener("submit", function (ev) {
      try {
        var form = ev.target;
        if (form && form.getAttribute && form.getAttribute("data-zlens-event")) {
          track(form.getAttribute("data-zlens-event"));
        }
      } catch (e) { /* ignore */ }
    }, true);

    window.zlens = { track: track };

    // ------------------------------------------------------------------ start
    flushQueue();
    startPage(document.referrer);
  } catch (e) {
    // Never let analytics break the host website.
    if (window.console) console.warn("[zLens] tracking disabled:", e);
  }
})();
