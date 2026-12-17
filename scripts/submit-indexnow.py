#!/usr/bin/env python3
"""Submit all sitemap.xml URLs for raisemarkai.com to IndexNow."""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

HOST = "raisemarkai.com"
ENDPOINT = "https://api.indexnow.org/indexnow"
KEY_FILE_RE = re.compile(r"^[0-9a-f]{32}\.txt$")


def find_key_file(root: Path, explicit: str | None) -> Path:
    if explicit:
        path = (root / explicit) if not Path(explicit).is_absolute() else Path(explicit)
        if not path.is_file():
            raise FileNotFoundError(f"Key file not found: {path}")
        return path
    matches = sorted(p for p in root.iterdir() if p.is_file() and KEY_FILE_RE.match(p.name))
    if len(matches) != 1:
        raise ValueError(f"Expected exactly 1 <32-hex>.txt IndexNow file in {root}, found {len(matches)}")
    return matches[0]


def read_sitemap_urls(sitemap_path: Path) -> list[str]:
    tree = ET.parse(sitemap_path)
    root = tree.getroot()
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [el.text.strip() for el in root.findall(".//sm:loc", ns) if el.text and el.text.strip()]
    if not urls:
        raise ValueError(f"No <loc> URLs found in {sitemap_path}")
    return urls


def main() -> int:
    parser = argparse.ArgumentParser(description="Submit sitemap.xml URLs to IndexNow.")
    parser.add_argument("--key-file", default=None, help="Optional IndexNow key filename in repo root.")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    key_path = find_key_file(root, args.key_file)
    key = key_path.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9a-f]{32}", key):
        raise ValueError(f"Invalid IndexNow key format in {key_path.name}")

    key_location = f"https://{HOST}/{key_path.name}"
    req = urllib.request.Request(key_location, headers={"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        live_key = resp.read().decode("utf-8", "replace").strip()
        if resp.status != 200 or live_key != key:
            raise RuntimeError(f"Verification mismatch at {key_location}: HTTP {resp.status}")

    urls = read_sitemap_urls(root / "sitemap.xml")
    payload = json.dumps({
        "host": HOST,
        "key": key,
        "keyLocation": key_location,
        "urlList": urls,
    }).encode("utf-8")

    post_req = urllib.request.Request(
        ENDPOINT,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "RaiseMark-IndexNow/1.0",
        },
    )
    try:
        with urllib.request.urlopen(post_req, timeout=15) as resp:
            status = resp.status
            body = resp.read().decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as err:
        err_body = err.read().decode("utf-8", "replace").strip()
        print(f"ERROR: IndexNow returned HTTP {err.code}: {err_body}", file=sys.stderr)
        return 1

    print(f"IndexNow HTTP {status}: submitted {len(urls)} URLs via {key_location} ({body or 'accepted'})")
    return 0 if status in (200, 202) else 1


if __name__ == "__main__":
    sys.exit(main())
