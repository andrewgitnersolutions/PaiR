#!/usr/bin/env python3
"""Synchronize and validate ai-policy-tracker.html static HTML against DATA/LINKS."""

from __future__ import annotations

import argparse
import difflib
import html
import json
import re
import sys
from pathlib import Path

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
}
VALID_STATUSES = {"Mandate", "Guidance", "Emerging"}
URG_RANK = {"High": 3, "Med": 2, "Low": 1}
BADGE_CLASS = {
    "Mandate": "b-mandate",
    "Guidance": "b-guidance",
    "Emerging": "b-emerging",
}
URG_CLASS = {
    "High": "urg-high",
    "Med": "urg-med",
    "Low": "urg-low",
}


class JSParser:
    """Minimal recursive-descent parser for JS object/array literals and string concat."""

    def __init__(self, src: str, env: dict[str, str] | None = None) -> None:
        self.src = src
        self.n = len(src)
        self.i = 0
        self.env = env or {}

    def _skip_ws(self) -> None:
        while self.i < self.n:
            ch = self.src[self.i]
            if ch.isspace():
                self.i += 1
            elif self.src.startswith("//", self.i):
                nl = self.src.find("\n", self.i)
                self.i = self.n if nl == -1 else nl + 1
            elif self.src.startswith("/*", self.i):
                end = self.src.find("*/", self.i + 2)
                if end == -1:
                    raise ValueError("Unterminated block comment in JS literal")
                self.i = end + 2
            else:
                break

    def _peek(self) -> str:
        self._skip_ws()
        return self.src[self.i] if self.i < self.n else ""

    def _parse_string(self) -> str:
        quote = self.src[self.i]
        self.i += 1
        out: list[str] = []
        while self.i < self.n:
            ch = self.src[self.i]
            self.i += 1
            if ch == quote:
                return "".join(out)
            if ch == "\\":
                if self.i >= self.n:
                    raise ValueError("Unterminated escape in JS string")
                esc = self.src[self.i]
                self.i += 1
                if esc == "n":
                    out.append("\n")
                elif esc == "r":
                    out.append("\r")
                elif esc == "t":
                    out.append("\t")
                elif esc == "u":
                    hex_digits = self.src[self.i : self.i + 4]
                    out.append(chr(int(hex_digits, 16)))
                    self.i += 4
                else:
                    out.append(esc)
            else:
                out.append(ch)
        raise ValueError("Unterminated string literal")

    def _parse_ident(self) -> str:
        start = self.i
        while self.i < self.n and (self.src[self.i].isalnum() or self.src[self.i] in "_$"):
            self.i += 1
        if self.i == start:
            raise ValueError(f"Expected identifier at position {self.i}")
        return self.src[start:self.i]

    def _parse_atom(self) -> object:
        ch = self._peek()
        if ch in ('"', "'"):
            return self._parse_string()
        if ch == "[":
            return self._parse_array()
        if ch == "{":
            return self._parse_object()
        ident = self._parse_ident()
        if ident in self.env:
            return self.env[ident]
        if ident == "true":
            return True
        if ident == "false":
            return False
        if ident == "null":
            return None
        raise ValueError(f"Unknown identifier {ident!r} at position {self.i}")

    def parse_expr(self) -> object:
        val = self._parse_atom()
        while self._peek() == "+":
            self.i += 1
            rhs = self._parse_atom()
            if not isinstance(val, str) or not isinstance(rhs, str):
                raise ValueError("String concatenation '+' only supported on strings")
            val = val + rhs
        return val

    def _parse_array(self) -> list[object]:
        assert self._peek() == "["
        self.i += 1
        items: list[object] = []
        while True:
            if self._peek() == "]":
                self.i += 1
                return items
            items.append(self.parse_expr())
            ch = self._peek()
            if ch == ",":
                self.i += 1
            elif ch == "]":
                continue
            else:
                raise ValueError(f"Expected ',' or ']' in array at position {self.i}")

    def _parse_object(self) -> dict[str, object]:
        assert self._peek() == "{"
        self.i += 1
        obj: dict[str, object] = {}
        while True:
            if self._peek() == "}":
                self.i += 1
                return obj
            ch = self._peek()
            if ch in ('"', "'"):
                key = self._parse_string()
            else:
                key = self._parse_ident()
            if self._peek() != ":":
                raise ValueError(f"Expected ':' after key {key!r} at position {self.i}")
            self.i += 1
            obj[key] = self.parse_expr()
            nxt = self._peek()
            if nxt == ",":
                self.i += 1
            elif nxt == "}":
                continue
            else:
                raise ValueError(f"Expected ',' or '}}' in object at position {self.i}")


def extract_js_assignment(html_text: str, var_name: str, env: dict[str, str] | None = None) -> object:
    m = re.search(rf"\bconst\s+{re.escape(var_name)}\s*=", html_text)
    if not m:
        raise ValueError(f"Could not find `const {var_name} =` in HTML")
    parser = JSParser(html_text[m.end():], env=env)
    val = parser.parse_expr()
    if parser._peek() != ";":
        raise ValueError(f"Expected ';' after `const {var_name}` expression")
    return val


def validate_data(data: list[dict[str, str]], links: dict[str, str]) -> None:
    if len(data) != 50:
        raise ValueError(f"Expected 50 states in DATA, found {len(data)}")
    abbrs = [row.get("abbr", "") for row in data]
    abbr_set = set(abbrs)
    if len(abbr_set) != 50 or abbr_set != US_STATES:
        missing = sorted(US_STATES - abbr_set)
        extra = sorted(abbr_set - US_STATES)
        raise ValueError(f"State set mismatch: missing={missing}, extra={extra}")

    for row in data:
        abbr = row["abbr"]
        status = row.get("status")
        urg = row.get("urg")
        if status not in VALID_STATUSES:
            raise ValueError(f"{abbr}: invalid status {status!r}")
        if urg not in URG_RANK:
            raise ValueError(f"{abbr}: invalid urg {urg!r}")
        for field in ("state", "deadline", "req"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError(f"{abbr}: missing or empty field {field!r}")
        if status in ("Mandate", "Guidance"):
            url = links.get(abbr, "")
            if not isinstance(url, str) or not url.strip():
                raise ValueError(f"{abbr}: {status} state must have a non-empty URL in LINKS")


def validate_jsonld_and_faq(html_text: str) -> None:
    ld_matches = re.findall(
        r'<script\s+type="application/ld\+json">\s*(.*?)\s*</script>',
        html_text,
        flags=re.DOTALL,
    )
    if not ld_matches:
        raise ValueError("Missing JSON-LD <script type='application/ld+json'> block")
    graph_data = json.loads(ld_matches[0])
    graph = graph_data.get("@graph", [])
    types = {node.get("@type"): node for node in graph if isinstance(node, dict)}
    if "Dataset" not in types:
        raise ValueError("JSON-LD @graph missing Dataset node")
    if "FAQPage" not in types:
        raise ValueError("JSON-LD @graph missing FAQPage node")

    faq_entities = types["FAQPage"].get("mainEntity", [])
    if not faq_entities:
        raise ValueError("FAQPage.mainEntity is empty")

    visible_items = re.findall(
        r'<details\s+class="faq-item">\s*<summary>(.*?)</summary>\s*'
        r'<div\s+class="faq-answer">(.*?)</div>\s*</details>',
        html_text,
        flags=re.DOTALL,
    )
    if len(visible_items) != len(faq_entities):
        raise ValueError(
            f"FAQ count mismatch: {len(visible_items)} visible <details> vs {len(faq_entities)} JSON-LD items"
        )

    def norm(text: str) -> str:
        stripped = re.sub(r"<[^>]+>", "", text)
        return " ".join(html.unescape(stripped).split())

    for idx, ((v_q, v_a), json_item) in enumerate(zip(visible_items, faq_entities), start=1):
        vq_norm = norm(v_q)
        va_norm = norm(v_a)
        jq_norm = " ".join(str(json_item.get("name", "")).split())
        ja_norm = " ".join(str(json_item.get("acceptedAnswer", {}).get("text", "")).split())
        if vq_norm != jq_norm:
            raise ValueError(f"FAQ Q{idx} mismatch:\n  visible: {vq_norm!r}\n  json-ld: {jq_norm!r}")
        if va_norm != ja_norm:
            raise ValueError(f"FAQ A{idx} mismatch:\n  visible: {va_norm!r}\n  json-ld: {ja_norm!r}")


def render_row(d: dict[str, str], links: dict[str, str]) -> str:
    abbr = html.escape(d["abbr"], quote=True)
    state_esc = html.escape(d["state"], quote=True)
    status = d["status"]
    deadline_esc = html.escape(d["deadline"], quote=True)
    req_esc = html.escape(d["req"], quote=True)
    urg = d["urg"]
    urg_rank = URG_RANK[urg]
    badge_cls = BADGE_CLASS[status]
    urg_cls = URG_CLASS[urg]

    if d["abbr"] in links:
        url_esc = html.escape(links[d["abbr"]], quote=True)
        link_cell = (
            f'<a href="{url_esc}" target="_blank" rel="noopener noreferrer" '
            f'aria-label="View guidance for {state_esc} (opens in new tab)" '
            f'style="color:var(--t-crimson);font-weight:600;text-decoration:none">View &#8599;</a>'
        )
    else:
        link_cell = '<span style="color:var(--t-mgrey)">&mdash;</span>'

    return (
        f'                        <tr data-abbr="{abbr}" data-state="{state_esc}" '
        f'data-status="{status}" data-deadline="{deadline_esc}" data-req="{req_esc}" '
        f'data-urg-rank="{urg_rank}">'
        f'<td class="st">{abbr}</td>'
        f'<td>{state_esc}</td>'
        f'<td><span class="badge {badge_cls}">{status}</span></td>'
        f'<td class="dl">{deadline_esc}</td>'
        f'<td class="req col-hide">{req_esc}</td>'
        f'<td>{link_cell}</td>'
        f'<td class="urg {urg_cls}" data-value="{urg_rank}">{urg}</td>'
        f'</tr>'
    )


def sync_html(html_text: str, updated_label: str | None) -> tuple[str, dict[str, int]]:
    bp = extract_js_assignment(html_text, "BP")
    if not isinstance(bp, str):
        raise ValueError("BP must be a string")
    data = extract_js_assignment(html_text, "DATA")
    links = extract_js_assignment(html_text, "LINKS", env={"BP": bp})

    if not isinstance(data, list) or not isinstance(links, dict):
        raise ValueError("DATA must be a list and LINKS must be an object")

    validate_data(data, links)
    validate_jsonld_and_faq(html_text)

    m_count = sum(1 for d in data if d["status"] == "Mandate")
    g_count = sum(1 for d in data if d["status"] == "Guidance")
    e_count = sum(1 for d in data if d["status"] == "Emerging")
    h_count = sum(1 for d in data if d["urg"] == "High")

    sorted_data = sorted(
        data,
        key=lambda d: (-URG_RANK[d["urg"]], d["state"].lower()),
    )
    rendered_rows = "\n".join(render_row(d, links) for d in sorted_data)

    meta_pattern = re.compile(r'<p\s+class="meta"\s+id="meta">(.*?)</p>', flags=re.DOTALL)
    meta_match = meta_pattern.search(html_text)
    if not meta_match:
        raise ValueError('Could not find <p class="meta" id="meta">...</p>')

    if updated_label is None:
        existing_meta = html.unescape(meta_match.group(1))
        upd_m = re.search(r"updated\s+(.+)$", existing_meta.strip())
        updated_label = upd_m.group(1).strip() if upd_m else "December 2026"

    updated_esc = html.escape(updated_label, quote=True)
    new_meta = (
        f'<p class="meta" id="meta">50 states &middot; {m_count} with binding mandates '
        f'&middot; {g_count} with voluntary guidance &middot; updated {updated_esc}</p>'
    )
    new_html = meta_pattern.sub(lambda _: new_meta, html_text, count=1)

    cards_pattern = re.compile(r'<div\s+class="cards"\s+id="cards">.*?</div>\s*\n', flags=re.DOTALL)
    # Match balanced single line or multi-line cards container explicitly
    cards_pattern = re.compile(r'<div\s+class="cards"\s+id="cards">.*?</div>(?=\s*\n\s*<div\s+class="controls">)', flags=re.DOTALL)
    if not cards_pattern.search(new_html):
        raise ValueError('Could not find <div class="cards" id="cards">...</div> before controls')

    new_cards = (
        f'<div class="cards" id="cards">'
        f'<div class="card crim"><div class="n">{m_count}</div><div class="l">Mandate states (law/rule)</div></div>'
        f'<div class="card"><div class="n">{g_count}</div><div class="l">Guidance states</div></div>'
        f'<div class="card"><div class="n">{e_count}</div><div class="l">Emerging / limited</div></div>'
        f'<div class="card crim"><div class="n">{h_count}</div><div class="l">High-urgency (active mandate)</div></div>'
        f'</div>'
    )
    new_html = cards_pattern.sub(lambda _: new_cards, new_html, count=1)

    tbody_pattern = re.compile(r'(<tbody\s+id="tb">)(.*?)(</tbody>)', flags=re.DOTALL)
    if not tbody_pattern.search(new_html):
        raise ValueError('Could not find <tbody id="tb">...</tbody>')

    new_tbody = f'<tbody id="tb">\n{rendered_rows}\n                        </tbody>'
    new_html = tbody_pattern.sub(lambda _: new_tbody, new_html, count=1)

    counts = {
        "Mandate": m_count,
        "Guidance": g_count,
        "Emerging": e_count,
        "High": h_count,
    }
    return new_html, counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync/check ai-policy-tracker.html static table and summaries.")
    parser.add_argument("--check", action="store_true", help="Verify sync and parity without writing changes.")
    parser.add_argument("--updated", default=None, help='Label after "updated " in #meta (e.g. "December 2026").')
    args = parser.parse_args()

    target = Path(__file__).resolve().parent.parent / "ai-policy-tracker.html"
    original = target.read_text(encoding="utf-8")

    try:
        synced, counts = sync_html(original, args.updated)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.check:
        if synced != original:
            diff = "".join(
                difflib.unified_diff(
                    original.splitlines(keepends=True),
                    synced.splitlines(keepends=True),
                    fromfile="ai-policy-tracker.html (current)",
                    tofile="ai-policy-tracker.html (expected)",
                    n=2,
                )
            )
            print("OUT OF SYNC: run scripts/sync-policy-tracker.py to update.", file=sys.stderr)
            print(diff[:4000], file=sys.stderr)
            return 1
        print(
            f"OK: 50 states ({counts['Mandate']} Mandate, {counts['Guidance']} Guidance, "
            f"{counts['Emerging']} Emerging, {counts['High']} High urgency), JSON-LD valid, FAQ parity verified."
        )
        return 0

    if synced != original:
        target.write_text(synced, encoding="utf-8")
        print(
            f"UPDATED: {target} ({counts['Mandate']} Mandate, {counts['Guidance']} Guidance, "
            f"{counts['Emerging']} Emerging, {counts['High']} High urgency)."
        )
    else:
        print(
            f"UNCHANGED: {target} already synced ({counts['Mandate']} Mandate, {counts['Guidance']} Guidance, "
            f"{counts['Emerging']} Emerging, {counts['High']} High urgency)."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
