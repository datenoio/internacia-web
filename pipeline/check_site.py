#!/usr/bin/env python3
"""Check the built site against the data it was built from (SPEC §12).

Runs after `astro build`. Fails (exit 1) when any check fails:

- count parity      one HTML card, Markdown twin and JSON twin per country, intblock and trade
                    agreement
- roster parity     current members on each intblock card = rows in current_memberships; the
                    edges of api/v1/memberships.json and of the map explorer's
                    explore/map/edges.json = the view's country and territory rows, each file
                    within its gzip budget (MEMBERSHIPS_GZIP_MAX, EDGES_GZIP_MAX; SPEC §7.4)
- twin parity       HTML, Markdown and JSON carry the same current members / memberships
- trade agreements  agreement parties and every country's trade agreements match the release's
                    trade_agreement_parties table and country_trade_agreements view in every form;
                    the index has one row per agreement, and the countries covered that its filter
                    matches (agreements/facets.json) are the view's; the index HTML stays within
                    INDEX_HTML_GZIP_MAX (Lighthouse, SPEC §10.4); grantor and
                    beneficiary roles and the instruments of each agreement (contract 5.1) match
                    the tables in HTML, Markdown and JSON; the coverage map of each agreement card
                    shows the countries covered and the former country parties; each country's
                    trading partners are the same in HTML, Markdown, JSON and on its map, come
                    from agreements that cover both countries, and hold both ways; the agreements
                    by year explorer has each agreement with a signing date once
- earlier periods   the earlier periods of re-admitted members (contract 5.4) are the release's
                    membership_prior_periods rows, on both cards and in their Markdown and JSON
                    twins and the members CSV
- membership over time
                    the members by year on each intblock card that has the chart are counted from
                    its roster, earlier periods of re-admitted members included
- JSON validity     every API file parses, carries meta.data_version and matches its JSON Schema
- internal links    every site-internal href/src points to a built file
- redirects         every alias page points to an existing card (moved IDs: an agreement card)
- structured data   JSON-LD parses and has the expected @type on cards
- guardrails        entity JSON adds only `_`-prefixed fields to internacia-db export fields
- social images     every card names an og:image that exists and is a 1200×630 PNG
- search index      Pagefind indexed the cards and left out alias, search and 404 pages; the
                    entity finder index (api/v1/search-index.json) stays within
                    SEARCH_INDEX_GZIP_MAX (SPEC §6.12, §7.4)
- embeds            a widget exists exactly for the cards that offer one, carries the card's facts,
                    is not indexed and links back to its card
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

import struct

import duckdb
from jsonschema import Draft202012Validator

from lock import DEFAULT_CACHE, DEFAULT_LOCK, ROOT, load_lock
from release import read_jsonl_zst

DEFAULT_DIST = ROOT / "site" / "dist"
DEFAULT_GENERATED = ROOT / "site" / "src" / "generated"
SITE_CONFIG = ROOT / "site" / "site.config.mjs"

FEATURED = ["UN", "EU", "AFUNION", "ASEAN", "NATO", "OECD", "G-20", "BRICS", "COMMONWEALTH", "OSCE", "AfCFTA", "JCPOA"]
SAMPLE_COUNTRIES = ["FR", "XK", "PS", "AQ", "US", "CN", "DE", "TW", "EH", "VA"]
SAMPLE_SIZE = 50

# The trade agreements index waits for its whole document before the first paint under
# Lighthouse's simulated 4G (about 5.6 ms per KB): 290 KB made a performance score of 0.94-0.96
# against the 0.95 gate (v5.1.0), 150 KB scores 1 (SPEC §10.4).
INDEX_HTML_GZIP_MAX = 180_000

# The entity finder loads its whole index on the first keystroke in the header (SPEC §6.12): its
# budget is 320 KB gzip (SPEC §7.4). It was 300 KB until v5.4.0, which is at 298 KB: raised so
# that ordinary data growth does not fail a data bump.
SEARCH_INDEX_GZIP_MAX = 320_000
# The bulk membership edges (SPEC §7.4): 378 KB with v5.3.0 (72,806 edges, half of them dated),
# so the budget leaves room for a few releases of growth. The map explorer's count mode reads the
# much smaller explore/map/edges.json (block to codes only), so no page waits for the bulk file.
MEMBERSHIPS_GZIP_MAX = 500_000
EDGES_GZIP_MAX = 80_000

HREF = re.compile(r'(?:href|src)="([^"#?]+)')
ROW = re.compile(r"<tr\b([^>]*)>")
INDEX_ROW_LINK = re.compile(r'<tr role="row">\s*<td role="cell">\s*<a href="([^"]+)"')
ATTR = re.compile(r'data-([a-z]+)="([^"]*)"')
LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
REFRESH = re.compile(r'http-equiv="refresh" content="0; url=([^"]+)"')
MAP_DATA = re.compile(r'<script type="application/json" data-map-data>(.*?)</script>', re.S)
MAP_TABLE = re.compile(r'data-link-table="([^"]+)"')
MAP_CODE = re.compile(r'data-code="([A-Z]+)"')
CANONICAL = re.compile(r'<link rel="canonical" href="([^"]+)"')
LIST_BLOCK = re.compile(r'<li data-block="([^"]+)"')
BORDER_ITEM = re.compile(r'<li data-border="([A-Z]{3})"(?: data-status="([^"]*)")?')
# The border_status evidence limit, read from its one definition so the check and the pages agree.
BORDER_EVIDENCE_NOTE = re.search(
    r"BORDER_EVIDENCE_NOTE =\s*'([^']+)'", (ROOT / "site" / "src" / "lib" / "design.ts").read_text(encoding="utf-8")
).group(1)


class Report:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.passed: list[str] = []

    def check(self, name: str, problems: list[str]) -> None:
        if problems:
            shown = "\n    ".join(problems[:10])
            more = f"\n    … and {len(problems) - 10} more" if len(problems) > 10 else ""
            self.failures.append(f"{name}: {len(problems)} problem(s)\n    {shown}{more}")
        else:
            self.passed.append(name)


def site_url() -> str:
    match = re.search(r"SITE_URL\s*=\s*'([^']+)'", SITE_CONFIG.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit("SITE_URL not found in site/site.config.mjs")
    return match.group(1) if match.group(1).endswith("/") else match.group(1) + "/"


def base_path() -> str:
    return re.sub(r"^https?://[^/]+", "", site_url())


def sample(items: list[str], featured: list[str]) -> list[str]:
    step = max(1, len(items) // SAMPLE_SIZE)
    return sorted({*items[::step], *(f for f in featured if f in items)})


def table_rows(html: str, table_id: str) -> list[dict]:
    start = html.find(f'id="{table_id}"')
    if start < 0:
        return []
    end = html.find("</table>", start)
    return [dict(ATTR.findall(m.group(1))) for m in ROW.finditer(html, start, end)]


def md_section_ids(md: str, heading_prefix: str) -> set[str]:
    """First-column values of the table under the first heading that starts with heading_prefix."""
    lines = md.splitlines()
    try:
        start = next(i for i, l in enumerate(lines) if l.startswith(f"## {heading_prefix}"))
    except StopIteration:
        return set()
    ids = set()
    body = lines[start + 1 :]
    for i, line in enumerate(body):
        if line.startswith("## "):
            break
        is_header = i + 1 < len(body) and body[i + 1].startswith("|---")
        if line.startswith("| ") and not is_header:
            ids.add(line[2:].split(" | ", 1)[0].strip())
    return ids


def md_table(md: str, heading_prefix: str) -> tuple[list[str], list[list[str]]]:
    """Header and rows of the table under the first heading that starts with heading_prefix."""
    lines = md.splitlines()
    try:
        start = next(i for i, l in enumerate(lines) if l.startswith(f"## {heading_prefix}"))
    except StopIteration:
        return [], []
    split = lambda line: [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]
    header, rows = [], []
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        if not line.startswith("|") or line.startswith("|---"):
            continue
        if not header:
            header = split(line)
        else:
            rows.append(split(line))
    return header, rows


def run(dist: Path, generated: Path, lock_path: Path, cache_root: Path) -> Report:
    report = Report()
    base = base_path()
    lock = load_lock(lock_path)
    countries = json.loads((generated / "countries.json").read_text(encoding="utf-8"))
    blocks = json.loads((generated / "blocks.json").read_text(encoding="utf-8"))
    aliases = json.loads((generated / "aliases.json").read_text(encoding="utf-8"))["pages"]
    agreements = json.loads((generated / "agreements.json").read_text(encoding="utf-8"))
    browse = {
        "types": (json.loads((generated / "types.json").read_text(encoding="utf-8")), "id", "type-blocks"),
        "topics": (json.loads((generated / "topics.json").read_text(encoding="utf-8")), "key", "topic-blocks"),
        "geography": (json.loads((generated / "geography.json").read_text(encoding="utf-8")), "slug", "area-blocks"),
    }

    # Count parity
    problems = []
    for section, items, key in (("countries", countries, "code"), ("blocks", blocks, "id")):
        for item in items:
            ident = item[key]
            for rel in (f"{section}/{ident.lower()}/index.html", f"{section}/{ident.lower()}.md", f"api/v1/{section}/{ident}.json"):
                if not (dist / rel).is_file():
                    problems.append(f"missing {rel}")
        expected = len(items) + sum(1 for a in aliases if a["section"] == section)
        built = sum(1 for p in (dist / section).iterdir() if (p / "index.html").is_file())
        if built != expected:
            problems.append(f"{section}: {built} card folders, expected {expected} ({len(items)} records + aliases)")
    for a in agreements:
        for rel in (f"agreements/{a['id'].lower()}/index.html", f"agreements/{a['id'].lower()}.md", f"api/v1/agreements/{a['id']}.json"):
            if not (dist / rel).is_file():
                problems.append(f"missing {rel}")
    built = sum(1 for p in (dist / "agreements").iterdir() if (p / "index.html").is_file())
    if built != len(agreements):
        problems.append(f"agreements: {built} card folders, expected {len(agreements)}")
    for section, (items, key, _) in browse.items():
        for item in items:
            ident = item[key]
            for rel in (f"{section}/{ident}/index.html", f"{section}/{ident}.md", f"api/v1/{section}/{ident}.json"):
                if not (dist / rel).is_file():
                    problems.append(f"missing {rel}")
        built = sum(1 for p in (dist / section).iterdir() if (p / "index.html").is_file())
        if built != len(items):
            problems.append(f"{section}: {built} page folders, expected {len(items)}")
    report.check("count parity", problems)

    # Roster parity against the release's own view
    db = cache_root / lock.tag / "assets" / "internacia.duckdb"
    with duckdb.connect(str(db), read_only=True) as con:
        view = dict(con.execute("SELECT intblock_id, count(*) FROM current_memberships GROUP BY 1").fetchall())
        edges = set(con.execute("SELECT intblock_id, country_code FROM current_memberships WHERE include_type IN ('country', 'territory')").fetchall())
    problems = []
    for name, limit, read in (
        ("api/v1/memberships.json", MEMBERSHIPS_GZIP_MAX, lambda doc: [(r[0], r[1]) for r in doc["data"]]),
        ("explore/map/edges.json", EDGES_GZIP_MAX, lambda doc: [(b, c) for b, codes in doc["data"].items() for c in codes]),
    ):
        raw = (dist / name).read_bytes()
        doc = json.loads(raw)
        listed = read(doc)
        version = doc.get("meta", doc).get("data_version")
        if version != lock.version or len(listed) != len(set(listed)) or set(listed) != edges:
            odd = ", ".join("/".join(e) for e in sorted(set(listed) ^ edges)[:3])
            problems.append(f"{name}: {len(listed)} edges, the view has {len(edges)} ({odd or 'repeated edges or data_version'})")
        size = len(gzip.compress(raw, 6))
        if size > limit:
            problems.append(f"{name}: {size:,} bytes gzip > {limit:,}")
    for b in blocks:
        expected = view.get(b["id"], 0)
        doc = json.loads((dist / f"api/v1/blocks/{b['id']}.json").read_text(encoding="utf-8"))
        if doc["data"]["_current_member_count"] != expected:
            problems.append(f"{b['id']}: JSON says {doc['data']['_current_member_count']}, view has {expected}")
        if b["_active"]:
            html = (dist / f"blocks/{b['id'].lower()}/index.html").read_text(encoding="utf-8")
            rows = table_rows(html, "roster-table")
            shown = sum(1 for r in rows if r.get("current") == "yes" and r.get("type") in ("country", "territory"))
            if shown != expected:
                problems.append(f"{b['id']}: HTML roster shows {shown} current countries, view has {expected}")
    report.check("roster parity", problems)

    # Twin parity on a sample
    problems = []
    for bid in sample([b["id"] for b in blocks], FEATURED):
        b = next(x for x in blocks if x["id"] == bid)
        if not b["_active"]:
            continue
        doc = json.loads((dist / f"api/v1/blocks/{bid}.json").read_text(encoding="utf-8"))
        j = {r["id"] for r in doc["data"]["_roster"] if r["current"]}
        h = {r["member"] for r in table_rows((dist / f"blocks/{bid.lower()}/index.html").read_text(encoding="utf-8"), "roster-table") if r.get("current") == "yes"}
        m = md_section_ids((dist / f"blocks/{bid.lower()}.md").read_text(encoding="utf-8"), "Current participants")
        if not (j == h == m):
            problems.append(f"block {bid}: JSON {len(j)}, HTML {len(h)}, Markdown {len(m)} current participants differ")
    for code in sample([c["code"] for c in countries], SAMPLE_COUNTRIES):
        doc = json.loads((dist / f"api/v1/countries/{code}.json").read_text(encoding="utf-8"))
        j = {m["block_id"] for m in doc["data"]["_memberships"] if m["current"]}
        h = {r["block"] for r in table_rows((dist / f"countries/{code.lower()}/index.html").read_text(encoding="utf-8"), "memberships-table") if "block" in r}
        m = md_section_ids((dist / f"countries/{code.lower()}.md").read_text(encoding="utf-8"), "Current memberships")
        if not (j == h == m):
            problems.append(f"country {code}: JSON {len(j)}, HTML {len(h)}, Markdown {len(m)} current memberships differ")
    for section, (items, key, table_id) in browse.items():
        for item in items:
            ident = item[key]
            doc = json.loads((dist / f"api/v1/{section}/{ident}.json").read_text(encoding="utf-8"))
            j = set(doc["data"]["_blocks"])
            h = {r["block"] for r in table_rows((dist / f"{section}/{ident}/index.html").read_text(encoding="utf-8"), table_id) if "block" in r}
            m = md_section_ids((dist / f"{section}/{ident}.md").read_text(encoding="utf-8"), "Intblocks")
            if not (j == h == m):
                problems.append(f"{section} {ident}: JSON {len(j)}, HTML {len(h)}, Markdown {len(m)} intblocks differ")
    report.check("twin parity", problems)

    # Trade agreements registry (contract 5.0): parties and country coverage in every form, against
    # the release's own table and view
    problems = []
    with duckdb.connect(str(db), read_only=True) as con:
        party_rows = con.execute("SELECT agreement_id, party_id, role FROM trade_agreement_parties WHERE status = 'party'").fetchall()
        view_rows = con.execute("SELECT country_code, agreement_id, coalesce(via, ''), role FROM country_trade_agreements").fetchall()
        instrument_rows = con.execute("SELECT agreement_id, instrument_id FROM trade_agreement_instruments").fetchall()
    parties_of: dict[str, set[str]] = {}
    # Contract 5.1: grantor and beneficiary of a preference scheme; `party` is not shown.
    roles_of: dict[str, set[tuple[str, str]]] = {}
    for agreement_id, party_id, role in party_rows:
        parties_of.setdefault(agreement_id, set()).add(party_id)
        if role in ("grantor", "beneficiary"):
            roles_of.setdefault(agreement_id, set()).add((party_id, role))
    instruments_of: dict[str, set[str]] = {}
    for agreement_id, instrument_id in instrument_rows:
        instruments_of.setdefault(agreement_id, set()).add(instrument_id)
    covered_of: dict[str, set[tuple[str, str]]] = {}
    countries_of: dict[str, set[str]] = {}
    relation: dict[tuple[str, str], tuple] = {}
    map_codes = set(MAP_CODE.findall((dist / "assets/world.svg").read_text(encoding="utf-8")))
    view_role: dict[tuple[str, str], str | None] = {}
    for code, agreement_id, via, role in view_rows:
        covered_of.setdefault(code, set()).add((agreement_id, via))
        countries_of.setdefault(agreement_id, set()).add(code)
        view_role[(code, agreement_id)] = role
    # The index has a row per agreement (its link); its filter matches the countries covered in
    # facets.json, which must be the view's rows.
    index_html = (dist / "agreements/index.html").read_text(encoding="utf-8")
    start = index_html.find('id="agreements-table"')
    index_links = Counter(INDEX_ROW_LINK.findall(index_html, start, index_html.find("</table>", start)))
    facets = json.loads((dist / "agreements/facets.json").read_text(encoding="utf-8"))
    col = {name: i for i, name in enumerate(facets["format"])}
    facet_rows = {r[col["path"]]: r for r in facets["data"]}
    if facets.get("data_version") != lock.version:
        problems.append(f"agreements/facets.json: data_version is not {lock.version}")
    for a in agreements:
        link = f"{base}agreements/{a['id'].lower()}/"
        row = facet_rows.get(link)
        if index_links[link] != 1:
            problems.append(f"agreements index: {index_links[link]} rows for {a['id']}")
        if row is None:
            problems.append(f"agreements/facets.json: no row for {a['id']}")
        elif set(filter(None, row[col["countries"]].split("|"))) != countries_of.get(a["id"], set()):
            problems.append(f"agreements/facets.json {a['id']}: countries covered differ from the view")
    if len(facet_rows) != len(agreements) or sum(index_links.values()) != len(agreements):
        problems.append(f"agreements index: {sum(index_links.values())} rows, facets.json {len(facet_rows)}, registry {len(agreements)}")
    size = len(gzip.compress(index_html.encode("utf-8"), 6))
    if size > INDEX_HTML_GZIP_MAX:
        problems.append(f"agreements index: {size:,} bytes gzip > {INDEX_HTML_GZIP_MAX:,} (Lighthouse first paint)")
    for a in agreements:
        aid, slug = a["id"], a["id"].lower()
        expected = parties_of.get(aid, set())
        doc = json.loads((dist / f"api/v1/agreements/{aid}.json").read_text(encoding="utf-8"))
        html = (dist / f"agreements/{slug}/index.html").read_text(encoding="utf-8")
        md = (dist / f"agreements/{slug}.md").read_text(encoding="utf-8")
        j = {p["id"] for p in doc["data"]["_parties"] if p["status"] == "party"}
        party_cells = [r for r in table_rows(html, "parties-table") if "member" in r]
        h = {r["member"] for r in party_cells}
        m = md_section_ids(md, "Parties (")
        if not (j == h == m == expected):
            problems.append(f"agreement {aid}: parties differ (table {len(expected)}, JSON {len(j)}, HTML {len(h)}, Markdown {len(m)})")
        if doc["data"]["_party_count"] != len(expected):
            problems.append(f"agreement {aid}: _party_count {doc['data']['_party_count']}, table has {len(expected)}")
        roles = roles_of.get(aid, set())
        j = {(p["id"], p["role"]) for p in doc["data"]["_parties"] if p["status"] == "party" and p.get("role") in ("grantor", "beneficiary")}
        h = {(r["member"], r.get("role", "")) for r in party_cells if r.get("role") in ("grantor", "beneficiary")}
        header, rows = md_table(md, "Parties (")
        m = set()
        if "Role" in header:
            ci, ri = header.index("Code"), header.index("Role")
            m = {(r[ci], r[ri].lower()) for r in rows if r[ri].lower() in ("grantor", "beneficiary")}
        if not (j == h == m == roles):
            problems.append(f"agreement {aid}: party roles differ (table {len(roles)}, JSON {len(j)}, HTML {len(h)}, Markdown {len(m)})")
        # Coverage map (SPEC §8, V11): the countries covered now and the former country parties that
        # the base map has, linked to the table it shows.
        former_countries = {p["id"] for p in doc["data"]["_parties"] if p["status"] != "party" and p.get("link") == "country"}
        expected_map = (countries_of.get(aid, set()) | former_countries) & map_codes
        found = MAP_DATA.search(html)
        shown = set(json.loads(found.group(1))) if found else set()
        linked = MAP_TABLE.search(html)
        table_id = "covered-table" if 'id="covered-table"' in html else "parties-table"
        if shown != expected_map or (found and (not linked or linked.group(1) != table_id)):
            odd = ", ".join(sorted(shown ^ expected_map)[:3])
            problems.append(f"agreement {aid}: coverage map differs from the countries covered ({odd or 'no difference'}; linked to {linked.group(1) if linked else None})")
        expected_instruments = instruments_of.get(aid, set())
        j = {i["instrument_id"] for i in doc["data"].get("_instruments", [])}
        h = {r["instrument"] for r in table_rows(html, "instruments-table") if "instrument" in r} if expected_instruments or 'id="instruments-table"' in html else set()
        m = md_section_ids(md, "Instruments (")
        if not (j == h == m == expected_instruments):
            problems.append(f"agreement {aid}: instruments differ (table {len(expected_instruments)}, JSON {len(j)}, HTML {len(h)}, Markdown {len(m)})")
    for country in countries:
        code = country["code"]
        expected = covered_of.get(code, set())
        doc = json.loads((dist / f"api/v1/countries/{code}.json").read_text(encoding="utf-8"))
        j = {(r["agreement_id"], r["via"] or "") for r in doc["data"]["_trade_agreements"]}
        cells = [r for r in table_rows((dist / f"countries/{code.lower()}/index.html").read_text(encoding="utf-8"), "trade-table") if "agreement" in r]
        h = {(r["agreement"], r.get("via", "")) for r in cells}
        m = md_section_ids((dist / f"countries/{code.lower()}.md").read_text(encoding="utf-8"), "Trade agreements (")
        if not (j == h == expected) or m != {i for i, _ in expected}:
            problems.append(f"country {code}: trade agreements differ (view {len(expected)}, JSON {len(j)}, HTML {len(h)}, Markdown {len(m)})")
        # Contract 5.1: the view's role; the HTML kind filter marks grantor and beneficiary rows.
        wrong = [r["agreement_id"] for r in doc["data"]["_trade_agreements"] if r.get("role") != view_role.get((code, r["agreement_id"]))]
        wrong += [
            r["agreement"]
            for r in cells
            if (r.get("kind") in ("grantor", "beneficiary") or view_role.get((code, r["agreement"])) in ("grantor", "beneficiary"))
            and r.get("kind") != view_role.get((code, r["agreement"]))
        ]
        if wrong:
            problems.append(f"country {code}: trade agreement roles differ from the view ({', '.join(sorted(set(wrong))[:3])})")
        # Trading partners (SPEC §8, V12): the same partners in every form and on the map; each
        # agreement behind a partner covers both countries in the view.
        html = (dist / f"countries/{code.lower()}/index.html").read_text(encoding="utf-8")
        partners = doc["data"]["_trade_partners"]
        j = {p["code"] for p in partners}
        h = {r["member"] for r in table_rows(html, "partners-table") if "member" in r}
        m = md_section_ids((dist / f"countries/{code.lower()}.md").read_text(encoding="utf-8"), "Trading partners (")
        at = html.find('data-link-table="partners-table"')
        found = MAP_DATA.search(html, at) if at >= 0 else None
        shown = set(json.loads(found.group(1))) if found else set()
        if not (j == h == m) or shown != j & map_codes:
            problems.append(f"country {code}: trading partners differ (JSON {len(j)}, HTML {len(h)}, Markdown {len(m)}, map {len(shown)})")
        mine = {a for a, _ in expected}
        for p in partners:
            relation[(code, p["code"])] = (p["relation"], p["preferences"], tuple(p["agreements"]))
            theirs = {a for a, _ in covered_of.get(p["code"], set())}
            if not p["agreements"] or not set(p["agreements"]) <= mine & theirs:
                problems.append(f"country {code}: partner {p['code']} through agreements that do not cover both")
    # Agreements by year (SPEC §8, V13): every agreement with a signing date, once.
    page = (dist / "explore/agreements/index.html").read_text(encoding="utf-8")
    found = re.search(r'<script type="application/json" data-agreements>(.*?)</script>', page, re.S)
    listed = Counter(r[0] for r in json.loads(found.group(1))["rows"]) if found else Counter()
    dated = {a["id"] for a in agreements if re.match(r"\d{4}", a.get("signed") or "")}
    if set(listed) != dated or any(n != 1 for n in listed.values()):
        odd = ", ".join(sorted(set(listed) ^ dated)[:3])
        problems.append(f"explore/agreements: {sum(listed.values())} rows for {len(dated)} agreements with a signing date ({odd or 'repeated rows'})")
    flip = {"grants": "receives", "receives": "grants"}
    for (a, b), (rel, pref, ids) in relation.items():
        if relation.get((b, a)) != (rel, flip.get(pref, pref), ids):
            problems.append(f"trading partners {a}–{b}: the relation is not the same both ways")
    report.check("trade agreements", problems)

    # Contract 4.1 facts in every form: route roles (pipelines, corridors) and border status
    problems = []
    roles = json.loads((generated / "labels.json").read_text(encoding="utf-8")).get("include_roles", {})
    role_name = lambda r: roles.get(r, {}).get("name", r) if r else ""
    for b in blocks:
        if not any(r.get("role") for r in b["_roster"]):
            continue
        slug = b["id"].lower()
        doc = json.loads((dist / f"api/v1/blocks/{b['id']}.json").read_text(encoding="utf-8"))
        listed = [r for r in doc["data"]["_roster"] if r["current"] or not b["_active"]]
        j = {(r["id"], r["role"]) for r in listed if r.get("role")}
        html = table_rows((dist / f"blocks/{slug}/index.html").read_text(encoding="utf-8"), "roster-table")
        h = {(r["member"], r["role"]) for r in html if r.get("role")}
        head, rows = md_table((dist / f"blocks/{slug}.md").read_text(encoding="utf-8"), "Current participants" if b["_active"] else "Recorded participants")
        m = {(row[0], row[-1]) for row in rows if head and head[-1] == "Route role" and row[-1]}
        csv_rows = list(csv.DictReader(io.StringIO((dist / f"blocks/{slug}/members.csv").read_text(encoding="utf-8"))))
        c = {(r["id"], r["role"]) for r in csv_rows if r.get("role")}
        expected_csv = {(r["id"], r["role"]) for r in doc["data"]["_roster"] if r.get("role")}
        if j != h or m != {(i, role_name(r)) for i, r in j} or c != expected_csv:
            problems.append(f"block {b['id']}: route roles differ (JSON {len(j)}, HTML {len(h)}, Markdown {len(m)}, CSV {len(c)})")
    for country in countries:
        code = country["code"]
        if any(m.get("role") for m in country["_memberships"]):
            j = {(m["block_id"], m["role"]) for m in country["_memberships"] if m["current"] and m.get("role")}
            html = table_rows((dist / f"countries/{code.lower()}/index.html").read_text(encoding="utf-8"), "memberships-table")
            h = {(r["block"], r["role"]) for r in html if r.get("role")}
            head, rows = md_table((dist / f"countries/{code.lower()}.md").read_text(encoding="utf-8"), "Current memberships")
            m = {(row[0], row[-1]) for row in rows if head and head[-1] == "Route role" and row[-1]}
            if j != h or m != {(i, role_name(r)) for i, r in j}:
                problems.append(f"country {code}: route roles differ (JSON {len(j)}, HTML {len(h)}, Markdown {len(m)})")
        if country["_borders"]:
            doc = json.loads((dist / f"api/v1/countries/{code}.json").read_text(encoding="utf-8"))
            j = {(b["iso3code"], b["status"] or "") for b in doc["data"]["_borders"]}
            html = (dist / f"countries/{code.lower()}/index.html").read_text(encoding="utf-8")
            h = set(BORDER_ITEM.findall(html))
            noted = [b for b in country["_borders"] if b.get("border_status")]
            md = (dist / f"countries/{code.lower()}.md").read_text(encoding="utf-8")
            _, rows = md_table(md, "Border crossing status")
            if j != h or len(rows) != len(noted):
                problems.append(f"country {code}: border status differs (JSON {len(j)}, HTML {len(h)}, Markdown {len(rows)} of {len(noted)})")
            if noted and not (BORDER_EVIDENCE_NOTE in html and BORDER_EVIDENCE_NOTE in md):
                problems.append(f"country {code}: border status evidence note missing (HTML or Markdown)")
    report.check("route roles and border status", problems)

    # Contract 5.4: earlier periods of re-admitted members, in every form, against the table
    problems = []
    with duckdb.connect(str(db), read_only=True) as con:
        rows = con.execute(
            'SELECT intblock_id, country_code, joined, "left", note FROM membership_prior_periods'
        ).fetchall()
    expected: dict[tuple[str, str], list[dict]] = {}
    for bid, code, joined, left, note in rows:
        expected.setdefault((bid, code), []).append({"joined": joined, "left": left, "note": note})
    for periods in expected.values():
        periods.sort(key=lambda x: (x["joined"] or "", x["left"] or ""))
    span = lambda x: (
        f"{x['joined']} to {x['left']}" if x["joined"] and x["left"]
        else f"from {x['joined']}" if x["joined"] else f"until {x['left']}" if x["left"] else "dates unknown"
    )
    found_blocks = {(b["id"], r["id"]) for b in blocks for r in b["_roster"] if r.get("prior_periods")}
    found_countries = {(m["block_id"], c["code"]) for c in countries for m in c["_memberships"] if m.get("prior_periods")}
    if found_blocks != set(expected) or found_countries != set(expected):
        problems.append(
            f"{len(expected)} members with earlier periods in membership_prior_periods, "
            f"{len(found_blocks)} on intblock rosters, {len(found_countries)} on country cards"
        )
    row_html = lambda html, attr, value: " ".join(
        re.findall(rf'<tr[^>]*\bdata-{attr}="{re.escape(value)}"[^>]*>(.*?)</tr>', html, re.S)
    )
    md_row = lambda md, first: " ".join(l for l in md.splitlines() if l.startswith(f"| {first} |"))
    for (bid, code), periods in sorted(expected.items()):
        spans = [span(x) for x in periods]
        slug = bid.lower()
        doc = json.loads((dist / f"api/v1/blocks/{bid}.json").read_text(encoding="utf-8"))
        j = next((r.get("prior_periods") for r in doc["data"]["_roster"] if r["id"] == code), None)
        h = row_html((dist / f"blocks/{slug}/index.html").read_text(encoding="utf-8"), "member", code)
        m = md_row((dist / f"blocks/{slug}.md").read_text(encoding="utf-8"), code)
        c = next((r["prior_periods"] for r in csv.DictReader(io.StringIO((dist / f"blocks/{slug}/members.csv").read_text(encoding="utf-8"))) if r["id"] == code), "")
        if j != periods or not all(f"Earlier period: {s}" in h and s in m and s in c for s in spans):
            problems.append(f"block {bid}: earlier periods of {code} differ (JSON, HTML, Markdown or CSV)")
        cdoc = json.loads((dist / f"api/v1/countries/{code}.json").read_text(encoding="utf-8"))
        j = next((r.get("prior_periods") for r in cdoc["data"]["_memberships"] if r["block_id"] == bid), None)
        h = row_html((dist / f"countries/{code.lower()}/index.html").read_text(encoding="utf-8"), "block", bid)
        m = md_row((dist / f"countries/{code.lower()}.md").read_text(encoding="utf-8"), bid)
        if j != periods or not all(f"Earlier period: {s}" in h and s in m for s in spans):
            problems.append(f"country {code}: earlier periods in {bid} differ (JSON, HTML or Markdown)")
    report.check("earlier periods", problems)

    # Membership over time on intblock cards (SPEC §6.5, item 6): members by year from the joining
    # and leaving years, the earlier periods of re-admitted members included (contract 5.4). The
    # same counting as site/src/scripts/timeline.ts, which the accession timeline explorer uses too.
    problems = []
    build_year = int(json.loads((generated / "meta.json").read_text(encoding="utf-8"))["data"]["build_date"][:4])
    year = lambda d: int(d[:4]) if d and re.match(r"\d{4}", d) else None

    def member_spans(r: dict) -> list[tuple[int, int | None]] | None:
        if year(r.get("joined")) is None:
            return None
        periods = [*(r.get("prior_periods") or []), {"joined": r["joined"], "left": r.get("left")}]
        out = []
        for i, p in enumerate(periods):
            start, end = year(p["joined"]), year(p["left"])
            if start is None:
                continue
            if end is None and i < len(periods) - 1:
                end = year(periods[i + 1]["joined"]) or year(r["joined"])
            out.append((start, end))
        return out

    charted = readmitted_cards = 0
    for b in blocks:
        rows = [r for r in b["_roster"] if r["type"] in ("country", "territory")]
        dated = sum(1 for r in rows if r.get("joined"))
        html = (dist / f"blocks/{b['id'].lower()}/index.html").read_text(encoding="utf-8")
        table = re.search(r'aria-label="Members by year">(.*?)</table>', html, re.S)
        if not (dated >= 3 and dated >= len(rows) * 0.3):
            if table:
                problems.append(f"block {b['id']}: membership chart without enough joining dates")
            continue
        spans = [s for s in map(member_spans, rows) if s is not None]
        first = min(start for s in spans for start, _ in s)
        series = [
            (y, sum(1 for s in spans if any(a <= y and (z is None or z > y) for a, z in s)))
            for y in range(first, build_year + 1)
        ]
        expected = [p for i, p in enumerate(series) if i == 0 or p[1] != series[i - 1][1]]
        shown = [
            (int(y), int(v.replace(",", "")))
            for y, v in re.findall(r"<td>(\d{4})</td>\s*<td class=\"num\">([\d,]+)</td>", table.group(1) if table else "")
        ]
        readmitted = sum(1 for s in spans if len(s) > 1)
        if shown != expected:
            problems.append(f"block {b['id']}: members by year differ from the roster (first difference at "
                            f"{next((e for e, s in zip(expected + [None], shown + [None]) if e != s), None)})")
        elif readmitted and "re-admitted member" not in html:
            problems.append(f"block {b['id']}: the chart does not say it counts {readmitted} earlier memberships")
        charted += 1
        readmitted_cards += bool(readmitted)
    if not readmitted_cards:
        problems.append(f"no membership chart counts an earlier period ({charted} charts)")
    report.check("membership over time", problems)

    # JSON validity and schemas (the schemas are the published ones, read from dist)
    problems = []
    api = dist / "api" / "v1"
    validators = {
        p.name.removesuffix(".schema.json"): Draft202012Validator(json.loads(p.read_text(encoding="utf-8")))
        for p in (api / "schemas").glob("*.schema.json")
    }
    alias_ids = {(a["section"], a["alias"]) for a in aliases}

    def schema_for(rel: str) -> str | None:
        parts = rel.split("/")
        if rel == "index.json":
            return "index"
        if rel in ("countries.json", "blocks.json", "agreements.json"):
            return f"{rel.removesuffix('.json')}-list"
        if rel in ("aliases.json", "search-index.json", "stats.json", "memberships.json", "headquarters.json"):
            return rel.removesuffix(".json")
        if rel in ("types.json", "topics.json", "geography.json"):
            return f"{rel.removesuffix('.json')}-list"
        if len(parts) == 2 and parts[0] in ("types", "topics", "geography"):
            return {"types": "type", "topics": "topic", "geography": "area"}[parts[0]]
        if len(parts) == 2 and parts[0] == "agreements":
            return "agreement"
        if len(parts) == 2 and parts[0] in ("countries", "blocks"):
            ident = parts[1].removesuffix(".json")
            if (parts[0], ident) in alias_ids:
                return "alias-document"
            return "country" if parts[0] == "countries" else "block"
        return None

    try:
        openapi = json.loads((api / "openapi.json").read_text(encoding="utf-8"))
        if not str(openapi.get("openapi", "")).startswith("3.1") or openapi.get("info", {}).get("version") != lock.version:
            problems.append("openapi.json: not OpenAPI 3.1 or info.version is not the data version")
    except (OSError, json.JSONDecodeError) as exc:
        problems.append(f"openapi.json: {exc}")
    for path in sorted(api.rglob("*.json")):
        rel = path.relative_to(api).as_posix()
        if rel == "openapi.json" or rel.startswith("schemas/"):
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            problems.append(f"{rel}: {exc}")
            continue
        if doc.get("meta", {}).get("data_version") != lock.version:
            problems.append(f"{rel}: meta.data_version is not {lock.version}")
        name = schema_for(rel)
        if name is None or name not in validators:
            problems.append(f"{rel}: no JSON Schema for this document")
            continue
        error = next(iter(validators[name].iter_errors(doc)), None)
        if error is not None:
            where = "/".join(str(x) for x in error.absolute_path) or "(root)"
            problems.append(f"{rel}: {where}: {error.message[:160]}")
    report.check("JSON validity", problems)

    # Internal links, structured data
    link_problems, ld_problems = [], []
    country_dirs = {c["code"].lower() for c in countries}
    agreement_dirs = {a["id"].lower() for a in agreements}
    block_types = {}
    for html_path in sorted(dist.rglob("*.html")):
        html = html_path.read_text(encoding="utf-8")
        rel = html_path.relative_to(dist).as_posix()
        for href in HREF.findall(html):
            if not href.startswith(base):
                continue
            target = dist / href[len(base) :]
            if href.endswith("/"):
                target = target / "index.html"
            if not target.is_file():
                link_problems.append(f"{rel} → {href}")
        for block in LD.findall(html):
            try:
                ld = json.loads(block)
            except json.JSONDecodeError as exc:
                ld_problems.append(f"{rel}: JSON-LD does not parse: {exc}")
                continue
            types = Counter(node.get("@type") for node in ld.get("@graph", []))
            parts = rel.split("/")
            if parts[0] == "countries" and len(parts) == 3 and parts[1] in country_dirs and not types.get("Country"):
                ld_problems.append(f"{rel}: no Country node")
            if parts[0] == "blocks" and len(parts) == 3:
                block_types[parts[1]] = types
            if parts[0] == "agreements" and len(parts) == 3 and parts[1] in agreement_dirs and not types.get("Legislation"):
                ld_problems.append(f"{rel}: no Legislation node")
    for b in blocks:
        types = block_types.get(b["id"].lower(), Counter())
        if not any(types.get(t) for t in ("GovernmentOrganization", "Organization", "DefinedTerm")):
            ld_problems.append(f"blocks/{b['id'].lower()}: no organization or term node")
    report.check("internal links", link_problems)
    report.check("structured data", ld_problems)

    # Redirects
    problems = []
    for a in aliases:
        html = (dist / a["section"] / a["alias"].lower() / "index.html").read_text(encoding="utf-8")
        refresh = REFRESH.search(html)
        if a["kind"] == "redirect":
            if not refresh:
                problems.append(f"{a['section']}/{a['alias']}: redirect page without meta refresh")
            elif not (dist / refresh.group(1)[len(base) :] / "index.html").is_file():
                problems.append(f"{a['section']}/{a['alias']}: redirect target {refresh.group(1)} does not exist")
            elif not refresh.group(1).startswith(f"{base}{a.get('target_section', a['section'])}/"):
                problems.append(f"{a['section']}/{a['alias']}: redirect target {refresh.group(1)} is not in {a.get('target_section')}/")
        elif refresh:
            problems.append(f"{a['section']}/{a['alias']}: {a['kind']} page must not redirect")
    report.check("redirects", problems)

    # Guardrails: only export fields plus `_`-prefixed derived fields
    assets = cache_root / lock.tag / "assets"
    allowed = {
        "countries": {k for r in read_jsonl_zst(assets / "countries.jsonl.zst") for k in r},
        "blocks": {k for r in read_jsonl_zst(assets / "intblocks.jsonl.zst") for k in r},
    }
    with duckdb.connect(str(db), read_only=True) as con:
        allowed["agreements"] = {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'trade_agreements'").fetchall()}
    problems = []
    for section, items, key in (("countries", countries, "code"), ("blocks", blocks, "id"), ("agreements", agreements, "id")):
        for item in items:
            doc = json.loads((dist / f"api/v1/{section}/{item[key]}.json").read_text(encoding="utf-8"))
            extra = sorted(k for k in doc["data"] if not k.startswith("_") and k not in allowed[section])
            if extra:
                problems.append(f"{section}/{item[key]}: fields not in internacia-db exports: {extra}")
    report.check("guardrails", problems)

    # Social images
    problems = []
    og = re.compile(r'<meta property="og:image" content="([^"]+)"')
    for section, items, key in (("countries", countries, "code"), ("blocks", blocks, "id")):
        for item in items:
            html = (dist / f"{section}/{item[key].lower()}/index.html").read_text(encoding="utf-8")
            match = og.search(html)
            expected = f"og/{section}/{item[key].lower()}.png"
            if not match or not match.group(1).endswith(expected):
                problems.append(f"{section}/{item[key]}: og:image is {match.group(1) if match else 'missing'}, expected …/{expected}")
                continue
            path = dist / expected
            if not path.is_file():
                problems.append(f"{expected} missing")
                continue
            head = path.read_bytes()[:24]
            if head[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II", head[16:24]) != (1200, 630):
                problems.append(f"{expected} is not a 1200×630 PNG")
    report.check("social images", problems)

    # Search index (Pagefind)
    problems = []
    entry = dist / "pagefind" / "pagefind-entry.json"
    if not entry.is_file():
        problems.append("pagefind/pagefind-entry.json missing: run pagefind after astro build")
    else:
        languages = json.loads(entry.read_text(encoding="utf-8")).get("languages", {})
        indexed = sum(lang.get("page_count", 0) for lang in languages.values())
        expected_min = len(countries) + len(blocks) + len(agreements)
        if indexed < expected_min:
            problems.append(f"Pagefind indexed {indexed} pages, expected at least {expected_min} (every card)")
        for a in aliases:
            html = (dist / a["section"] / a["alias"].lower() / "index.html").read_text(encoding="utf-8")
            if "data-pagefind-body" in html:
                problems.append(f"{a['section']}/{a['alias']}: alias page is indexed")
        for rel in ("404.html", "search/index.html"):
            if "data-pagefind-body" in (dist / rel).read_text(encoding="utf-8"):
                problems.append(f"{rel} is indexed")
    finder = dist / "api" / "v1" / "search-index.json"
    if not finder.is_file():
        problems.append("api/v1/search-index.json missing")
    else:
        size = len(gzip.compress(finder.read_bytes(), 6))
        if size > SEARCH_INDEX_GZIP_MAX:
            problems.append(f"api/v1/search-index.json: {size:,} bytes gzip > {SEARCH_INDEX_GZIP_MAX:,} (entity finder budget)")
    report.check("search index", problems)

    # Embeds: one widget per card that offers one, with the same facts as the card
    problems = []
    origin = site_url()[: -len(base)] if base != "/" else site_url()[:-1]
    built = {
        section: {p.name for p in (dist / "embed" / section).iterdir() if (p / "index.html").is_file()}
        if (dist / "embed" / section).is_dir()
        else set()
        for section in ("blocks", "countries")
    }

    def check_widget(section: str, slug: str) -> str:
        rel = f"embed/{section}/{slug}/index.html"
        html = (dist / rel).read_text(encoding="utf-8")
        card = f"{base}{section}/{slug}/"
        canonical = CANONICAL.search(html)
        if not canonical or canonical.group(1) != origin + card:
            problems.append(f"{rel}: canonical is {canonical.group(1) if canonical else 'missing'}, expected {origin + card}")
        if '<meta name="robots" content="noindex"' not in html:
            problems.append(f"{rel}: no noindex")
        if "data-pagefind-body" in html:
            problems.append(f"{rel}: indexed by Pagefind")
        if f'href="{card}"' not in html or "CC BY 4.0" not in html:
            problems.append(f"{rel}: no link to the card or no licence")
        return html

    for b in blocks:
        slug = b["id"].lower()
        card = (dist / f"blocks/{slug}/index.html").read_text(encoding="utf-8")
        card_map = MAP_DATA.search(card)
        offered = 'data-embed="' in card
        exists = slug in built["blocks"]
        if not (bool(card_map) == offered == exists):
            problems.append(f"blocks/{b['id']}: card map {bool(card_map)}, embed code {offered}, widget {exists}")
            continue
        if exists:
            widget = MAP_DATA.search(check_widget("blocks", slug))
            if not widget or json.loads(widget.group(1)) != json.loads(card_map.group(1)):
                problems.append(f"embed/blocks/{slug}: map data differ from the card")
    for c in countries:
        slug = c["code"].lower()
        current = {m["block_id"] for m in c["_memberships"] if m["current"]}
        card = (dist / f"countries/{slug}/index.html").read_text(encoding="utf-8")
        offered = 'data-embed="' in card
        exists = slug in built["countries"]
        if not (bool(current) == offered == exists):
            problems.append(f"countries/{c['code']}: {len(current)} current memberships, embed code {offered}, widget {exists}")
            continue
        if exists:
            listed = set(LIST_BLOCK.findall(check_widget("countries", slug)))
            if listed != current:
                problems.append(f"embed/countries/{slug}: lists {len(listed)} memberships, the card has {len(current)}")
    known = {"blocks": {b["id"].lower() for b in blocks}, "countries": {c["code"].lower() for c in countries}}
    for section, slugs in built.items():
        for slug in sorted(slugs - known[section]):
            problems.append(f"embed/{section}/{slug}: widget without a record")
    if not (dist / "embed" / "widget.js").is_file():
        problems.append("embed/widget.js missing")
    report.check("embeds", problems)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dist", type=Path, default=DEFAULT_DIST)
    parser.add_argument("--generated", type=Path, default=DEFAULT_GENERATED)
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    args = parser.parse_args(argv)
    report = run(args.dist, args.generated, args.lock, args.cache)
    for name in report.passed:
        print(f"ok    {name}")
    for failure in report.failures:
        print(f"FAIL  {failure}")
    return 1 if report.failures else 0


if __name__ == "__main__":
    sys.exit(main())
