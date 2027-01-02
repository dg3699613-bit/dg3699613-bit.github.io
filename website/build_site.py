#!/usr/bin/env python3
"""PrimeFeed website generator — Phase 6 (SEO/PWA on Phase 4; Phases 1-3 below).

Static-site generator. Python 3 standard library ONLY. Pure function of:

    feed snapshot (JSON) + templates/ + site_config.json + strings.json
        -> static HTML in the staging output directory

Phase 2 builds, for BOTH languages (hi + en):
  * homepages /hi/ and /en/ (+ root /index.html redirect to /hi/)
  * one article page per snapshot article: /<lang>/news/<id>/
  * category pages for all 19 category IDs, paginated 24/page
  * search pages /<lang>/search/ + static indexes /assets/search/<lang>.json
  * the five legal pages under both language trees
  * a device-local "My PrimeFeed" page /<lang>/my/ (saved/history/prefs)

State/district pages are Phase 3; article chips already link to their
/<lang>/state/<id>/ and /<lang>/district/<id>/ URLs where the article's
state/district names resolve against discovery/location_ids.json
(read-only, state-paired field match — never text matching).

Nothing here deploys or uploads anything; output goes only to --out.
Usage: python3 build_site.py [--live] [--snapshot feed_snapshot.json]
                             [--config site_config.json]
                             [--strings strings.json]
                             [--locations ../discovery/location_ids.json]
                             [--out ../website_staging]
"""

import argparse
import base64
import hashlib
import html
import json
import math
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
LANGS = ("hi", "en")
PAGE_SIZE = 24
GENERATOR_VERSION = "phase6-2"


INDEXNOW_KEY = "3be98b38b1964ae5a1ca4a4a124ef33d"


def atomic_write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (".%s.tmp%d" % (path.name, os.getpid()))
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def atomic_write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (".%s.tmp%d" % (path.name, os.getpid()))
    tmp.write_bytes(data)
    os.replace(tmp, path)


def article_content_hash(article):
    raw = {k: v for k, v in article.items() if not k.startswith("_")}
    blob = json.dumps(raw, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def abs_url(config, path):
    """Absolute URL for a root-relative path once base_url is configured
    (launch, owner decision D1); the path unchanged while base_url is ""
    (staging). Never hard-codes a domain — the value comes only from
    site_config.json."""
    base = (config.get("base_url") or "").strip().rstrip("/")
    if not path.startswith("/"):
        path = "/" + path
    return (base + path) if base else path


def json_ld_script(obj):
    """Serialise a JSON-LD object into a <script> block. The <, > and &
    characters are unicode-escaped so feed text can never break out of
    the script element; the result is still valid JSON."""
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    return '<script type="application/ld+json">%s</script>' % text


def breadcrumb_ld(config, items):
    """items: [(name, root-relative path), ...] in trail order."""
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "name": name,
                 "item": abs_url(config, path)}
                for i, (name, path) in enumerate(items)]}


def build_head_extra(config, lang, title, description, path, image="",
                     og_type="website", json_ld_objs=None, published_iso=""):
    """Raw <head> block carried by every page (Phase 6): PWA manifest +
    theme colour, Open Graph / Twitter meta (og:url = canonical), and
    any JSON-LD blocks. All values are HTML-escaped here; URLs go
    through abs_url so they become absolute when base_url is set."""
    esc = lambda v: html.escape(str(v), quote=True)
    theme = (config.get("brand") or {}).get("navy", "#0d1b33")
    lines = [
        '<link rel="manifest" href="/manifest.webmanifest">',
        '<meta name="theme-color" content="%s">' % esc(theme),
        '<link rel="apple-touch-icon" sizes="180x180" href="/assets/icons/apple-touch-icon.png">',
        '<link rel="icon" type="image/png" sizes="192x192" href="/assets/icons/app-icon.png">',
        '<link rel="icon" type="image/x-icon" sizes="16x16 32x32 48x48" href="/favicon.ico">',
        '<meta name="robots" content="max-image-preview:large">',
        '<meta name="google-site-verification" content="34UCjfSbqW16XT3lQgUX1UeXwcWVRWgmNdvXJhydRGs">',
        '<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-8998980578380081" crossorigin="anonymous"></script>',
        '<script async src="https://www.googletagmanager.com/gtag/js?id=G-WQEBK7GY8X"></script>',
        '<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag("js",new Date());gtag("config","G-WQEBK7GY8X");</script>',
        '<meta property="og:site_name" content="PrimeFeed">',
        '<meta property="og:locale" content="%s">'
        % ("hi_IN" if lang == "hi" else "en_IN"),
        '<meta property="og:type" content="%s">' % esc(og_type),
        '<meta property="og:title" content="%s">' % esc(title),
        '<meta property="og:description" content="%s">' % esc(description),
        '<meta property="og:url" content="%s">' % esc(abs_url(config, path)),
    ]
    if image:
        lines.append('<meta property="og:image" content="%s">' % esc(image))
    lines.append('<meta name="twitter:card" content="%s">'
                 % ("summary_large_image" if image else "summary"))
    lines.append('<meta name="twitter:title" content="%s">' % esc(title))
    lines.append('<meta name="twitter:description" content="%s">' % esc(description))
    if image:
        lines.append('<meta name="twitter:image" content="%s">' % esc(image))
    if published_iso:
        lines.append('<meta property="article:published_time" content="%s">'
                     % esc(published_iso))
    for obj in (json_ld_objs or []):
        lines.append(json_ld_script(obj))
    return "\n".join(lines)


def build_env_hash(config_path, strings_path):
    h = hashlib.sha256()
    h.update(GENERATOR_VERSION.encode())
    for fp in sorted((HERE / "templates").glob("*.html")):
        h.update(fp.name.encode()); h.update(fp.read_bytes())
    for fp in (Path(config_path), Path(strings_path)):
        h.update(fp.name.encode()); h.update(fp.read_bytes())
    css = HERE / "assets" / "css" / "site.css"
    if css.exists():
        h.update(css.read_bytes())
    return h.hexdigest()

# --------------------------------------------------------------------------
# Minimal mustache-style templating (unchanged from Phase 1).
# --------------------------------------------------------------------------

_TOKEN = re.compile(r"\{\{\{(.*?)\}\}\}|\{\{(.*?)\}\}", re.S)


def _parse(tpl):
    root = []
    stack = [(None, root)]
    pos = 0
    for m in _TOKEN.finditer(tpl):
        if m.start() > pos:
            stack[-1][1].append(("text", tpl[pos:m.start()]))
        raw, tag = m.group(1), m.group(2)
        if raw is not None:
            stack[-1][1].append(("raw", raw.strip()))
        else:
            tag = tag.strip()
            if tag.startswith("#") or tag.startswith("^"):
                children = []
                kind = "section" if tag[0] == "#" else "inverted"
                stack[-1][1].append((kind, tag[1:].strip(), children))
                stack.append((tag[1:].strip(), children))
            elif tag.startswith("/"):
                name = tag[1:].strip()
                if len(stack) == 1 or stack[-1][0] != name:
                    raise ValueError("mismatched section close: %s" % name)
                stack.pop()
            elif tag.startswith(">"):
                stack[-1][1].append(("partial", tag[1:].strip()))
            elif tag.startswith("!"):
                pass
            else:
                stack[-1][1].append(("var", tag))
        pos = m.end()
    if pos < len(tpl):
        stack[-1][1].append(("text", tpl[pos:]))
    if len(stack) != 1:
        raise ValueError("unclosed section: %s" % stack[-1][0])
    return root


def _lookup(stack, name):
    if name == ".":
        return stack[-1]
    parts = name.split(".")
    for ctx in reversed(stack):
        value, ok = ctx, True
        for part in parts:
            if isinstance(value, dict) and part in value:
                value = value[part]
            else:
                ok = False
                break
        if ok:
            return value
    return None


def _render_nodes(nodes, stack, partials, out):
    for node in nodes:
        kind = node[0]
        if kind == "text":
            out.append(node[1])
        elif kind == "var":
            value = _lookup(stack, node[1])
            out.append("" if value is None else html.escape(str(value), quote=True))
        elif kind == "raw":
            value = _lookup(stack, node[1])
            out.append("" if value is None else str(value))
        elif kind == "partial":
            name = node[1]
            if name not in partials:
                raise ValueError("unknown partial: %s" % name)
            _render_nodes(partials[name], stack, partials, out)
        elif kind == "section":
            value = _lookup(stack, node[1])
            if isinstance(value, list):
                for item in value:
                    stack.append(item if isinstance(item, dict) else {".": item})
                    _render_nodes(node[2], stack, partials, out)
                    stack.pop()
            elif value:
                if isinstance(value, dict):
                    stack.append(value)
                    _render_nodes(node[2], stack, partials, out)
                    stack.pop()
                else:
                    _render_nodes(node[2], stack, partials, out)
        elif kind == "inverted":
            value = _lookup(stack, node[1])
            if not value:
                _render_nodes(node[2], stack, partials, out)


def render_template(name, context, templates):
    if name not in templates:
        raise ValueError("unknown template: %s" % name)
    out = []
    _render_nodes(templates[name], [context], templates, out)
    return "".join(out)


def load_templates(template_dir):
    templates = {}
    for path in sorted(template_dir.glob("*.html")):
        templates[path.stem] = _parse(path.read_text(encoding="utf-8"))
    return templates


# --------------------------------------------------------------------------
# Category resolution — Phase 1 resolver, unchanged (app catIdOf contract).
# --------------------------------------------------------------------------


def build_category_resolver(config):
    by_en, by_hi, aliases = {}, {}, {}
    for cat in config["categories"]:
        by_en[cat["en"].lower()] = cat["id"]
        by_hi[cat["hi"]] = cat["id"]
    for alias in config.get("category_aliases", []):
        for feed_string in alias["feed_strings"]:
            aliases[feed_string] = alias["id"]
            aliases[feed_string.lower()] = alias["id"]

    def resolve(feed_category):
        if not feed_category:
            return "others"
        if feed_category in aliases:
            return aliases[feed_category]
        if feed_category.lower() in aliases:
            return aliases[feed_category.lower()]
        if feed_category in by_hi:
            return by_hi[feed_category]
        return by_en.get(feed_category.lower(), "others")

    return resolve


# --------------------------------------------------------------------------
# Dates — Hindi (Phase 1) + English formatting; numbers stay Latin digits.
# --------------------------------------------------------------------------

MONTHS_HI = ["जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई",
             "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]
WEEKDAYS_HI = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]
WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
               "Saturday", "Sunday"]


def parse_iso(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def date_line(moment, lang):
    if lang == "hi":
        return "%s, %d %s %d" % (WEEKDAYS_HI[moment.weekday()], moment.day,
                                 MONTHS_HI[moment.month - 1], moment.year)
    return "%s, %d %s %d" % (WEEKDAYS_EN[moment.weekday()], moment.day,
                             MONTHS_EN[moment.month - 1], moment.year)


def human_datetime(moment, lang):
    if moment is None:
        return ""
    base = date_line(moment, lang)
    hour = moment.hour
    if lang == "hi":
        suffix = "पूर्वाह्न" if hour < 12 else "अपराह्न"
        h12 = hour % 12 or 12
        return "%s, %d:%02d %s IST" % (base, h12, moment.minute, suffix)
    suffix = "AM" if hour < 12 else "PM"
    h12 = hour % 12 or 12
    return "%s, %d:%02d %s IST" % (base, h12, moment.minute, suffix)


def relative_time(published, reference, lang):
    if published is None or reference is None:
        return ""
    seconds = (reference - published).total_seconds()
    if seconds < 0:
        return "अभी" if lang == "hi" else "Just now"
    if seconds < 3600:
        n = max(1, int(seconds // 60))
        return ("%d मिनट पहले" % n) if lang == "hi" else ("%d min ago" % n)
    if seconds < 86400:
        n = int(seconds // 3600)
        return ("%d घंटे पहले" % n) if lang == "hi" else ("%d hr ago" % n)
    n = int(seconds // 86400)
    return ("%d दिन पहले" % n) if lang == "hi" else ("%d days ago" % n)


# --------------------------------------------------------------------------
# Tiny markdown subset for the legal drafts (Phase 1, unchanged).
# --------------------------------------------------------------------------

_BOLD = re.compile(r"\*\*(.+?)\*\*")


def markdown_to_html(text):
    blocks, paragraph, items = [], [], []

    def flush_paragraph():
        if paragraph:
            blocks.append("<p>%s</p>" % _BOLD.sub(r"<strong>\1</strong>", " ".join(paragraph)))
            paragraph.clear()

    def flush_list():
        if items:
            blocks.append("<ul>%s</ul>" % "".join(
                "<li>%s</li>" % _BOLD.sub(r"<strong>\1</strong>", i) for i in items))
            items.clear()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            flush_paragraph(); flush_list(); continue
        if line == "---":
            flush_paragraph(); flush_list(); blocks.append("<hr>"); continue
        if line.startswith("### "):
            flush_paragraph(); flush_list()
            blocks.append("<h3>%s</h3>" % html.escape(line[4:])); continue
        if line.startswith("## "):
            flush_paragraph(); flush_list()
            blocks.append("<h2>%s</h2>" % html.escape(line[3:])); continue
        if line.startswith("# "):
            flush_paragraph(); flush_list()
            blocks.append("<h1>%s</h1>" % html.escape(line[2:])); continue
        if line.startswith("- "):
            flush_paragraph()
            items.append(html.escape(line[2:])); continue
        paragraph.append(html.escape(line))
    flush_paragraph(); flush_list()
    return "\n".join(blocks)


# --------------------------------------------------------------------------
# Location resolution against discovery/location_ids.json (read-only).
# State-paired field match only: article.state must match the state key
# (after normalisation entries), article.district the district key under
# that state (after normalisation feed_value -> canonical). Unresolvable
# or ambiguous names (a district name occurring under >1 state without a
# matching state field) render unlinked.
# --------------------------------------------------------------------------


def _norm_name(value):
    """Comparison normalisation for NAMES (not IDs) — mirrors
    discovery/location_ids.py `_norm`: case/space/& folding."""
    if not value:
        return ""
    return re.sub(r"\s+", " ", str(value).strip().lower().replace("&", "and"))


class Locations:
    """State-paired field-match resolution replicating
    discovery/location_ids.py (read-only): exact canonical -> §5.2
    normalisation table -> gazetteer aliases, all scoped to the article's
    state. An unresolvable pair returns None (names render unlinked /
    the story lands on its state page only)."""

    def __init__(self, data):
        self.state_ids = dict(data.get("states") or {})
        self.districts = dict(data.get("districts") or {})
        self.aliases = data.get("aliases") or {}
        self.norm = {}  # (canonical state, normalised feed_value) -> district_id
        for entry in data.get("normalisation") or []:
            self.norm[(entry.get("state"),
                       _norm_name(entry.get("feed_value")))] = entry.get("district_id")
        # normalised state name -> canonical state key
        self._state_by_norm = {_norm_name(name): name for name in self.state_ids}
        # reverse maps for Phase 3 pages
        self.state_name_by_id = {sid: name for name, sid in self.state_ids.items()}

    def canonical_state(self, state_name):
        if not state_name:
            return None
        return self._state_by_norm.get(_norm_name(state_name))

    def state_id(self, state_name):
        canon = self.canonical_state(state_name)
        return self.state_ids.get(canon) if canon else None

    def district_id(self, state_name, district_name):
        """Return 'state-id/district-id' or None. State pairing required."""
        if not state_name or not district_name:
            return None
        state = self.canonical_state(state_name)
        if state is None or state not in self.districts:
            return None
        table = self.districts[state]
        target = _norm_name(district_name)
        for canon_dist, did in table.items():
            if _norm_name(canon_dist) == target:
                return did
        hit = self.norm.get((state, target))
        if hit:
            return hit
        alias_target = self.aliases.get(target)
        if alias_target and alias_target in table:
            return table[alias_target]
        return None


# --------------------------------------------------------------------------
# Article body rendering: paragraphs, credit line, [[post:...]] cards.
# Every feed-derived string is HTML-escaped explicitly here.
# --------------------------------------------------------------------------

_POST = re.compile(r"\[\[post:([^\]]+)\]\]")
CREDIT_PREFIX = {"hi": "फ़ोटो साभार:", "en": "Photo:"}


def render_post_card(fields, strings):
    parts = (fields.split("|") + ["", "", "", "", "", ""])[:6]
    ptype, media, name, caption, link, poster = [p.strip() for p in parts]
    out = ['<figure class="post-card">']
    if ptype == "video":
        poster_attr = ' poster="%s"' % html.escape(poster, quote=True) if poster else ""
        out.append('<video controls preload="none"%s src="%s"></video>'
                   % (poster_attr, html.escape(media, quote=True)))
    else:
        out.append('<img src="%s" alt="%s" loading="lazy" decoding="async" '
                   'onerror="this.classList.add(\'img-failed\')">'
                   % (html.escape(media, quote=True), html.escape(name, quote=True)))
    out.append("<figcaption>")
    out.append('<span class="post-name">%s</span>' % html.escape(name))
    if caption:
        out.append(' — <span class="post-caption">%s</span>' % html.escape(caption))
    if link:
        out.append(' <a class="post-link" href="%s" target="_blank" rel="noopener">%s</a>'
                   % (html.escape(link, quote=True),
                      html.escape(strings["original_post"])))
    out.append("</figcaption></figure>")
    return "".join(out)


def _strip_bold(text):
    text = text.strip()
    if text.startswith("**") and text.endswith("**") and len(text) > 4:
        return text[2:-2].strip()
    return text


def _is_subheading(text):
    """Desk bodies use short standalone paragraphs as sub-headings
    (sometimes wrapped in **). A short line with no sentence-ending
    punctuation is a heading, not a paragraph."""
    plain = _strip_bold(text)
    if not plain or len(plain) > 110 or "\n" in plain:
        return False
    if plain[-1] in ".।!?…:;,":
        return False
    return len(plain.split()) <= 16


def render_body(body, lang, strings):
    if not body:
        return ""
    credit = CREDIT_PREFIX[lang]
    out = []
    for para in re.split(r"\n\s*\n", body.strip()):
        para = para.strip()
        if not para:
            continue
        # A paragraph may contain one or more post markers; split around them.
        pos = 0
        for m in _POST.finditer(para):
            before = para[pos:m.start()].strip()
            if before:
                out.append("<p>%s</p>" % html.escape(before))
            out.append(render_post_card(m.group(1), strings))
            pos = m.end()
        rest = para[pos:].strip()
        if rest:
            if rest.startswith(credit):
                out.append('<p class="credit-line">%s</p>' % html.escape(rest))
            elif _is_subheading(rest):
                out.append("<h2>%s</h2>" % html.escape(_strip_bold(rest)))
            else:
                out.append("<p>%s</p>" % _BOLD.sub(r"<strong>\1</strong>",
                                                    html.escape(rest)))
    return "\n".join(out)


def reading_minutes(body, strings):
    words = len((body or "").split())
    minutes = max(1, int(round(words / 200.0)))
    return strings["min_read"] % minutes


# --------------------------------------------------------------------------
# Shared page context (chrome) per language.
# --------------------------------------------------------------------------


def article_url(lang, article_id):
    return "/%s/news/%s/" % (lang, article_id)


def category_url(lang, cat_id, page=1):
    if page <= 1:
        return "/%s/category/%s/" % (lang, cat_id)
    return "/%s/category/%s/page/%d/" % (lang, cat_id, page)


# Set by main() once the location tables are loaded, so base_context can
# resolve footer state links without changing every builder's signature.
_LOCATIONS = None
_FOOTER_STATE_COUNTS = {}


def _footer_states(feed, lang):
    """Top states by story count in this feed copy, resolved to state
    page URLs through the loaded Locations table (footer States column).
    Counts are memoised per feed object — base_context runs per page."""
    loc = _LOCATIONS
    if loc is None:
        return []
    key = id(feed)
    counts = _FOOTER_STATE_COUNTS.get(key)
    if counts is None:
        counts = {}
        for art in feed.get("articles") or []:
            state = art.get("state")
            if state:
                counts[state] = counts.get(state, 0) + 1
        _FOOTER_STATE_COUNTS.clear()
        _FOOTER_STATE_COUNTS[key] = counts
    states = []
    for name, _count in sorted(counts.items(), key=lambda kv: -kv[1])[:12]:
        sid = loc.state_id(name)
        if sid:
            states.append({"name": name,
                           "href": "/%s/state/%s/" % (lang, sid)})
    return states


def base_context(config, strings_all, lang, reference, feed, self_path, other_path):
    s = strings_all[lang]
    other = "en" if lang == "hi" else "hi"
    footer_note = s["footer_note"] % (feed.get("updatedAt", ""),)
    footer_states = _footer_states(feed, lang)
    return {
        "lang": lang,
        "other_lang": other,
        "s": s,
        "site_name": config["site_name"],
        "tagline": config["tagline_hi"] if lang == "hi" else config["tagline_en"],
        "tagline_hi": config["tagline_hi"],
        "tagline_en": config["tagline_en"],
        "date_line": date_line(reference, lang),
        "app_download_url": config["app_download_url"],
        "contact_email": config["contact_email"],
        "snapshot_updated_at": feed.get("updatedAt", ""),
        "footer_note": footer_note,
        "home_href": "/%s/" % lang,
        "live_href": "/live/",
        "footer_states": footer_states,
        "has_footer_states": bool(footer_states),
        "districts_href": "/%s/districts/" % lang,
        "my_href": "/%s/my/" % lang,
        "search_action": "/%s/search/" % lang,
        "switch_href": other_path,
        "canonical_path": self_path,
        "alt_hi": self_path if lang == "hi" else other_path,
        "alt_en": self_path if lang == "en" else other_path,
        "canonical_url": abs_url(config, self_path),
        "alt_hi_url": abs_url(config, self_path if lang == "hi" else other_path),
        "alt_en_url": abs_url(config, self_path if lang == "en" else other_path),
        "head_extra": build_head_extra(
            config, lang, "PrimeFeed", s["meta_desc_home"], self_path),
        "nav_items": [{"id": c["id"], "label": c[lang],
                       "color": c.get("color") or "#5c636e",
                       "href": category_url(lang, c["id"])}
                      for c in config["categories"]],
        "legal_links": [{"slug": p["slug"],
                         "label": p["hi"] if lang == "hi" else p["en"],
                         "href": "/%s/%s/" % (lang, p["slug"])}
                        for p in config["legal_pages"]],
    }


def category_color(config, cat_id):
    for cat in config["categories"]:
        if cat["id"] == cat_id:
            return cat.get("color") or "#5c636e"
    return "#5c636e"


def article_view(article, lang, config, cat_labels, reference, strings_all):
    data = article.get(lang) or {}
    return {
        "id": article.get("id", ""),
        "title": data.get("title", ""),
        "summary": data.get("summary", ""),
        "image": article.get("image") or "",
        "category_label": cat_labels.get(article.get("_cat_id"), ""),
        "category_color": category_color(config, article.get("_cat_id")),
        "sub": article.get("sub") or "",
        "district": article.get("district") or "",
        "state": article.get("state") or "",
        "time_rel": relative_time(parse_iso(article.get("publishedAt")), reference, lang),
        "has_image": bool(article.get("image")),
        "href": article_url(lang, article.get("id", "")),
        "save_label": strings_all[lang]["save"],
    }


# --------------------------------------------------------------------------
# Page builders
# --------------------------------------------------------------------------


def build_homepage(config, strings_all, feed, articles, templates, lang,
                   reference, locations, log):
    cat_labels = {c["id"]: c[lang] for c in config["categories"]}
    s = strings_all[lang]
    home_cfg = config["home"]
    featured = next((a for a in articles if a.get("featured")), None)
    hero = (article_view(featured, lang, config, cat_labels, reference, strings_all)
            if featured else None)
    pool = [a for a in articles if a is not featured]
    side = pool[:home_cfg["side_stories"]]
    latest = pool[:home_cfg["latest_count"]]
    cutoff = reference - timedelta(hours=home_cfg["trending_max_age_hours"])
    min_dt = datetime.min.replace(tzinfo=timezone.utc)
    trending = [a for a in articles
                if a.get("trending") and a is not featured
                and (parse_iso(a.get("publishedAt")) or min_dt) >= cutoff]
    trending = trending[:home_cfg["trending_max_items"]]
    # Breaking bar: only the NEWEST breaking-flagged story, shown only
    # when one exists — never fabricated.
    breaking = [a for a in articles if a.get("breaking")]
    breaking_item = (article_view(breaking[0], lang, config, cat_labels,
                                  reference, strings_all)
                     if breaking else None)
    # Audio band: newest stories that carry this language's audio file.
    audio_key = "audioHi" if lang == "hi" else "audioEn"
    audio_items = []
    for art in articles:
        if art.get(audio_key):
            audio_items.append(article_view(art, lang, config, cat_labels,
                                            reference, strings_all))
        if len(audio_items) >= 6:
            break

    sections = []
    for cat in config["categories"]:
        items = [a for a in articles if a["_cat_id"] == cat["id"]]
        if items:
            views = [article_view(a, lang, config, cat_labels, reference, strings_all)
                     for a in items[:home_cfg["category_section_items"]]]
            sections.append({
                "id": cat["id"], "label": cat[lang],
                "color": cat.get("color") or "#5c636e",
                "href": category_url(lang, cat["id"]),
                "lead": views[0],
                "items": views[1:],
            })
    # The राज्य चुनें state-chips block rides inside the sections list,
    # directly after the State & Local section (a marker entry the home
    # template swaps for the states partial).
    with_states = []
    states_placed = False
    for sec in sections:
        with_states.append(sec)
        if sec["id"] == "state":
            with_states.append({"is_states_block": True})
            states_placed = True
    if not states_placed:
        with_states.insert(1 if with_states else 0, {"is_states_block": True})
    sections = with_states

    state_counts = {}
    for art in articles:
        if art.get("state"):
            state_counts[art["state"]] = state_counts.get(art["state"], 0) + 1
    states = []
    for name, count in sorted(state_counts.items(), key=lambda kv: -kv[1])[:18]:
        sid = locations.state_id(name)
        states.append({"name": name, "count": count, "has_id": bool(sid),
                       "href": "/%s/state/%s/" % (lang, sid) if sid else ""})

    ctx = base_context(config, strings_all, lang, reference, feed,
                       "/%s/" % lang, "/%s/" % ("en" if lang == "hi" else "hi"))
    org_ld = {"@context": "https://schema.org", "@type": "Organization",
              "name": "PrimeFeed", "alternateName": ["Prime Feed", "PrimeFeed India"],
              "url": abs_url(config, "/"),
              "email": config.get("contact_email", "")}
    site_ld = {"@context": "https://schema.org", "@type": "WebSite",
               "name": "PrimeFeed", "alternateName": ["Prime Feed", "PrimeFeed India"], "url": abs_url(config, "/%s/" % lang),
               "inLanguage": lang,
               "potentialAction": {
                   "@type": "SearchAction",
                   "target": {"@type": "EntryPoint",
                              "urlTemplate": abs_url(
                                  config, "/%s/search/?q={search_term_string}" % lang)},
                   "query-input": "required name=search_term_string"}}
    ctx["head_extra"] = build_head_extra(
        config, lang, ("PrimeFeed — हिंदी समाचार, ज़िला खबरें | %s" % ctx["tagline"]) if lang == "hi" else ("PrimeFeed — Hindi English News, District News | %s" % ctx["tagline"]), s["meta_desc_home"],
        "/%s/" % lang, image=(hero or {}).get("image", ""),
        json_ld_objs=[org_ld, site_ld])
    ctx.update({
        "breaking_item": breaking_item,
        "has_breaking": bool(breaking_item),
        "audio_items": audio_items,
        "has_audio_items": bool(audio_items),
        "hero": hero,
        "side_stories": [article_view(a, lang, config, cat_labels, reference, strings_all) for a in side],
        "latest": [article_view(a, lang, config, cat_labels, reference, strings_all) for a in latest],
        "trending": [article_view(a, lang, config, cat_labels, reference, strings_all) for a in trending],
        "has_trending": bool(trending),
        "sections": sections,
        "states": states,
        "has_states": bool(states),
    })
    return render_template("home", ctx, templates)


def build_article_page(config, strings_all, feed, article, articles, templates,
                       lang, reference, locations):
    cat_labels = {c["id"]: c[lang] for c in config["categories"]}
    s = strings_all[lang]
    data = article.get(lang) or {}
    body = data.get("body", "")
    published = parse_iso(article.get("publishedAt"))
    audio = article.get("audioHi") if lang == "hi" else article.get("audioEn")
    state_name = article.get("state") or ""
    district_name = article.get("district") or ""
    sid = locations.state_id(state_name)
    did = locations.district_id(state_name, district_name)
    self_path = article_url(lang, article["id"])
    other = "en" if lang == "hi" else "hi"

    same_cat = [a for a in articles if a["_cat_id"] == article["_cat_id"]
                and a["id"] != article["id"]][:4]
    same_district = []
    if district_name:
        same_district = [a for a in articles
                         if a.get("district") == district_name
                         and a.get("state") == state_name
                         and a["id"] != article["id"]][:4]

    ctx = base_context(config, strings_all, lang, reference, feed,
                       self_path, article_url(other, article["id"]))
    title_text = data.get("title", "")
    summary_text = data.get("summary", "")
    image_url = article.get("image") or ""
    news_ld = {"@context": "https://schema.org", "@type": "NewsArticle",
               "headline": title_text, "description": summary_text,
               "datePublished": article.get("publishedAt", ""),
               "inLanguage": lang,
               "author": {"@type": "Organization", "name": "PrimeFeed Desk"},
               "publisher": {"@type": "Organization", "name": "PrimeFeed"},
               "mainEntityOfPage": abs_url(config, self_path)}
    if image_url:
        news_ld["image"] = [image_url]
    crumbs_ld = breadcrumb_ld(config, [
        (s["breadcrumb_home"], "/%s/" % lang),
        (cat_labels.get(article["_cat_id"], ""), category_url(lang, article["_cat_id"])),
        (title_text, self_path)])
    ctx["head_extra"] = build_head_extra(
        config, lang, title_text, summary_text, self_path, image=image_url,
        og_type="article", json_ld_objs=[news_ld, crumbs_ld],
        published_iso=article.get("publishedAt", ""))
    ctx.update({
        "id": article["id"],
        "title": data.get("title", ""),
        "summary": data.get("summary", ""),
        "image": article.get("image") or "",
        "has_image": bool(article.get("image")),
        "category_label": cat_labels.get(article["_cat_id"], ""),
        "category_color": category_color(config, article["_cat_id"]),
        "category_href": category_url(lang, article["_cat_id"]),
        "sub": article.get("sub") or "",
        "state": state_name,
        "has_state": bool(state_name),
        "state_linked": bool(sid),
        "state_href": "/%s/state/%s/" % (lang, sid) if sid else "",
        "district": district_name,
        "has_district": bool(district_name),
        "district_linked": bool(did),
        "district_href": "/%s/district/%s/" % (lang, did) if did else "",
        "published_iso": article.get("publishedAt", ""),
        "published_human": human_datetime(published, lang),
        "reading_time": reading_minutes(body, s),
        "body_html": render_body(body, lang, s),
        "has_audio": bool(audio),
        "audio_url": audio or "",
        "report_href": "mailto:%s?subject=%s" % (
            config["contact_email"],
            html.escape(s["report_subject"] % article["id"], quote=True)),
        "related_cat": [article_view(a, lang, config, cat_labels, reference, strings_all) for a in same_cat],
        "has_related_cat": bool(same_cat),
        "related_district": [article_view(a, lang, config, cat_labels, reference, strings_all) for a in same_district],
        "has_related_district": bool(same_district),
    })
    return render_template("article", ctx, templates)


def build_category_pages(config, strings_all, feed, articles, templates, lang,
                         reference, out_dir):
    cat_labels = {c["id"]: c[lang] for c in config["categories"]}
    s = strings_all[lang]
    other = "en" if lang == "hi" else "hi"
    written = 0
    for cat in config["categories"]:
        items = [a for a in articles if a["_cat_id"] == cat["id"]]
        total_pages = max(1, int(math.ceil(len(items) / float(PAGE_SIZE))))
        for page_num in range(1, total_pages + 1):
            chunk = items[(page_num - 1) * PAGE_SIZE: page_num * PAGE_SIZE]
            self_path = category_url(lang, cat["id"], page_num)
            ctx = base_context(config, strings_all, lang, reference, feed,
                               self_path, category_url(other, cat["id"], page_num))
            ctx["head_extra"] = build_head_extra(
                config, lang, "%s — PrimeFeed" % cat[lang],
                "%s — PrimeFeed" % cat[lang], self_path,
                json_ld_objs=[breadcrumb_ld(config, [
                    (s["breadcrumb_home"], "/%s/" % lang),
                    (cat[lang], self_path)])])
            ctx.update({
                "category_label": cat[lang],
                "category_color": cat.get("color") or "#5c636e",
                "count_text": s["articles_count"] % len(items),
                "items": [article_view(a, lang, config, cat_labels, reference, strings_all) for a in chunk],
                "page_num": page_num,
                "page_total": total_pages,
                "has_prev": page_num > 1,
                "has_next": page_num < total_pages,
                "prev_href": category_url(lang, cat["id"], page_num - 1),
                "next_href": category_url(lang, cat["id"], page_num + 1),
            })
            page_html = render_template("category", ctx, templates)
            if page_num == 1:
                target = out_dir / lang / "category" / cat["id"] / "index.html"
            else:
                target = (out_dir / lang / "category" / cat["id"] / "page"
                          / str(page_num) / "index.html")
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(target, page_html)
            written += 1
    return written


def build_search_and_my(config, strings_all, feed, articles, templates, lang,
                        reference, out_dir):
    cat_labels = {c["id"]: c[lang] for c in config["categories"]}
    other = "en" if lang == "hi" else "hi"
    states = sorted({a["state"] for a in articles if a.get("state")})
    districts = sorted({a["district"] for a in articles if a.get("district")})
    cat_options = [{"id": c["id"], "label": c[lang]} for c in config["categories"]]

    ctx = base_context(config, strings_all, lang, reference, feed,
                       "/%s/search/" % lang, "/%s/search/" % other)
    s_lang = strings_all[lang]
    ctx["head_extra"] = build_head_extra(
        config, lang, "%s — PrimeFeed" % s_lang["search_title"],
        "%s — PrimeFeed" % s_lang["search_title"], "/%s/search/" % lang)
    ctx.update({"cat_options": cat_options,
                "state_options": [{"name": n} for n in states],
                "district_options": [{"name": n} for n in districts]})
    target = out_dir / lang / "search" / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(target, render_template("search", ctx, templates))

    ctx2 = base_context(config, strings_all, lang, reference, feed,
                        "/%s/my/" % lang, "/%s/my/" % other)
    ctx2["head_extra"] = build_head_extra(
        config, lang, "%s — PrimeFeed" % s_lang["my_title"],
        "%s — PrimeFeed" % s_lang["my_title"], "/%s/my/" % lang)
    ctx2.update({"district_options": [{"name": n} for n in districts]})
    target2 = out_dir / lang / "my" / "index.html"
    target2.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(target2, render_template("my", ctx2, templates))

    index = []
    for a in articles:
        data = a.get(lang) or {}
        index.append({
            "id": a["id"],
            "title": data.get("title", ""),
            "summary": data.get("summary", ""),
            "category": a["_cat_id"],
            "state": a.get("state") or "",
            "district": a.get("district") or "",
            "publishedAt": a.get("publishedAt", ""),
            "url": article_url(lang, a["id"]),
        })
    idx_dir = out_dir / "assets" / "search"
    idx_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(idx_dir / ("%s.json" % lang), json.dumps(index, ensure_ascii=False))
    return len(index)


def build_legal_pages(config, strings_all, feed, templates, lang, reference, out_dir):
    other = "en" if lang == "hi" else "hi"
    written = []
    for page_cfg in config["legal_pages"]:
        source = HERE / page_cfg["file"]
        if not source.exists():
            continue
        body_html = markdown_to_html(source.read_text(encoding="utf-8"))
        ctx = base_context(config, strings_all, lang, reference, feed,
                           "/%s/%s/" % (lang, page_cfg["slug"]),
                           "/%s/%s/" % (other, page_cfg["slug"]))
        legal_title = page_cfg["hi"] if lang == "hi" else page_cfg["en"]
        ctx["head_extra"] = build_head_extra(
            config, lang, "%s — PrimeFeed" % legal_title,
            "%s — PrimeFeed" % legal_title,
            "/%s/%s/" % (lang, page_cfg["slug"]))
        ctx.update({
            "page_title": legal_title,
            "content": body_html,
        })
        target = out_dir / lang / page_cfg["slug"] / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(target, render_template("legal", ctx, templates))
        written.append(page_cfg["slug"])
    return written


# --------------------------------------------------------------------------
# Phase 3 — state pages, district pages, district directory.
# District records come from discovery/district_registry.json (read-only;
# records under its "districts" key — its "registry" key is a label string).
# Story matching is field-match ONLY through Locations (state-paired
# normalisation + aliases), computed from the snapshot at build time.
# --------------------------------------------------------------------------

STATE_STORY_CAP = 24
EMPTY_STATE_STORIES = 12


def state_url(lang, state_id):
    return "/%s/state/%s/" % (lang, state_id)


def district_url(lang, district_id):
    return "/%s/district/%s/" % (lang, district_id)


def district_display_name(record, lang):
    """Hindi name ONLY where the registry marks it known; else English."""
    if lang == "hi" and record.get("hindi_name_status") == "known" \
            and record.get("name_hi"):
        return record["name_hi"]
    return record.get("name_en") or record.get("district") or ""


def index_locations(articles, locations):
    """Return (by_state, by_district, unresolved) article indexes.
    Articles are already sorted newest-first, so lists stay newest-first."""
    by_state, by_district, unresolved = {}, {}, []
    for art in articles:
        sid = locations.state_id(art.get("state"))
        if sid:
            by_state.setdefault(sid, []).append(art)
        if art.get("district"):
            did = locations.district_id(art.get("state"), art.get("district"))
            if did:
                by_district.setdefault(did, []).append(art)
            else:
                unresolved.append(art)
    return by_state, by_district, unresolved


def district_row(record, lang, by_district, strings_all, with_latest):
    s = strings_all[lang]
    did = record["district_id"]
    items = by_district.get(did) or []
    row = {
        "name": district_display_name(record, lang),
        "href": district_url(lang, did),
        "covered": bool(items),
        "count": len(items),
        "status_text": (s["verified_count"] % len(items)) if items
                       else s["empty_district"],
        "search_text": ("%s %s %s" % (record.get("name_en") or "",
                                      record.get("name_hi") or "",
                                      record.get("state") or "")).lower(),
    }
    if with_latest and items:
        latest = items[0]
        row["latest_title"] = (latest.get(lang) or {}).get("title", "")
        row["latest_href"] = article_url(lang, latest.get("id", ""))
    return row


def build_state_pages(config, strings_all, feed, templates, lang, reference,
                      out_dir, states, districts_by_state, by_state, by_district):
    cat_labels = {c["id"]: c[lang] for c in config["categories"]}
    s = strings_all[lang]
    other = "en" if lang == "hi" else "hi"
    written = 0
    for state_name, sid in states:
        items = by_state.get(sid) or []
        shown = items[:STATE_STORY_CAP]
        ctx = base_context(config, strings_all, lang, reference, feed,
                           state_url(lang, sid), state_url(other, sid))
        ctx["head_extra"] = build_head_extra(
            config, lang, "%s — PrimeFeed" % state_name,
            "%s — PrimeFeed" % state_name, state_url(lang, sid),
            json_ld_objs=[breadcrumb_ld(config, [
                (s["breadcrumb_home"], "/%s/" % lang),
                (state_name, state_url(lang, sid))])])
        ctx.update({
            "state_name": state_name,
            "count_text": s["articles_count"] % len(items),
            "has_more": len(items) > len(shown),
            "more_note": s["more_stories_note"].replace(
                "{shown}", str(len(shown))).replace("{total}", str(len(items))),
            "items": [article_view(a, lang, config, cat_labels, reference,
                                   strings_all) for a in shown],
            "districts": [district_row(r, lang, by_district, strings_all, True)
                          for r in districts_by_state.get(sid, [])],
        })
        target = out_dir / lang / "state" / sid / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(target, render_template("state", ctx, templates))
        written += 1
    return written


def build_district_pages(config, strings_all, feed, templates, lang, reference,
                         out_dir, records, districts_by_state, by_state,
                         by_district):
    cat_labels = {c["id"]: c[lang] for c in config["categories"]}
    s = strings_all[lang]
    other = "en" if lang == "hi" else "hi"
    written = 0
    for record in records:
        did = record["district_id"]
        sid = record["state_id"]
        state_name = record.get("state") or ""
        items = by_district.get(did) or []
        cats_present = []
        seen = set()
        for art in items:
            if art["_cat_id"] not in seen:
                seen.add(art["_cat_id"])
                cats_present.append({
                    "label": cat_labels.get(art["_cat_id"], art["_cat_id"]),
                    "href": category_url(lang, art["_cat_id"]),
                })
        related = [district_row(r, lang, by_district, strings_all, False)
                   for r in districts_by_state.get(sid, [])
                   if r["district_id"] != did]
        state_items = (by_state.get(sid) or [])[:EMPTY_STATE_STORIES] \
            if not items else []
        ctx = base_context(config, strings_all, lang, reference, feed,
                           district_url(lang, did), district_url(other, did))
        d_name = district_display_name(record, lang)
        ctx["head_extra"] = build_head_extra(
            config, lang, "%s — %s — PrimeFeed" % (d_name, state_name),
            "%s, %s — PrimeFeed" % (d_name, state_name),
            district_url(lang, did),
            json_ld_objs=[breadcrumb_ld(config, [
                (s["breadcrumb_home"], "/%s/" % lang),
                (state_name, state_url(lang, sid)),
                (d_name, district_url(lang, did))])])
        ctx.update({
            "district_name": d_name,
            "state_name": state_name,
            "state_href": state_url(lang, sid),
            "covered": bool(items),
            "count_text": s["verified_count"] % len(items),
            "has_categories": bool(cats_present),
            "categories": cats_present,
            "items": [article_view(a, lang, config, cat_labels, reference,
                                   strings_all) for a in items],
            "has_state_items": bool(state_items),
            "state_items": [article_view(a, lang, config, cat_labels,
                                         reference, strings_all)
                            for a in state_items],
            "related": related,
        })
        target = out_dir / lang / "district" / did / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(target, render_template("district", ctx, templates))
        written += 1
    return written


def build_districts_index(config, strings_all, feed, templates, lang,
                          reference, out_dir, states, districts_by_state,
                          by_district):
    other = "en" if lang == "hi" else "hi"
    s = strings_all[lang]
    ctx = base_context(config, strings_all, lang, reference, feed,
                       "/%s/districts/" % lang, "/%s/districts/" % other)
    ctx["head_extra"] = build_head_extra(
        config, lang, "%s — PrimeFeed" % s["districts_title"],
        "%s — PrimeFeed" % s["districts_title"], "/%s/districts/" % lang,
        json_ld_objs=[breadcrumb_ld(config, [
            (s["breadcrumb_home"], "/%s/" % lang),
            (s["districts_title"], "/%s/districts/" % lang)])])
    ctx.update({
        "states": [{
            "state_name": state_name,
            "state_href": state_url(lang, sid),
            "districts": [district_row(r, lang, by_district, strings_all, False)
                          for r in districts_by_state.get(sid, [])],
        } for state_name, sid in states],
    })
    target = out_dir / lang / "districts" / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(target, render_template("districts", ctx, templates))
    return 1


# --------------------------------------------------------------------------
# Phase 6 — root files: sitemaps, news sitemap, robots.txt, PWA manifest,
# service worker. Emitted at the output root on EVERY build from the same
# feed copy the pages were built from. All URLs go through abs_url, so
# they are root-relative while base_url is "" and become absolute
# automatically when base_url is set at launch.
# --------------------------------------------------------------------------

SITEMAP_CHILDREN = ("sitemap-articles-hi.xml", "sitemap-articles-en.xml",
                    "sitemap-categories.xml", "sitemap-states.xml",
                    "sitemap-districts.xml", "sitemap-pages.xml")


def _xml_escape(value):
    return html.escape(str(value), quote=True)


def _urlset_xml(entries):
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod in entries:
        parts.append("<url><loc>%s</loc><lastmod>%s</lastmod></url>"
                     % (_xml_escape(loc), _xml_escape(lastmod)))
    parts.append("</urlset>")
    return "\n".join(parts) + "\n"


def build_root_files(config, feed, articles, states_sorted, records,
                     out_dir, reference):
    """Write sitemap*.xml, news-sitemap.xml, robots.txt,
    manifest.webmanifest and sw.js into out_dir. Returns the expected
    URL counts per sitemap for the inventory check."""
    feed_lastmod = feed.get("updatedAt", "")
    expected = {}

    per_lang = {}
    for lang in LANGS:
        entries = []
        for art in articles:
            entries.append((abs_url(config, article_url(lang, art["id"])),
                            art.get("publishedAt") or feed_lastmod))
        atomic_write_text(out_dir / ("sitemap-articles-%s.xml" % lang),
                          _urlset_xml(entries))
        per_lang[lang] = len(entries)
        expected["articles-%s" % lang] = len(entries)

    cat_entries = []
    for lang in LANGS:
        for cat in config["categories"]:
            n_items = sum(1 for a in articles if a["_cat_id"] == cat["id"])
            n_pages = max(1, int(math.ceil(n_items / float(PAGE_SIZE))))
            for page_num in range(1, n_pages + 1):
                cat_entries.append(
                    (abs_url(config, category_url(lang, cat["id"], page_num)),
                     feed_lastmod))
    atomic_write_text(out_dir / "sitemap-categories.xml", _urlset_xml(cat_entries))
    expected["categories"] = len(cat_entries)

    state_entries = [(abs_url(config, state_url(lang, sid)), feed_lastmod)
                     for lang in LANGS for _name, sid in states_sorted]
    atomic_write_text(out_dir / "sitemap-states.xml", _urlset_xml(state_entries))
    expected["states"] = len(state_entries)

    district_entries = [(abs_url(config, district_url(lang, r["district_id"])),
                         feed_lastmod)
                        for lang in LANGS for r in records]
    atomic_write_text(out_dir / "sitemap-districts.xml",
                      _urlset_xml(district_entries))
    expected["districts"] = len(district_entries)

    page_paths = ["/hi/", "/en/"]
    for lang in LANGS:
        for page_cfg in config["legal_pages"]:
            page_paths.append("/%s/%s/" % (lang, page_cfg["slug"]))
        page_paths += ["/%s/my/" % lang, "/%s/search/" % lang,
                       "/%s/districts/" % lang]
    atomic_write_text(out_dir / "sitemap-pages.xml", _urlset_xml(
        [(abs_url(config, p), feed_lastmod) for p in page_paths]))
    expected["pages"] = len(page_paths)

    index_parts = ['<?xml version="1.0" encoding="UTF-8"?>',
                   '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for child in SITEMAP_CHILDREN:
        index_parts.append("<sitemap><loc>%s</loc><lastmod>%s</lastmod></sitemap>"
                           % (_xml_escape(abs_url(config, "/" + child)),
                              _xml_escape(feed_lastmod)))
    index_parts.append("</sitemapindex>")
    atomic_write_text(out_dir / "sitemap.xml", "\n".join(index_parts) + "\n")
    expected["index_children"] = len(SITEMAP_CHILDREN)

    # Google News sitemap: only articles inside the last 48 hours
    # relative to the feed's updatedAt; one entry per language URL, each
    # carrying its own publication language and the feed's own title.
    cutoff = reference - timedelta(hours=48)
    news_parts = ['<?xml version="1.0" encoding="UTF-8"?>',
                  '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                  'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">']
    news_count = 0
    for art in articles:
        published = parse_iso(art.get("publishedAt"))
        if published is None or published < cutoff or published > reference:
            continue
        for lang in LANGS:
            title = (art.get(lang) or {}).get("title", "")
            news_parts.append(
                "<url><loc>%s</loc><news:news><news:publication>"
                "<news:name>PrimeFeed</news:name>"
                "<news:language>%s</news:language></news:publication>"
                "<news:publication_date>%s</news:publication_date>"
                "<news:title>%s</news:title></news:news></url>"
                % (_xml_escape(abs_url(config, article_url(lang, art["id"]))),
                   lang, _xml_escape(art.get("publishedAt", "")),
                   _xml_escape(title)))
            news_count += 1
    news_parts.append("</urlset>")
    atomic_write_text(out_dir / "news-sitemap.xml", "\n".join(news_parts) + "\n")
    expected["news"] = news_count

    base = (config.get("base_url") or "").strip().rstrip("/")
    robots = ["# PrimeFeed — robots.txt (generated every build)",
              "User-agent: *",
              "Allow: /",
              ""]
    if not base:
        robots.append("# NOTE (staging): base_url is not configured yet, so the")
        robots.append("# Sitemap lines below use root-relative paths. Setting")
        robots.append("# base_url in site_config.json at launch makes them")
        robots.append("# absolute automatically on the next build.")
    robots.append("Sitemap: %s" % abs_url(config, "/sitemap.xml"))
    robots.append("Sitemap: %s" % abs_url(config, "/news-sitemap.xml"))
    atomic_write_text(out_dir / "robots.txt", "\n".join(robots) + "\n")

    # llms.txt — AI assistants (ChatGPT etc.) ke liye PrimeFeed ka sahi
    # parichay (Deepak order 2027-01-01). Source file website/llms.txt.
    _llms = HERE / "llms.txt"
    if _llms.exists():
        atomic_write_text(out_dir / "llms.txt",
                          _llms.read_text(encoding="utf-8"))

    # CNAME — GitHub Pages custom domain must ride inside the deploy
    # artifact, otherwise each Actions deploy drops primefeedindia.com.
    if base:
        host = base.split("://", 1)[-1].split("/", 1)[0]
        if host and not host.endswith(".github.io"):
            atomic_write_text(out_dir / "CNAME", host + "\n")

    # IndexNow key — Bing/Yandex ko nayi khabar turant batane ke liye
    # (Deepak order 2027-01-01: search me website dikhe). Key file
    # root par rehti hai; ping build ke baad alag se hota hai.
    atomic_write_text(out_dir / ("%s.txt" % INDEXNOW_KEY), INDEXNOW_KEY + "\n")

    # favicon.ico — root par logo, taaki Google search result me
    # PrimeFeed ka logo dikhe, generic globe nahi (Deepak order
    # 2027-01-02). Multi-size ICO (16/32/48) app-icon se bana,
    # base64 text file me rakha hai kyunki snapshot push UTF-8 only hai.
    _fav = HERE / "favicon.ico.b64"
    if _fav.exists():
        atomic_write_bytes(
            out_dir / "favicon.ico",
            base64.b64decode(_fav.read_text(encoding="utf-8")))

    # ads.txt — AdSense authorised-sellers line for the PrimeFeed
    # publisher account (added 26 Nov 2026 for the website review).
    atomic_write_text(out_dir / "ads.txt",
                      "google.com, pub-8998980578380081, DIRECT, "
                      "f08c47fec0942fa0\n")

    # app-ads.txt — AdMob authorised-sellers line; AdMob looks for it
    # at the domain root (added 30 Dec 2026, security fix).
    atomic_write_text(out_dir / "app-ads.txt",
                      "google.com, pub-8998980578380081, DIRECT, "
                      "f08c47fec0942fa0\n")

    brand = config.get("brand") or {}
    manifest = {"name": "PrimeFeed", "short_name": "PrimeFeed",
                "description": config.get("tagline_en", ""),
                "lang": "hi", "start_url": "/hi/", "scope": "/",
                "display": "standalone",
                "background_color": brand.get("paper", "#f7f8fa"),
                "theme_color": brand.get("navy", "#0d1b33")}
    icons = []
    for fname, sizes in (("icon-192.png", "192x192"),
                         ("icon-512.png", "512x512"),
                         ("apple-touch-icon.png", "180x180")):
        if (HERE / "assets" / "icons" / fname).exists():
            icons.append({"src": "/assets/icons/%s" % fname, "sizes": sizes,
                          "type": "image/png", "purpose": "any"})
    if icons:
        manifest["icons"] = icons
    atomic_write_text(out_dir / "manifest.webmanifest",
                      json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    # Service worker: offline copies of pages/assets the reader has
    # already visited. The cache name carries the feed updatedAt, so a
    # new build's worker replaces the old cache on activate. Deliberately
    # minimal: no background or alerting features of any kind.
    version = re.sub(r"[^0-9A-Za-z]+", "-",
                     feed.get("updatedAt", "")).strip("-") or "v1"
    sw = """/* PrimeFeed service worker — offline reading for visited pages.
   HTML/navigation: network-first (fresh news always wins), cache is
   only the offline fallback. Static assets: cache-first runtime
   caching. Versioned per build (feed updatedAt).
   Generated by build_site.py; do not edit the output copy. */
var CACHE = "primefeed-%s";
var CORE = ["/hi/", "/en/", "/assets/css/site.css", "/assets/js/site.js",
            "/manifest.webmanifest"];
self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) {
    return c.addAll(CORE);
  }).then(function () { return self.skipWaiting(); }));
});
self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.map(function (k) {
      return k === CACHE ? null : caches.delete(k);
    }));
  }).then(function () { return self.clients.claim(); }));
});
self.addEventListener("fetch", function (e) {
  var req = e.request;
  if (req.method !== "GET") return;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  var accept = req.headers.get("accept") || "";
  var isPage = req.mode === "navigate" ||
               accept.indexOf("text/html") !== -1;
  if (isPage) {
    // Network-first: a saved old homepage must never hide fresh news.
    // Cache is only for offline reading of visited pages.
    e.respondWith(fetch(req).then(function (res) {
      if (res && res.ok) {
        var copy = res.clone();
        caches.open(CACHE).then(function (c) { c.put(req, copy); });
      }
      return res;
    }).catch(function () {
      return caches.match(req);
    }));
    return;
  }
  // Static assets (css/js/images): cache-first is fine.
  e.respondWith(caches.match(req).then(function (hit) {
    if (hit) return hit;
    return fetch(req).then(function (res) {
      if (res && res.ok) {
        var copy = res.clone();
        caches.open(CACHE).then(function (c) { c.put(req, copy); });
      }
      return res;
    });
  }));
});
""" % version
    atomic_write_text(out_dir / "sw.js", sw)
    return expected


def _sitemap_url_count(path, entry_tag):
    """Count entries in a generated sitemap file by parsing it."""
    try:
        root = ET.parse(str(path)).getroot()
    except (OSError, ET.ParseError):
        return -1
    return sum(1 for el in root.iter()
               if el.tag.rsplit("}", 1)[-1] == entry_tag)


# --------------------------------------------------------------------------
# Main — Phase 4: live mode + incremental build + failure isolation.
# The generator only READS the live feed and WRITES website/ + the output
# dir. It never opens the feed for writing, never calls pf_upload.py and
# never touches the repo. Every output page is written atomically (temp
# file in the same directory + rename). A feed that cannot be read/parsed
# aborts the build BEFORE anything in the output dir is touched.
# --------------------------------------------------------------------------


def _fail(msg):
    print("BUILD FAILED: %s" % msg, file=sys.stderr)
    return 2


def main(argv=None):
    parser = argparse.ArgumentParser(description="PrimeFeed website generator (Phase 4)")
    parser.add_argument("--snapshot", default=str(HERE / "feed_snapshot.json"))
    parser.add_argument("--config", default=str(HERE / "site_config.json"))
    parser.add_argument("--strings", default=str(HERE / "strings.json"))
    parser.add_argument("--locations", default=str(HERE.parent / "discovery" / "location_ids.json"))
    parser.add_argument("--registry", default=str(HERE.parent / "discovery" / "district_registry.json"))
    parser.add_argument("--out", default=str(HERE.parent / "website_staging"))
    parser.add_argument("--live", action="store_true",
                        help="copy the current live feed to feed_snapshot.json first, then build from that copy")
    parser.add_argument("--live-source", default=None,
                        help="live feed path (default: PF_LIVE_FEED env or ../articles.json)")
    parser.add_argument("--cache", default=None,
                        help="build cache path (default: website/build_cache.json)")
    parser.add_argument("--log", default=None,
                        help="build log path (default: website/build_log.txt)")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    cache_path = Path(args.cache) if args.cache else HERE / "build_cache.json"
    log_path = Path(args.log) if args.log else HERE / "build_log.txt"
    mode = "live" if args.live else "snapshot"

    # --- Load + parse the feed copy FIRST. Any failure aborts before
    # --- staging (or, in live mode, the stored snapshot) is touched.
    feed_sha = ""
    live_source = ""
    if args.live:
        live_source = args.live_source or os.environ.get("PF_LIVE_FEED") \
            or str(HERE.parent / "articles.json")
        try:
            raw = Path(live_source).read_bytes()
        except OSError as exc:
            return _fail("cannot read live feed %s: %s" % (live_source, exc))
        feed_sha = hashlib.sha256(raw).hexdigest()
        try:
            feed = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            return _fail("live feed %s is not valid JSON (%s); staging untouched"
                         % (live_source, exc))
        if not isinstance(feed, dict) or not isinstance(feed.get("articles"), list):
            return _fail("live feed %s has no articles list; staging untouched" % live_source)
        # Atomically replace the stored snapshot with this one copy; the
        # whole build below works from this copy only.
        atomic_write_bytes(Path(args.snapshot), raw)
    else:
        try:
            raw = Path(args.snapshot).read_bytes()
            feed = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            return _fail("cannot parse snapshot %s: %s; staging untouched"
                         % (args.snapshot, exc))
        if not isinstance(feed, dict) or not isinstance(feed.get("articles"), list):
            return _fail("snapshot %s has no articles list; staging untouched" % args.snapshot)
        feed_sha = hashlib.sha256(raw).hexdigest()

    # --- Load everything else before touching staging.
    try:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        strings_all = json.loads(Path(args.strings).read_text(encoding="utf-8"))
        locations = Locations(json.loads(Path(args.locations).read_text(encoding="utf-8")))
        globals()["_LOCATIONS"] = locations
        registry_data = json.loads(Path(args.registry).read_text(encoding="utf-8"))
        templates = load_templates(HERE / "templates")
    except (OSError, ValueError) as exc:
        return _fail("cannot load build inputs: %s; staging untouched" % exc)
    records = registry_data.get("districts")
    if not isinstance(records, list):
        records = registry_data.get("registry") or []
    districts_by_state = {}
    for record in records:
        districts_by_state.setdefault(record["state_id"], []).append(record)
    for group in districts_by_state.values():
        group.sort(key=lambda r: r.get("name_en") or "")
    states_sorted = sorted(locations.state_ids.items(), key=lambda kv: kv[0])

    articles = list(feed.get("articles") or [])
    current_ids = [a.get("id", "") for a in articles]
    content_hashes = {a.get("id", ""): article_content_hash(a) for a in articles}
    env_hash = build_env_hash(args.config, args.strings)
    env_changed = True
    old_cache = {}
    if cache_path.exists():
        try:
            old_cache = json.loads(cache_path.read_text(encoding="utf-8"))
            env_changed = old_cache.get("env_hash") != env_hash
        except (OSError, ValueError):
            old_cache = {}
            env_changed = True
    old_hashes = old_cache.get("articles") or {}

    resolve = build_category_resolver(config)
    for art in articles:
        art["_cat_id"] = resolve(art.get("category"))
    others = sum(1 for a in articles if a["_cat_id"] == "others")

    reference = parse_iso(feed.get("updatedAt"))
    if reference is None:
        stamps = [parse_iso(a.get("publishedAt")) for a in articles]
        stamps = [x for x in stamps if x]
        reference = max(stamps) if stamps else datetime.now(timezone.utc)
    min_dt = datetime.min.replace(tzinfo=timezone.utc)

    log = ["PrimeFeed website build (Phase 6)",
           "mode: %s" % mode,
           "snapshot: %s" % args.snapshot,
           "output:   %s" % out_dir]
    if args.live:
        log.append("live source: %s" % live_source)
    log.append("feed articles: %d" % len(articles))
    log.append("feed updatedAt: %s" % feed.get("updatedAt", ""))
    log.append("feed sha256 at copy time: %s" % feed_sha)
    log.append("build env hash: %s (changed: %s)" % (env_hash, env_changed))

    # --- Date sanity: flag, never silently fix.
    future, missing = [], []
    for art in articles:
        published = parse_iso(art.get("publishedAt"))
        if published and published > reference:
            future.append(art.get("id"))
        for lang in LANGS:
            data = art.get(lang) or {}
            if not data.get("title") or not data.get("body"):
                missing.append("%s (%s title/body)" % (art.get("id"), lang))
    log.append("date sanity: future-dated vs feed updatedAt: %d" % len(future))
    for fid in future:
        log.append("  WARN future-dated article (left as-is): %s" % fid)
    log.append("date sanity: missing hi/en title or body: %d" % len(missing))
    for mid in missing:
        log.append("  WARN missing title/body (left as-is): %s" % mid)
    articles.sort(key=lambda a: parse_iso(a.get("publishedAt")) or min_dt, reverse=True)

    by_state, by_district, unresolved = index_locations(articles, locations)
    covered_districts = len(by_district)

    # --- Staging preparation: NEVER wipe the tree. List-page areas are
    # --- cleared for regeneration; article pages are kept (incremental).
    out_dir.mkdir(parents=True, exist_ok=True)
    legal_slugs = [p["slug"] for p in config["legal_pages"]]
    for lang in LANGS:
        for sub in ("category", "state", "district", "districts", "search", "my"):
            d = out_dir / lang / sub
            if d.exists():
                shutil.rmtree(d)
        for slug in legal_slugs:
            d = out_dir / lang / slug
            if d.exists():
                shutil.rmtree(d)
        home_file = out_dir / lang / "index.html"
        if home_file.exists():
            home_file.unlink()

    # --- Deletions: only now, after the new feed parsed successfully.
    current_set = set(current_ids)
    # Deletion candidates: the cache, PLUS any article page already on
    # disk (a cold cache must not strand pages of feed-removed articles
    # in staging — the feed is the only place articles are removed and
    # the website follows it).
    disk_ids = set()
    for lang in LANGS:
        news_dir = out_dir / lang / "news"
        if news_dir.exists():
            disk_ids.update(d.name for d in news_dir.iterdir() if d.is_dir())
    deleted_ids = sorted((set(old_hashes) | disk_ids) - current_set)
    deleted_pages = 0
    for aid in deleted_ids:
        for lang in LANGS:
            d = out_dir / lang / "news" / aid
            if d.exists():
                shutil.rmtree(d)
                deleted_pages += 1

    counts = {"category_pages": 0, "legal_pages": 0, "state_pages": 0,
              "district_pages": 0, "directory_pages": 0,
              "search_index_entries": {}}
    atomic_write_text(out_dir / "index.html", render_template("redirect", {}, templates))

    # --- Article pages: incremental.
    rendered_ids, skipped_ids = [], []
    for art in articles:
        aid = art["id"]
        targets = [out_dir / lang / "news" / aid / "index.html" for lang in LANGS]
        if (not env_changed and old_hashes.get(aid) == content_hashes[aid]
                and all(t.exists() for t in targets)):
            skipped_ids.append(aid)
            continue
        for lang, target in zip(LANGS, targets):
            page_html = build_article_page(config, strings_all, feed, art,
                                           articles, templates, lang,
                                           reference, locations)
            atomic_write_text(target, page_html)
        rendered_ids.append(aid)

    # --- List pages: regenerated every build.
    list_pages = 1  # root redirect
    for lang in LANGS:
        home_html = build_homepage(config, strings_all, feed, articles,
                                   templates, lang, reference, locations, log)
        atomic_write_text(out_dir / lang / "index.html", home_html)
        list_pages += 1
        counts["category_pages"] += build_category_pages(
            config, strings_all, feed, articles, templates, lang, reference, out_dir)
        counts["search_index_entries"][lang] = build_search_and_my(
            config, strings_all, feed, articles, templates, lang, reference, out_dir)
        counts["legal_pages"] += len(build_legal_pages(
            config, strings_all, feed, templates, lang, reference, out_dir))
        counts["state_pages"] += build_state_pages(
            config, strings_all, feed, templates, lang, reference, out_dir,
            states_sorted, districts_by_state, by_state, by_district)
        counts["district_pages"] += build_district_pages(
            config, strings_all, feed, templates, lang, reference, out_dir,
            records, districts_by_state, by_state, by_district)
        counts["directory_pages"] += build_districts_index(
            config, strings_all, feed, templates, lang, reference, out_dir,
            states_sorted, districts_by_state, by_district)
    list_pages += (counts["category_pages"] + counts["legal_pages"]
                   + counts["state_pages"] + counts["district_pages"]
                   + counts["directory_pages"] + 2 * 2)  # + search & my pages

    assets_src = HERE / "assets"
    if assets_src.exists():
        shutil.copytree(assets_src, out_dir / "assets", dirs_exist_ok=True)
    for lang in LANGS:
        idx = []
        for a in articles:
            data = a.get(lang) or {}
            idx.append({"id": a["id"], "title": data.get("title", ""),
                        "summary": data.get("summary", ""),
                        "category": a["_cat_id"], "state": a.get("state") or "",
                        "district": a.get("district") or "",
                        "publishedAt": a.get("publishedAt", ""),
                        "url": article_url(lang, a["id"])})
        idx_path = out_dir / "assets" / "search" / ("%s.json" % lang)
        atomic_write_text(idx_path, json.dumps(idx, ensure_ascii=False))

    # --- Phase 6 root files: sitemaps, news sitemap, robots, manifest, SW.
    sitemap_expected = build_root_files(config, feed, articles, states_sorted,
                                        records, out_dir, reference)

    # --- Page-inventory diff.
    def _count_news(lang):
        base = out_dir / lang / "news"
        if not base.exists():
            return 0, set()
        ids = {p.parent.name for p in base.glob("*/index.html")}
        return len(ids), ids

    inv_lines, inv_ok = [], True
    total_actual = 0
    for lang in LANGS:
        n, ids = _count_news(lang)
        total_actual += n
        miss = sorted(current_set - ids)
        extra = sorted(ids - current_set)
        inv_lines.append("inventory %s news: expected %d actual %d missing %d extra %d"
                         % (lang, len(articles), n, len(miss), len(extra)))
        for x in miss[:20]:
            inv_lines.append("  MISSING article page: %s/news/%s" % (lang, x))
        for x in extra[:20]:
            inv_lines.append("  EXTRA article page: %s/news/%s" % (lang, x))
        if miss or extra:
            inv_ok = False
    expected_cat = 0
    for cat in config["categories"]:
        n_items = sum(1 for a in articles if a["_cat_id"] == cat["id"])
        expected_cat += max(1, int(math.ceil(n_items / float(PAGE_SIZE))))
    expected_cat *= len(LANGS)
    actual_cat = sum(1 for lang in LANGS
                     for _ in (out_dir / lang / "category").rglob("index.html"))
    inv_lines.append("inventory category: expected %d actual %d"
                     % (expected_cat, actual_cat))
    if expected_cat != actual_cat:
        inv_ok = False
    for label, expected_n, got in (
            ("state", len(states_sorted) * len(LANGS), counts["state_pages"]),
            ("district", len(records) * len(LANGS), counts["district_pages"]),
            ("directory", len(LANGS), counts["directory_pages"])):
        actual_n = sum(1 for lang in LANGS
                       for _ in (out_dir / lang / label).rglob("index.html")) \
            if label != "directory" else \
            sum(1 for lang in LANGS if (out_dir / lang / "districts" / "index.html").exists())
        inv_lines.append("inventory %s: expected %d actual %d"
                         % (label, expected_n, actual_n))
        if expected_n != actual_n:
            inv_ok = False
    for lang in LANGS:
        entries = counts["search_index_entries"].get(lang)
        inv_lines.append("inventory search index %s: expected %d actual %s"
                         % (lang, len(articles), entries))
        if entries != len(articles):
            inv_ok = False
    # --- Phase 6: sitemap URL counts must match the page inventory.
    sitemap_checks = (
        ("articles-hi", "sitemap-articles-hi.xml", "url", len(articles)),
        ("articles-en", "sitemap-articles-en.xml", "url", len(articles)),
        ("categories", "sitemap-categories.xml", "url", actual_cat),
        ("states", "sitemap-states.xml", "url", len(states_sorted) * len(LANGS)),
        ("districts", "sitemap-districts.xml", "url", len(records) * len(LANGS)),
        ("pages", "sitemap-pages.xml", "url", sitemap_expected["pages"]),
        ("news", "news-sitemap.xml", "url", sitemap_expected["news"]),
        ("index", "sitemap.xml", "sitemap", len(SITEMAP_CHILDREN)),
    )
    for label, fname, tag, expected_n in sitemap_checks:
        actual_n = _sitemap_url_count(out_dir / fname, tag)
        inv_lines.append("inventory sitemap %s: expected %d actual %d"
                         % (label, expected_n, actual_n))
        if actual_n != expected_n:
            inv_ok = False
    for fname in ("robots.txt", "manifest.webmanifest", "sw.js"):
        present = (out_dir / fname).exists()
        inv_lines.append("inventory root file %s: %s"
                         % (fname, "present" if present else "MISSING"))
        if not present:
            inv_ok = False

    log.append("articles rendered: %d (%d pages)" % (len(rendered_ids), len(rendered_ids) * 2))
    log.append("articles skipped-unchanged: %d" % len(skipped_ids))
    log.append("articles deleted: %d (%d pages)" % (len(deleted_ids), deleted_pages))
    for aid in deleted_ids:
        log.append("  deleted article: %s" % aid)
    log.append("list pages regenerated: %d" % list_pages)
    log.append("snapshot articles: %d" % len(articles))
    log.append("article pages: %d | category pages: %d | legal pages: %d"
               % (total_actual, counts["category_pages"], counts["legal_pages"]))
    log.append("search index entries: %s" % counts["search_index_entries"])
    log.append("unresolved->others: %d" % others)
    log.append("state pages: %d | district pages: %d | directory pages: %d"
               % (counts["state_pages"], counts["district_pages"],
                  counts["directory_pages"]))
    log.append("registry districts: %d | covered districts (computed): %d"
               % (len(records), covered_districts))
    log.append("district-tagged articles unresolved: %d" % len(unresolved))
    for art in unresolved:
        log.append("  unresolved district: state=%r district=%r id=%s"
                   % (art.get("state"), art.get("district"), art.get("id")))
    log.extend(inv_lines)
    log.append("inventory: %s" % ("PASS" if inv_ok else "FAIL"))
    atomic_write_text(log_path, "\n".join(log) + "\n")
    print("\n".join(log))
    if not inv_ok:
        return _fail("page inventory mismatch (see build log)")
    # Cache is written only after a fully successful, inventory-clean build.
    atomic_write_text(cache_path, json.dumps(
        {"env_hash": env_hash, "generator": GENERATOR_VERSION,
         "feed_updatedAt": feed.get("updatedAt", ""), "feed_sha256": feed_sha,
         "articles": content_hashes}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
