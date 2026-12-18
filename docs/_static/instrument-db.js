/* Search, filter, and regroup the instrument gallery on /instruments/. The page works without this: every card
   is in the HTML, and the type tiles link to their pages. Entries come from the JSON the build embeds (#idb-data). */
(function () {
  "use strict";

  var root = document.querySelector("[data-idb]");
  var dataEl = document.getElementById("idb-data");
  if (!root || !dataEl) return;

  var entries = JSON.parse(dataEl.textContent);
  var input = root.querySelector(".idb-search");
  var status = root.querySelector(".idb-status");
  var results = root.querySelector(".idb-results");
  var browses = root.querySelectorAll(".idb-browse");
  var items = root.querySelectorAll(".idb-card");
  var typeTiles = root.querySelectorAll(".idb-type");
  var driverChips = root.querySelectorAll("[data-driver]");
  var viewChips = root.querySelectorAll("[data-view]");

  var state = { q: "", drivers: new Set(), category: "", view: "type" };

  // ---- index: lowercase tokens, plus the name with separators removed ("keithley2400" matches "keithley 2400").
  // kw holds a page's optional keywords: models, families, and product names it covers ("T7", "cDAQ").
  function tokens(text) {
    return text.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  }
  entries.forEach(function (e) {
    e.kw = e.kw || [];
    var fields = { m: e.m, mo: e.mo, cl: e.cl, ct: e.ct, t: e.t, n: e.n, kw: e.kw.join(" ") };
    e._tok = {};
    e._all = [];
    Object.keys(fields).forEach(function (k) {
      e._tok[k] = tokens(fields[k]);
      e._all = e._all.concat(e._tok[k]);
    });
    e._compact = [e.m + e.mo + e.cl].concat(e.kw.map(function (k) { return e.m + k; })).join(" ")
      .toLowerCase().replace(/[^a-z0-9 ]/g, "");
    e._summary = e.s.toLowerCase();
  });

  // Edit distance <= 1 (insert, delete, substitute, or swap): enough for typos without false hits.
  function nearly(a, b) {
    if (a === b) return true;
    if (Math.abs(a.length - b.length) > 1) return false;
    var i = 0;
    while (i < a.length && i < b.length && a[i] === b[i]) i++;
    if (a.length === b.length) {
      return a.slice(i + 1) === b.slice(i + 1) ||
        (a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2));
    }
    return a.length > b.length ? a.slice(i + 1) === b.slice(i) : b.slice(i + 1) === a.slice(i);
  }

  // Score one query token against an entry; 0 means no match.
  function tokenScore(e, q) {
    var best = 0;
    for (var f in e._tok) {
      var weight = f === "mo" || f === "cl" || f === "kw" ? 1.2 : f === "m" ? 1.1 : 1;
      for (var i = 0; i < e._tok[f].length; i++) {
        var t = e._tok[f][i];
        if (t === q) best = Math.max(best, 100 * weight);
        else if (t.indexOf(q) === 0) best = Math.max(best, 60 * weight);
        else if (q.length >= 3 && t.indexOf(q) > 0) best = Math.max(best, 25 * weight);
        else if (q.length >= 4 && nearly(q, t.slice(0, q.length + 1))) best = Math.max(best, 12 * weight);
      }
    }
    if (!best && q.length >= 2 && e._compact.indexOf(q) >= 0) best = 20;
    if (!best && q.length >= 4 && e._summary.indexOf(q) >= 0) best = 8;
    return best;
  }

  function score(e, qs) {
    var total = 0;
    for (var i = 0; i < qs.length; i++) {
      var s = tokenScore(e, qs[i]);
      if (!s) return 0; // every word must match something
      total += s;
    }
    // the whole query as one string, for "2400" vs "keithley2400"
    if (qs.length > 1 && e._compact.indexOf(qs.join("")) >= 0) total += 40;
    return total;
  }

  function passesFilters(e) {
    return (!state.drivers.size || state.drivers.has(e.t)) && (!state.category || e.c === state.category);
  }

  // ---- render
  function esc(s) {
    return s.replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  // The keyword a search found the entry by, so "T7" explains why "LabJack T-series" is listed.
  function matchedKeyword(e, qs) {
    for (var i = 0; i < e.kw.length; i++) {
      var kt = tokens(e.kw[i]);
      var hit = qs.some(function (q) {
        return kt.some(function (t) { return t.indexOf(q) === 0; });
      });
      if (hit) return e.kw[i];
    }
    return "";
  }

  // The same card the build writes (render.py _card), for the ranked search results.
  function cardHtml(e, qs) {
    var kw = matchedKeyword(e, qs);
    var img = e.i
      ? '<span class="idb-card-img"><img src="' + esc(e.i) + '" alt="" loading="lazy" decoding="async"></span>'
      : '<span class="idb-card-img idb-noimg"><img src="' + esc(e.ic) + '" alt="" loading="lazy" decoding="async"></span>';
    return '<div class="idb-card">' + img + '<div class="idb-card-body"><a class="idb-card-link" href="' + esc(e.u) + '">' +
      '<span class="idb-card-maker">' + esc(e.m) + '</span><span class="idb-card-model">' + esc(e.mo) + "</span></a>" +
      '<span class="idb-card-meta"><span class="idb-card-type">' + esc(e.ct) + '</span><a class="idb-card-lib" href="' +
      esc(e.lu) + '" data-driver="' + esc(e.t) + '" title="Show the instruments with a ' + esc(e.t) + ' driver">' +
      esc(e.t) + "</a>" + (e.v ? '<span class="idb-card-sim">simulated</span>' : "") +
      (kw ? '<span class="idb-card-kw">covers ' + esc(kw) + "</span>" : "") + "</span></div></div>";
  }

  // Each type tile counts what the other filters and the search leave in its type.
  function updateTiles(qs) {
    var counts = {};
    entries.forEach(function (e) {
      if (state.drivers.size && !state.drivers.has(e.t)) return;
      if (qs.length && !score(e, qs)) return;
      counts[e.c] = (counts[e.c] || 0) + 1;
    });
    typeTiles.forEach(function (t) {
      var c = t.getAttribute("data-category");
      var n = counts[c] || 0;
      t.querySelector(".idb-type-count").textContent = n;
      t.setAttribute("aria-pressed", String(state.category === c));
      t.classList.toggle("is-empty", n === 0 && state.category !== c);
    });
  }

  function render() {
    var qs = tokens(state.q);
    var searching = qs.length > 0;
    var shown = 0;

    if (searching) {
      var hits = [];
      entries.forEach(function (e, i) {
        if (!passesFilters(e)) return;
        var s = score(e, qs);
        if (s) hits.push({ e: e, s: s, i: i });
      });
      hits.sort(function (a, b) { return b.s - a.s || a.i - b.i; });
      results.innerHTML = hits.map(function (h) { return cardHtml(h.e, qs); }).join("");
      shown = hits.length;
      status.textContent = shown ? shown + (shown === 1 ? " result" : " results") : 'No instruments match "' + state.q + '". Try a manufacturer or model number.';
    } else {
      var visible = 0;
      items.forEach(function (card) {
        card.hidden = !passesFilters(entries[+card.getAttribute("data-i")]);
      });
      root.querySelectorAll(".idb-group").forEach(function (g) {
        var any = g.querySelector(".idb-card:not([hidden])");
        g.hidden = !any;
      });
      // each instrument sits in one type group and one manufacturer group, so count one view
      entries.forEach(function (e) { if (passesFilters(e)) visible++; });
      shown = visible;
      status.textContent = shown + (shown === 1 ? " instrument" : " instruments");
    }

    updateTiles(qs);
    results.hidden = !searching;
    browses.forEach(function (b) {
      b.hidden = searching || b.getAttribute("data-group") !== state.view;
    });
  }

  // ---- state in the URL, so a search or filter can be shared
  function readUrl() {
    var p = new URLSearchParams(location.search);
    state.q = p.get("q") || "";
    state.category = p.get("type") || "";
    state.view = p.get("by") === "manufacturer" ? "manufacturer" : "type";
    state.drivers = new Set((p.get("driver") || "").split(",").filter(Boolean));
  }
  function writeUrl() {
    var p = new URLSearchParams();
    if (state.q) p.set("q", state.q);
    if (state.category) p.set("type", state.category);
    if (state.drivers.size) p.set("driver", Array.from(state.drivers).join(","));
    if (state.view === "manufacturer") p.set("by", "manufacturer");
    var qs = p.toString();
    try { history.replaceState(null, "", location.pathname + (qs ? "?" + qs : "") + location.hash); } catch (err) { /* sandboxed */ }
  }
  function syncControls() {
    input.value = state.q;
    driverChips.forEach(function (c) { c.setAttribute("aria-pressed", String(state.drivers.has(c.getAttribute("data-driver")))); });
    viewChips.forEach(function (c) { c.setAttribute("aria-pressed", String(c.getAttribute("data-view") === state.view)); });
  }
  function update() { syncControls(); render(); writeUrl(); }

  input.addEventListener("input", function () { state.q = input.value; update(); });
  // a type tile is a link to the type's page without JavaScript; with it, a toggle for that type's filter
  typeTiles.forEach(function (t) {
    t.addEventListener("click", function (ev) {
      ev.preventDefault();
      var c = t.getAttribute("data-category");
      state.category = state.category === c ? "" : c;
      update();
    });
  });
  driverChips.forEach(function (c) {
    c.addEventListener("click", function () {
      var d = c.getAttribute("data-driver");
      if (state.drivers.has(d)) state.drivers.delete(d); else state.drivers.add(d);
      update();
    });
  });
  viewChips.forEach(function (c) {
    c.addEventListener("click", function () { state.view = c.getAttribute("data-view"); update(); });
  });
  // a library tag on a card filters to that library (and clears the filter when it is the only one on), then brings
  // the filters into view; without JavaScript it is a link to the library's page
  // (in the capture phase, so no other script on the page sees a click that this one handles)
  root.addEventListener("click", function (ev) {
    var tag = ev.target.closest ? ev.target.closest(".idb-card-lib") : null;
    if (!tag) return;
    ev.preventDefault();
    ev.stopPropagation();
    var d = tag.getAttribute("data-driver");
    state.drivers = state.drivers.size === 1 && state.drivers.has(d) ? new Set() : new Set([d]);
    update();
    root.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  }, true);
  // "/" focuses the search, as on most docs sites
  document.addEventListener("keydown", function (ev) {
    var tag = (ev.target.tagName || "").toLowerCase();
    if (ev.key === "/" && tag !== "input" && tag !== "textarea" && tag !== "select" && !ev.metaKey && !ev.ctrlKey) {
      ev.preventDefault();
      input.focus();
    }
  });

  readUrl();
  update();
})();

/* Play a YouTube short in place: the page carries a thumbnail, and the player (from youtube-nocookie.com, which sets
   no cookies until it is played) is added on the first click. */
(function () {
  "use strict";
  document.querySelectorAll(".yt-short-frame[data-yt]").forEach(function (frame) {
    var button = frame.querySelector(".yt-short-play");
    if (!button) return;
    button.addEventListener("click", function () {
      var player = document.createElement("iframe");
      player.src = "https://www.youtube-nocookie.com/embed/" + encodeURIComponent(frame.getAttribute("data-yt")) +
        "?autoplay=1&rel=0&playsinline=1";
      player.title = frame.getAttribute("data-title") || "Video";
      player.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
      player.setAttribute("allowfullscreen", "");
      frame.replaceChildren(player);
    });
  });
})();
