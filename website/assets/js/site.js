/* PrimeFeed Phase 2 — device-local user features (localStorage only).
   Keys: pf_saved, pf_history, pf_prefs {lang, font, district}. Nothing is
   sent anywhere; everything stays on this device. */
(function () {
  "use strict";

  /* --- failed-image handling (F2) ---
     One delegated error handler (capture phase, IMG targets only) plus a
     scan for images that already failed before this deferred script ran.
     A failed image is swapped to a branded placeholder (PrimeFeed navy
     block, gold "P" monogram + site name — a design element, not a photo)
     and marked .img-failed (styled in site.css, aspect ratio preserved),
     so the browser's broken-image icon is never the final state. Images
     that load fine are untouched; lazy loading is unaffected (the handler
     only fires on error). Templates also carry an inline onerror that adds
     the same class as belt-and-braces for failures before site.js loads. */
  var PF_PLACEHOLDER = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="450" viewBox="0 0 800 450">' +
    '<rect width="800" height="450" fill="#0d1b33"/>' +
    '<text x="400" y="225" text-anchor="middle" font-family="sans-serif" font-size="150" font-weight="800" fill="#f0b41c">P</text>' +
    '<text x="400" y="300" text-anchor="middle" font-family="sans-serif" font-size="34" font-weight="700" fill="#ffffff">PrimeFeed</text>' +
    "</svg>");
  function markImgFailed(img) {
    if (!img || img.tagName !== "IMG") return;
    img.classList.add("img-failed");
    if (!img.getAttribute("data-img-failed")) {
      img.setAttribute("data-img-failed", "1");
      img.src = PF_PLACEHOLDER;
    }
  }
  document.addEventListener("error", function (ev) {
    if (ev.target && ev.target.tagName === "IMG") markImgFailed(ev.target);
  }, true);
  function scanFailedImages() {
    document.querySelectorAll("img").forEach(function (img) {
      if (img.complete && img.naturalWidth === 0 && !img.getAttribute("data-img-failed")) {
        markImgFailed(img);
      }
    });
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", scanFailedImages);
  } else { scanFailedImages(); }

  function read(key, fallback) {
    try { var v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; }
    catch (e) { return fallback; }
  }
  function write(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) {}
  }
  function prefs() { return read("pf_prefs", {}); }

  /* --- language choice yaad rakho: /hi/ ya /en/ khule to wahi bhasha
     save ho jati hai; root page agli baar wahi kholta hai --- */
  (function () {
    var m = location.pathname.match(/^\/(hi|en)(\/|$)/);
    if (m) {
      try { localStorage.setItem("pf_lang", m[1]); } catch (e) {}
      var pr = prefs(); pr.lang = m[1]; write("pf_prefs", pr);
    }
  })();

  /* --- saved / bookmarks --- */
  function refreshSaveButtons() {
    var saved = read("pf_saved", []);
    var ids = {};
    saved.forEach(function (s) { ids[s.id] = true; });
    document.querySelectorAll("[data-save-id]").forEach(function (btn) {
      var on = !!ids[btn.getAttribute("data-save-id")];
      btn.classList.toggle("is-saved", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  document.addEventListener("click", function (ev) {
    var btn = ev.target.closest ? ev.target.closest("[data-save-id]") : null;
    if (!btn) return;
    var id = btn.getAttribute("data-save-id");
    var saved = read("pf_saved", []);
    var idx = saved.findIndex(function (s) { return s.id === id; });
    if (idx >= 0) { saved.splice(idx, 1); }
    else {
      saved.unshift({ id: id, title: btn.getAttribute("data-save-title") || id,
                      url: btn.getAttribute("data-save-url") || location.pathname,
                      at: new Date().toISOString() });
    }
    write("pf_saved", saved);
    refreshSaveButtons();
    renderMyLists();
  });

  /* --- reading history (article pages carry data-article-id on body) --- */
  var aid = document.body && document.body.getAttribute("data-article-id");
  if (aid) {
    var hist = read("pf_history", []).filter(function (h) { return h.id !== aid; });
    hist.unshift({ id: aid, title: document.body.getAttribute("data-article-title") || aid,
                   url: document.body.getAttribute("data-article-url") || location.pathname,
                   at: new Date().toISOString() });
    write("pf_history", hist.slice(0, 100));
  }

  /* --- font size --- */
  function applyFont() {
    var f = prefs().font || "normal";
    document.documentElement.setAttribute("data-font", f);
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest ? ev.target.closest("[data-font]") : null;
    if (!b) return;
    var p = prefs(); p.font = b.getAttribute("data-font"); write("pf_prefs", p); applyFont();
  });
  applyFont();

  /* --- language preference (switcher persists the choice) --- */
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest ? ev.target.closest("[data-set-lang]") : null;
    if (!a) return;
    var p = prefs(); p.lang = a.getAttribute("data-set-lang"); write("pf_prefs", p);
  });

  /* --- share / copy link (absolute URL resolved at runtime) --- */
  document.addEventListener("click", function (ev) {
    var t = ev.target;
    if (t.closest && t.closest("[data-copy-link]")) {
      var url = location.href;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url);
      } else {
        var ta = document.createElement("textarea");
        ta.value = url; document.body.appendChild(ta); ta.select();
        try { document.execCommand("copy"); } catch (e) {}
        document.body.removeChild(ta);
      }
      t.closest("[data-copy-link]").classList.add("is-saved");
    }
    if (t.closest && t.closest("[data-share]")) {
      if (navigator.share) {
        navigator.share({ title: document.title, url: location.href }).catch(function () {});
      } else if (navigator.clipboard) {
        navigator.clipboard.writeText(location.href);
      }
    }
  });

  /* --- /my/ page: saved + history lists, district preference, reset --- */
  function renderList(elId, emptyId, items) {
    var el = document.getElementById(elId);
    if (!el) return;
    var empty = document.getElementById(emptyId);
    el.innerHTML = "";
    items.forEach(function (it) {
      var p = document.createElement("p");
      var a = document.createElement("a");
      a.href = it.url; a.textContent = it.title;
      p.appendChild(a);
      el.appendChild(p);
    });
    if (empty) empty.hidden = items.length > 0;
  }
  function renderMyLists() {
    renderList("my-saved", "my-saved-empty", read("pf_saved", []));
    renderList("my-history", "my-history-empty", read("pf_history", []));
  }
  renderMyLists();

  var dInput = document.getElementById("district-input");
  if (dInput) {
    dInput.value = prefs().district || "";
    dInput.addEventListener("change", function () {
      var p = prefs(); p.district = dInput.value; write("pf_prefs", p);
    });
  }
  var reset = document.getElementById("reset-prefs");
  if (reset) {
    reset.addEventListener("click", function () {
      try {
        localStorage.removeItem("pf_prefs");
        localStorage.removeItem("pf_saved");
        localStorage.removeItem("pf_history");
        localStorage.removeItem("pf_recent_searches");
      } catch (e) {}
      if (dInput) dInput.value = "";
      applyFont(); refreshSaveButtons(); renderMyLists();
    });
  }
  refreshSaveButtons();
})();

/* --- service worker: offline copies of pages already visited on this
   device (registered only; the worker itself lives at /sw.js). --- */
if ("serviceWorker" in navigator) {
  window.addEventListener("load", function () {
    navigator.serviceWorker.register("/sw.js").catch(function () {});
  });
}
