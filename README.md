# internacia-web

A static website for [internacia-db](https://github.com/datenoio/internacia-db): cards, maps and
timelines for countries, international organizations and country groupings, made for people and
for AI agents alike. Part of the [Dateno](https://dateno.io) open-source project.

**Status:** milestones M0–M2, M3a and M3c are done: M1 has country and organization cards with
Markdown and JSON twins, membership maps, a multilingual finder, OpenAPI, `llms.txt`, post-build
checks and an accessibility/performance audit, plus block type, topic, geography and statistics
pages (M2a) and explorers: membership map, accession and founding timelines, headquarters map,
comparisons and hierarchy (M2b), full-text search and social images (M2c), embeddable widgets
for other sites (M3a), the site's own domain (M3c), and the internacia-db trade agreements
registry (data v5.0.0; investment treaties, preference scheme roles and instruments from
v5.1.0) with its maps: coverage on agreement cards, trading partners on country cards and
agreements by year. Since data v5.4.0, cards show the earlier membership periods of re-admitted
members, and the membership charts count them. Latest release:
[v1.1.0](https://github.com/datenoio/internacia-web/releases/tag/v1.1.0), built from
internacia-db v5.4.0. The interface is in English only: interface translations (M3b) were
dropped on 2026-12-16 (SPEC §9.3); entity names still appear in every language the data has.
Address: <https://internacia.io/> (the old <https://datenoio.github.io/internacia-web/> redirects there).

- Specification: [docs/SPEC.md](docs/SPEC.md)
- Changes from version to version: [CHANGELOG.md](CHANGELOG.md)
- Guide for AI coding agents: [AGENTS.md](AGENTS.md)

## What the site offers

- A card for every country and territory (256), organization or grouping (1,775), trade agreement
  (5,384), block type (83) and topic (154) in internacia-db.
- Membership maps, accession and founding timelines, a headquarters map, organization comparison
  and hierarchy views, and a statistics and coverage page.
- Trade agreement maps: the countries an agreement covers, each country's trading partners, and
  agreements by year of signing.
- A Markdown and a JSON twin for every card, a static JSON API with an OpenAPI description,
  `llms.txt`, and schema.org JSON-LD.
- Widgets for other sites: the membership map of an organization and the memberships of a
  country, as an iframe or the `<internacia-embed>` web component.
- Hosting on a dedicated server under its own domain (`deploy/ax42/`, SPEC §11.4), with GitHub
  Pages as fallback, rebuilt from pinned internacia-db releases.

## Build locally

Needs Python 3.11+, Node.js 22.23.4+ and git. From the repository root:

```bash
python -m venv .venv && .venv/bin/pip install -r pipeline/requirements-dev.txt
.venv/bin/python pipeline/fetch.py        # download and verify the pinned release
.venv/bin/python pipeline/build_data.py   # write site/src/generated/
(cd site && npm ci && npm run check && npm run build)   # types, then the static site in site/dist/
.venv/bin/python pipeline/check_site.py   # check the built site against the data
(cd site && npx playwright install chromium && npm run audit)   # axe + Lighthouse
```

`npm run dev` (in `site/`) serves the site at <http://localhost:4321/>.

## Data

All facts come from a pinned GitHub Release of internacia-db. The site adds no data of its own.
Report data errors in [internacia-db issues](https://github.com/datenoio/internacia-db/issues).

## Licence

Code in this repository: MIT (see [LICENSE](LICENSE)).
Data shown on the site: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), from internacia-db;
see its [ATTRIBUTION.md](https://github.com/datenoio/internacia-db/blob/main/ATTRIBUTION.md).
