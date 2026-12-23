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
  var layoutButtons = root.querySelectorAll("[data-layout]");
  var makerSelect = root.querySelector(".idb-maker");
  // list view's column headings, from the first group, to head the search results too
  var listHead = root.querySelector(".idb-list-head");
  var listHeadHtml = listHead ? listHead.outerHTML : "";
  var LAYOUT_KEY = "instro-instruments-layout";

  var state = { q: "", drivers: new Set(), category: "", maker: "", view: "type", layout: "grid" };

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
    // one block per name (maker + model, and maker + each keyword), separators removed within it but kept between
    e._compact = [e.m + e.mo + e.cl].concat(e.kw.map(function (k) { return e.m + k; }))
      .map(function (s) { return s.toLowerCase().replace(/[^a-z0-9]/g, ""); }).join(" ");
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
    return (!state.drivers.size || state.drivers.has(e.t)) && (!state.category || e.c === state.category) &&
      (!state.maker || e.ms === state.maker);
  }

  // ---- render
  function esc(s) {
    return s.replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  // The keyword a search found the entry by, so "T7" explains why "LabJack T-series" is listed.
  function matchedKeyword(e, qs) {
    // a query token the entry's own name/model/etc. already matches doesn't count: that's not why a keyword is listed
    var own = [];
    Object.keys(e._tok).forEach(function (k) { if (k !== "kw") own = own.concat(e._tok[k]); });
    var startsWith = function (q) { return function (t) { return t.indexOf(q) === 0; }; };
    for (var i = 0; i < e.kw.length; i++) {
      var kt = tokens(e.kw[i]);
      var hit = qs.some(function (q) { return !own.some(startsWith(q)) && kt.some(startsWith(q)); });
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
      if (state.maker && e.ms !== state.maker) return;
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

  // Likewise each manufacturer in the dropdown, so filtering to a type shows which manufacturers make one.
  // A manufacturer with none left can't be picked, unless it is the one picked.
  function updateMakers(qs) {
    if (!makerSelect) return;
    var counts = {};
    var total = 0;
    entries.forEach(function (e) {
      if (state.drivers.size && !state.drivers.has(e.t)) return;
      if (state.category && e.c !== state.category) return;
      if (qs.length && !score(e, qs)) return;
      counts[e.ms] = (counts[e.ms] || 0) + 1;
      total++;
    });
    Array.prototype.forEach.call(makerSelect.options, function (o) {
      var n = o.value ? counts[o.value] || 0 : total;
      o.textContent = o.getAttribute("data-name") + " (" + n + ")";
      o.disabled = n === 0 && o.value !== state.maker && o.value !== "";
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
      results.innerHTML = (hits.length ? listHeadHtml : "") + hits.map(function (h) { return cardHtml(h.e, qs); }).join("");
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
    updateMakers(qs);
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
    var maker = p.get("maker") || "";
    state.maker = makerSelect && makerSelect.querySelector('option[value="' + CSS.escape(maker) + '"]') ? maker : "";
    // the layout is a preference: the URL wins (a shared link), else the last one picked here
    var saved = "";
    try { saved = localStorage.getItem(LAYOUT_KEY) || ""; } catch (err) { /* storage blocked */ }
    state.layout = (p.get("layout") || saved) === "list" ? "list" : "grid";
  }
  function writeUrl() {
    var p = new URLSearchParams();
    if (state.q) p.set("q", state.q);
    if (state.category) p.set("type", state.category);
    if (state.drivers.size) p.set("driver", Array.from(state.drivers).join(","));
    if (state.maker) p.set("maker", state.maker);
    if (state.view === "manufacturer") p.set("by", "manufacturer");
    if (state.layout === "list") p.set("layout", "list");
    var qs = p.toString();
    try { history.replaceState(null, "", location.pathname + (qs ? "?" + qs : "") + location.hash); } catch (err) { /* sandboxed */ }
  }
  function syncControls() {
    input.value = state.q;
    if (makerSelect) makerSelect.value = state.maker;
    driverChips.forEach(function (c) { c.setAttribute("aria-pressed", String(state.drivers.has(c.getAttribute("data-driver")))); });
    viewChips.forEach(function (c) { c.setAttribute("aria-pressed", String(c.getAttribute("data-view") === state.view)); });
    layoutButtons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-layout") === state.layout)); });
    root.setAttribute("data-layout", state.layout);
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
  // the toggle and the manufacturer filter need this script, so the page shows them only once the script runs
  var layoutGroup = root.querySelector(".idb-layout");
  if (layoutGroup) layoutGroup.hidden = false;
  if (makerSelect) {
    makerSelect.hidden = false;
    makerSelect.addEventListener("change", function () { state.maker = makerSelect.value; update(); });
  }
  layoutButtons.forEach(function (b) {
    b.addEventListener("click", function () {
      state.layout = b.getAttribute("data-layout");
      try { localStorage.setItem(LAYOUT_KEY, state.layout); } catch (err) { /* storage blocked */ }
      update();
    });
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
