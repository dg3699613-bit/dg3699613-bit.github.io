/* PrimeFeed Phase 2 — static search over the build-time index
   (/assets/search/<lang>.json). Keyword match over title+summary, with
   category / state / district / date filters. Recent searches are kept in
   localStorage only. */
(function () {
  "use strict";
  var lang = document.documentElement.lang || "hi";
  var status = document.getElementById("search-status");
  var results = document.getElementById("search-results");
  var emptyBox = document.getElementById("search-empty");
  var moreBtn = document.getElementById("search-more");
  var index = null;
  /* F3: display is paged in steps of 60, but the count is always the true
     total. Templates come from strings.json via the search page markup
     (data-count-template / data-showing-template on #search-status). */
  var PAGE = 60;
  var CATCOLOR = {india:"#e8590c",sports:"#1971c2",state:"#2f9e44",politics:"#862e9c",entertainment:"#c2185b",business:"#0b7285",world:"#1971c2",viral:"#e64980",technology:"#364fc7",education:"#e67700",health:"#2b8a3e",weather:"#1098ad",govtschemes:"#087f5b",agriculture:"#66a80f",science:"#5f3dc4",lifestyle:"#a61e4d",crime:"#414c5c",dharm:"#b45309",rozgar:"#33567f"};
  var allHits = [];
  var shownCount = PAGE;
  function fill(tpl, total, shown) {
    return String(tpl || "").replace("{total}", String(total)).replace("{shown}", String(shown));
  }
  function renderHits() {
    var total = allHits.length;
    var shown = Math.min(shownCount, total);
    if (!total) { status.textContent = ""; }
    else if (shown < total) {
      status.textContent = fill(status.getAttribute("data-showing-template"), total, shown);
    } else {
      status.textContent = fill(status.getAttribute("data-count-template"), total, shown);
    }
    emptyBox.hidden = total > 0;
    if (moreBtn) moreBtn.hidden = shown >= total;
    results.innerHTML = allHits.slice(0, shown).map(function (e) {
      return '<article class="card" style="--cat:' + (CATCOLOR[e.category] || "#5c636e") + '"><div class="card-body">' +
        '<h3 class="card-title"><a href="' + esc(e.url) + '">' + esc(e.title) + "</a></h3>" +
        '<p class="card-time">' + esc((e.publishedAt || "").slice(0, 10)) + "</p>" +
        '<p class="hero-summary">' + esc(e.summary) + "</p></div></article>";
    }).join("");
  }
  if (moreBtn) moreBtn.addEventListener("click", function () {
    shownCount += PAGE;
    renderHits();
  });

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function recent() {
    try { return JSON.parse(localStorage.getItem("pf_recent_searches") || "[]"); }
    catch (e) { return []; }
  }
  function renderRecent() {
    var box = document.getElementById("recent-box");
    var list = document.getElementById("recent-list");
    var items = recent();
    if (!box || !list) return;
    box.hidden = items.length === 0;
    list.innerHTML = "";
    items.forEach(function (q) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "state-chip"; b.textContent = q;
      b.addEventListener("click", function () {
        document.getElementById("q").value = q; run();
      });
      list.appendChild(b);
    });
  }
  function remember(q) {
    if (!q) return;
    var items = recent().filter(function (x) { return x !== q; });
    items.unshift(q);
    try { localStorage.setItem("pf_recent_searches", JSON.stringify(items.slice(0, 8))); } catch (e) {}
    renderRecent();
  }
  function run() {
    if (!index) return;
    var q = (document.getElementById("q").value || "").trim().toLowerCase();
    var cat = document.getElementById("f-cat").value;
    var state = document.getElementById("f-state").value;
    var district = document.getElementById("f-district").value;
    var from = document.getElementById("f-from").value;
    var to = document.getElementById("f-to").value;
    var words = q.split(/\s+/).filter(Boolean);
    var hits = index.filter(function (e) {
      if (cat && e.category !== cat) return false;
      if (state && e.state !== state) return false;
      if (district && e.district !== district) return false;
      var day = (e.publishedAt || "").slice(0, 10);
      if (from && day < from) return false;
      if (to && day > to) return false;
      if (!words.length) return true;
      var hay = (e.title + " " + e.summary).toLowerCase();
      return words.every(function (w) { return hay.indexOf(w) >= 0; });
    });
    allHits = hits;
    shownCount = PAGE;
    remember(q);
    renderHits();
  }
  /* Pre-fill from ?q= at once (header search), before the index
     download finishes, then auto-run when it arrives. */
  var q0 = new URLSearchParams(location.search).get("q");
  if (q0) document.getElementById("q").value = q0;
  fetch("/assets/search/" + lang + ".json")
    .then(function (r) { return r.json(); })
    .then(function (data) {
      index = data;
      if (q0) run();
    })
    .catch(function () { if (status) status.textContent = ""; });
  var form = document.getElementById("search-form");
  if (form) form.addEventListener("submit", function (ev) { ev.preventDefault(); run(); });
  ["f-cat", "f-state", "f-district", "f-from", "f-to"].forEach(function (id) {
    var el = document.getElementById(id);
    if (el) el.addEventListener("change", run);
  });
  renderRecent();
})();
