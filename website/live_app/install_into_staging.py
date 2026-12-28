#!/usr/bin/env python3
"""Install the LIVE (app-style) news reader into website staging:
1) copy live_app/index.html -> <staging>/live/index.html
2) inject a LIVE banner right after <body id="top"> on the hi/en homepages
   (idempotent — skips if the banner marker is already present).
Run AFTER build_site.py, BEFORE snapshotting staging for a deploy.
Usage: python3 install_into_staging.py [staging_dir]
"""
import pathlib, shutil, sys

HERE = pathlib.Path(__file__).resolve().parent
STAGING = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent.parent / "website_staging"
MARKER = "pf-live-banner"

BANNERS = {
    "hi": '<div class="pf-live-banner" style="background:#e63229;color:#fff;text-align:center;padding:10px 12px;font-weight:700;font-size:15px"><a href="/live/" style="color:#fff;text-decoration:none">🔴 LIVE — ऐप जैसी ताज़ा खबरें यहाँ पढ़ें: खबरें अपने-आप अपडेट होती हैं →</a></div>',
    "en": '<div class="pf-live-banner" style="background:#e63229;color:#fff;text-align:center;padding:10px 12px;font-weight:700;font-size:15px"><a href="/live/" style="color:#fff;text-decoration:none">🔴 LIVE — Read app-style fresh news here: updates automatically →</a></div>',
}


def main():
    dest = STAGING / "live"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(HERE / "index.html", dest / "index.html")
    print("live app installed:", dest / "index.html")
    for lang, banner in BANNERS.items():
        page = STAGING / lang / "index.html"
        html = page.read_text(encoding="utf-8")
        if MARKER in html:
            print(lang, "banner already present, skipped")
            continue
        anchor = '<body id="top">'
        assert anchor in html, f"anchor missing in {page}"
        html = html.replace(anchor, anchor + "\n" + banner, 1)
        page.write_text(html, encoding="utf-8")
        print(lang, "banner injected")


if __name__ == "__main__":
    main()
