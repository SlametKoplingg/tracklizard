/* Long Tail Claim Verifier — static feed renderer.
   Reads ./feed.json (a snapshot copied from the Kaggle kernel output).
   No live API calls are made from this page. */
(function () {
  "use strict";

  var API_BASE = "https://api.coingecko.com";
  var KERNEL_URL = "https://www.kaggle.com/code/slametkoplingg/long-tail-claim-verifier-v1";

  var METRIC_LABELS = {
    price_usd: "Live price",
    market_cap_usd: "Live market cap",
    price_change_24h_pct: "24h change",
    market_cap_rank: "Market cap rank"
  };

  // Feed verdict codes (Indonesian enum from the engine) -> English words
  // shown on the page. Class names and data-verdict keep the raw code.
  var VERDICT_LABELS = {
    BENAR: "TRUE",
    SALAH: "FALSE",
    MENYESATKAN: "MISLEADING",
    TIDAK_DAPAT_DIVERIFIKASI: "UNVERIFIABLE"
  };

  var state = { feed: null, filter: "ALL" };

  function $(id) { return document.getElementById(id); }

  function esc(s) {
    return String(s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function fmtMoney(n) {
    return "$" + Number(n).toLocaleString("en-US", { maximumFractionDigits: 2 });
  }

  function fmtBig(n) {
    var v = Number(n);
    if (v >= 1e12) return "$" + (v / 1e12).toFixed(2) + "T";
    if (v >= 1e9) return "$" + (v / 1e9).toFixed(2) + "B";
    if (v >= 1e6) return "$" + (v / 1e6).toFixed(2) + "M";
    return fmtMoney(v);
  }

  function fmtValue(metric, value) {
    if (value === null || value === undefined) return "–";
    if (typeof value === "string") return value === "up" ? "up" : value === "down" ? "down" : value;
    if (metric === "price_usd") return fmtMoney(value);
    if (metric === "market_cap_usd") return fmtBig(value);
    if (metric === "price_change_24h_pct") return Number(value).toFixed(2) + "%";
    if (metric === "market_cap_rank") return "#" + value;
    return String(value);
  }

  function fmtTimeWib(iso) {
    try {
      return new Date(iso).toLocaleString("en-US", {
        timeZone: "Asia/Jakarta",
        day: "numeric", month: "short", year: "numeric",
        hour: "2-digit", minute: "2-digit"
      }) + " WIB";
    } catch (e) {
      return iso;
    }
  }

  function apiCallUrl(call) {
    // "GET /api/v3/simple/price?ids=bitcoin&..." -> live public endpoint URL
    var path = String(call || "").replace(/^GET\s+/i, "").trim();
    if (path.indexOf("/api/v3/") === 0) return API_BASE + path;
    return null;
  }

  function evidenceHtml(v) {
    if (!v.evidence || v.evidence.length === 0) {
      return '<p class="no-evidence">No numeric evidence — this claim is a prediction or opinion, ' +
        'so it cannot be checked against live market data.</p>';
    }
    var rows = v.evidence.map(function (ev) {
      var label = METRIC_LABELS[ev.metric] || ev.metric;
      var url = apiCallUrl(ev.api_call);
      var callHtml = url
        ? '<code><a href="' + esc(url) + '" target="_blank" rel="noopener">' + esc(ev.api_call) + " ↗</a></code>"
        : "<code>" + esc(ev.api_call || "") + "</code>";
      return "<dl><dt>" + esc(label) + "</dt><dd>" + esc(fmtValue(ev.metric, ev.live_value)) + "</dd>" +
        "<dt>Claim</dt><dd>" + esc(fmtValue(ev.metric, ev.claimed_value)) + "</dd></dl>" + callHtml;
    }).join("");
    return '<div class="evidence"><h3>Evidence · ' + esc(v.evidence[0].source || "Data by Coingecko API") +
      "</h3>" + rows + "</div>";
  }

  function cardHtml(v) {
    var conf = Math.round((v.confidence || 0) * 100);
    return '<article class="card verdict-' + esc(v.verdict) + '" data-verdict="' + esc(v.verdict) + '">' +
      '<div class="card-top"><span class="card-id">' + esc(v.id) + '</span>' +
      '<span class="verdict-badge verdict-' + esc(v.verdict) + '">' + esc(VERDICT_LABELS[v.verdict] || v.verdict) + "</span></div>" +
      '<p class="card-claim">' + esc(v.claim) + "</p>" +
      '<div class="confidence">Confidence ' + conf + '%</div>' +
      '<div class="conf-bar" role="img" aria-label="Confidence ' + conf + ' percent">' +
      '<div class="conf-fill" style="width:' + conf + '%"></div></div>' +
      '<p class="card-expl">' + esc(v.explanation_en) + "</p>" +
      evidenceHtml(v) +
      '<p class="card-time">Checked ' + esc(fmtTimeWib(v.checked_at_utc)) + "</p>" +
      "</article>";
  }

  function renderStats(summary) {
    $("stat-total").textContent = summary.total;
    $("stat-benar").textContent = summary.benar;
    $("stat-salah").textContent = summary.salah;
    $("stat-menyesatkan").textContent = summary.menyesatkan;
    $("stat-tdv").textContent = summary.tidak_dapat_diverifikasi;
  }

  function renderCards() {
    var list = state.feed.verdicts.filter(function (v) {
      return state.filter === "ALL" || v.verdict === state.filter;
    });
    $("cards").innerHTML = list.map(cardHtml).join("");
    $("feed-empty").hidden = list.length !== 0;
  }

  function renderMeta(feed) {
    var mode = feed.api_mode === "public"
      ? "public mode (no API key)"
      : "mode " + feed.api_mode;
    $("feed-meta").textContent =
      "Feed from the latest Kaggle kernel run " + fmtTimeWib(feed.generated_at_utc) +
      " · " + mode + " · " + feed.api_calls_made.length + " CoinGecko API calls. " +
      "Prices may have changed since the check.";
  }

  function loadFeed() {
    return fetch("feed.json")
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (feed) {
        state.feed = feed;
        renderStats(feed.summary);
        renderMeta(feed);
        renderCards();
      })
      .catch(function (err) {
        $("feed-error").hidden = false;
        $("feed-meta").textContent = "Feed could not be loaded: " + err.message;
      });
  }

  // Filters
  document.querySelectorAll(".filter-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      document.querySelectorAll(".filter-btn").forEach(function (b) { b.classList.remove("active"); });
      btn.classList.add("active");
      state.filter = btn.getAttribute("data-filter");
      if (state.feed) renderCards();
    });
  });

  // Checker form — honest placeholder: live checking runs in the Kaggle kernel.
  $("check-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var input = $("claim-input").value.trim();
    var result = $("checker-result");
    if (!input) {
      result.hidden = false;
      result.querySelector("strong").textContent = "Paste a claim above first.";
      return;
    }
    result.hidden = false;
    result.querySelector("strong").textContent =
      "Live checking is not active on this static page yet.";
    result.querySelector("p").innerHTML =
      "Your claim (“" + esc(input.slice(0, 120)) + (input.length > 120 ? "…" : "") + "”) hasn't been checked yet. " +
      "Live verdicts run in the engine in the Kaggle kernel " +
      '(<a href="' + KERNEL_URL + '" target="_blank" rel="noopener">Long Tail Claim Verifier v1</a>), ' +
      "not in the browser. The feed below is from the latest kernel run.";
  });

  loadFeed();
})();

/* ===== Motion layer (append at end of app.js) ===== */
(function () {
  'use strict';
  var reduce = window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* --- 1. Staggered cards + animated confidence bars --- */
  var cardsEl = document.getElementById('cards');
  function enhanceCards() {
    var cards = cardsEl.querySelectorAll('.card');
    cards.forEach(function (card, i) {
      var idx = Math.min(i, 14);               // cap total stagger time
      card.style.setProperty('--i', idx);
      if (reduce) return;
      var fill = card.querySelector('.conf-fill');
      if (!fill) return;
      var target = fill.style.width || '0%';   // inline width from cardHtml()
      fill.style.transition = 'none';
      fill.style.width = '0%';
      void fill.offsetWidth;                   // force reflow
      fill.style.transition = '';              // back to CSS transition
      fill.style.transitionDelay = (idx * 70 + 250) + 'ms';
      requestAnimationFrame(function () { fill.style.width = target; });
    });
  }
  if (cardsEl) {
    new MutationObserver(enhanceCards).observe(cardsEl, { childList: true });
    enhanceCards(); // in case cards were already rendered
  }

  /* --- 2. Count-up stats --- */
  function countUp(el, to) {

    var dur = 1100, start = null;
    el._busy = true;
    el.dataset.done = String(to);
    function frame(ts) {
      if (start === null) start = ts;
      var p = Math.min((ts - start) / dur, 1);
      var eased = 1 - Math.pow(1 - p, 3);
      el.textContent = String(Math.round(to * eased));
      if (p < 1) { requestAnimationFrame(frame); }
      else { el._busy = false; }
    }
    requestAnimationFrame(frame);
  }
  ['stat-total', 'stat-benar', 'stat-salah', 'stat-menyesatkan', 'stat-tdv']
    .forEach(function (id) {
      var el = document.getElementById(id);
      if (!el) return;
      function onChange() {
        if (el._busy) return;
        var txt = el.textContent.trim();
        if (!/^\d+$/.test(txt) || el.dataset.done === txt) return;
        if (reduce) { el.dataset.done = txt; return; }
        countUp(el, parseInt(txt, 10));
      }
      new MutationObserver(onChange)
        .observe(el, { childList: true, characterData: true, subtree: true });
      onChange();
    });

  /* --- 3. Scroll reveal --- */
  var reveals = document.querySelectorAll('.reveal');
  if ('IntersectionObserver' in window && !reduce) {

    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
      });
    }, { threshold: 0.06, rootMargin: '0px 0px -40px 0px' });
    reveals.forEach(function (el) { io.observe(el); });
  } else {
    reveals.forEach(function (el) { el.classList.add('in'); });
  }
})();
