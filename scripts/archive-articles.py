#!/usr/bin/env python3
"""Move briefings published more than 364 days ago from articles.html to articles-archive.html.

js/archive.js makes the same move in the browser on the day it is due; this script
writes it into the static HTML. deploy-staging.sh runs it on every deploy.
Article files and URLs are never changed.

Usage: scripts/archive-articles.py [--check] [--today YYYY-MM-DD]
  --check   validate and report only; write nothing
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ARCHIVE_AFTER_DAYS = 364  # keep the same as js/archive.js
SITE = "https://raisemarkai.com"
ROOT = Path(__file__).resolve().parent.parent

CARD_RE = re.compile(r'[ \t]*<article class="article-card".*?</article>\n', re.S)
HREF_RE = re.compile(r'href="(article-[^"]+\.html)"')
CARD_DATE_RE = re.compile(r'data-published="(\d{4}-\d{2}-\d{2})"')
SCHEMA_DATE_RE = re.compile(r'"datePublished":\s*"(\d{4}-\d{2}-\d{2})"')
HAS_PART_RE = re.compile(r'"hasPart": \[.*?\]', re.S)
ARCHIVE_GRID = '<div class="articles-grid" data-articles="archive">\n'


def briefings(html: str) -> list[tuple[str, date, str]]:
    """Return (filename, published, card markup) for each briefing card; skips the live tracker card."""
    found = []
    for card in CARD_RE.findall(html):
        href = HREF_RE.search(card)
        if not href:
            continue
        name = href.group(1)
        page = (ROOT / name).read_text(encoding="utf-8")
        schema_date = SCHEMA_DATE_RE.search(page)
        card_date = CARD_DATE_RE.search(card)
        if not schema_date:
            sys.exit(f"Error: {name} has no datePublished.")
        if not card_date or card_date.group(1) != schema_date.group(1):
            sys.exit(f'Error: the card for {name} needs data-published="{schema_date.group(1)}".')
        if 'src="js/archive.js"' not in page:
            sys.exit(f"Error: {name} does not load js/archive.js.")
        found.append((name, date.fromisoformat(card_date.group(1)), card))
    return found


def set_has_part(html: str, names: list[str]) -> str:
    entries = ",\n".join(
        " " * 16 + '{\n'
        + " " * 20 + '"@type": "Article",\n'
        + " " * 20 + f'"@id": "{SITE}/{name}#article",\n'
        + " " * 20 + f'"url": "{SITE}/{name}"\n'
        + " " * 16 + '}'
        for name in names
    )
    block = f'"hasPart": [\n{entries}\n            ]' if names else '"hasPart": []'
    html, count = HAS_PART_RE.subn(lambda _: block, html)
    if count != 1:
        sys.exit("Error: expected one hasPart list in the page schema.")
    return html


def update_sitemap(xml: str, today: date) -> str:
    """List the archive once it has content, and stamp both index pages as changed."""
    if f"{SITE}/articles-archive.html" not in xml:
        xml = xml.replace("</urlset>", (
            f"  <url>\n    <loc>{SITE}/articles-archive.html</loc>\n    <lastmod>{today}</lastmod>\n"
            "    <changefreq>monthly</changefreq>\n    <priority>0.4</priority>\n  </url>\n</urlset>"))
    return re.sub(
        rf"(<loc>{re.escape(SITE)}/articles(?:-archive)?\.html</loc>\s*<lastmod>)[^<]+",
        rf"\g<1>{today}", xml)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    args = parser.parse_args()

    paths = [ROOT / "articles.html", ROOT / "articles-archive.html", ROOT / "sitemap.xml"]
    current_html, archive_html, sitemap = (p.read_text(encoding="utf-8") for p in paths)
    current, archived = briefings(current_html), briefings(archive_html)

    listed = {name for name, _, _ in current + archived}
    missing = sorted(p.name for p in ROOT.glob("article-*.html") if p.name not in listed)
    if missing:
        print(f"Warning: not listed on either page: {', '.join(missing)}")

    moving = [b for b in current if (args.today - b[1]).days > ARCHIVE_AFTER_DAYS]
    if not moving:
        print("Archive: nothing to move.")
        return

    homepage = (ROOT / "index.html").read_text(encoding="utf-8")
    for name, published, card in moving:
        print(f"Archive: {'due' if args.check else 'moved'}: {name} (published {published})")
        if f'href="{name}"' in homepage:
            print(f"  Note: the homepage still features {name}.")
        current_html = current_html.replace(card, "")
    if args.check:
        return

    for _, _, card in archived:
        archive_html = archive_html.replace(card, "")
    archived = sorted(archived + moving, key=lambda b: b[1], reverse=True)
    if archive_html.count(ARCHIVE_GRID) != 1:
        sys.exit("Error: archive grid not found in articles-archive.html.")
    archive_html = archive_html.replace(ARCHIVE_GRID, ARCHIVE_GRID + "".join(c for _, _, c in archived))

    current_html = set_has_part(current_html, [b[0] for b in current if b not in moving])
    archive_html = set_has_part(archive_html, [b[0] for b in archived])
    for path, text in zip(paths, (current_html, archive_html, update_sitemap(sitemap, args.today))):
        path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
