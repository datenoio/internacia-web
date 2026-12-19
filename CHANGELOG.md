# Changelog

All notable changes to internacia-web, the site at <https://internacia.io/>, are in this file.
The format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and the
versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html): see
[AGENTS.md](AGENTS.md#releases) for what MAJOR, MINOR and PATCH mean for this site.

Each release names the internacia-db release it is built from. The changes of the data itself are
in the [internacia-db release notes](https://github.com/datenoio/internacia-db/releases); this
file lists them only where they change what the site shows.

## [Unreleased]

## [1.1.1] - 2026-12-19

Built from [internacia-db v5.4.0](https://github.com/datenoio/internacia-db/releases/tag/v5.4.0)
(contract 5.4), like 1.1.0.

### Changed

- The AX42 server serves Brotli files made at deploy time (`site/scripts/precompress.mjs`,
  quality 11, text files of 1 KB or more): `/agreements/` goes out at 105 KB instead of 146 KB
  (zstd). The `deploy-ax42` job compresses its own copy; the Pages artifact stays as built
  ([#53](https://github.com/datenoio/internacia-web/pull/53)).
- The interface stays in English: interface translations (M3b) are dropped from the plan
  (SPEC §9.3). Entity names still appear in every language the data has
  ([#55](https://github.com/datenoio/internacia-web/pull/55)).
- SPEC records the decisions of the 2026-12-16 review: alias redirect pages, sitemap `lastmod`,
  link checks, the internacia-db objects the site does not read, the test tools
  ([#56](https://github.com/datenoio/internacia-web/pull/56)).
- `site/package.json` carries the release version (1.1.0) instead of 0.0.0
  ([#52](https://github.com/datenoio/internacia-web/pull/52)).
- Dependencies: astro 7.5.2, pinned exactly, with an npm override of `@emnapi/runtime` so that
  `astro check` works ([#61](https://github.com/datenoio/internacia-web/pull/61)); playwright
  1.66.0 ([#57](https://github.com/datenoio/internacia-web/pull/57)); @expo-google-fonts/inter
  0.4.3 ([#60](https://github.com/datenoio/internacia-web/pull/60)). Dependabot ignores
  TypeScript major updates until `@astrojs/check` accepts TypeScript 7
  ([#62](https://github.com/datenoio/internacia-web/pull/62)).

### Removed

- `deploy/ax42/caddy/next.caddy`, the Caddy snippet of the former test address
  next.internacia.io ([#54](https://github.com/datenoio/internacia-web/pull/54)).

### Fixed

- The Atom feed (`/feed.xml`) listed internacia-db releases newer than the pinned one, and was
  empty when the GitHub API did not answer. It now lists releases up to the pinned one and always
  has the pinned entry; `fetch.py` tries the release list three times
  ([#56](https://github.com/datenoio/internacia-web/pull/56)).
- The AX42 server gave a missing `/_astro/` file the year-long immutable cache; 404 responses now
  get `max-age=600` ([#53](https://github.com/datenoio/internacia-web/pull/53)).
- `astro check` reports no hints ([#52](https://github.com/datenoio/internacia-web/pull/52)).

### Security

- The AX42 server sends `X-Content-Type-Options: nosniff` and
  `Strict-Transport-Security: max-age=31536000` (this host only, no preload). There are no frame
  restrictions, since other sites frame `/embed/`. The server gets these headers when a maintainer
  copies the snippet and reloads Caddy (`deploy/ax42/README.md`, step 6)
  ([#53](https://github.com/datenoio/internacia-web/pull/53)).

## [1.1.0] - 2026-12-16

Built from [internacia-db v5.4.0](https://github.com/datenoio/internacia-db/releases/tag/v5.4.0)
(contract 5.4). 1.0.0 was built from v5.3.0.

### Added

- Earlier membership periods of re-admitted members (48 periods in 18 organizations, for example
  Greece in the Council of Europe, 1949–1970)
  ([#48](https://github.com/datenoio/internacia-web/pull/48)):
  - organization and country cards show them under the member's name ("Earlier period:
    1949-08-09 to 1970-12-31");
  - the Markdown twins show them in an "Earlier periods" column;
  - the JSON rows carry them in `prior_periods`, and the members CSV in a `prior_periods` column.
- `check_site.py` compares the earlier periods in every form with the release's
  `membership_prior_periods` table, and recounts each card's members by year from the roster
  (15 checks in all) ([#48](https://github.com/datenoio/internacia-web/pull/48),
  [#51](https://github.com/datenoio/internacia-web/pull/51)).

### Changed

- Data: internacia-db v5.4.0. 5,384 trade agreements, 75 more than in v5.3.0; 12,092 more
  `joined` dates and 58 more `left` dates on membership edges. The site reads `trade_agreements`
  without the derived DATE columns of contract 5.4, so an agreement's record matches the export
  ([#47](https://github.com/datenoio/internacia-web/pull/47)).
- Membership charts count earlier periods
  ([#51](https://github.com/datenoio/internacia-web/pull/51)):
  - the "Membership over time" chart on organization cards and the accession timeline explorer
    count a re-admitted member in each of its periods;
  - the explorer's map shows a re-admitted member as former between its periods;
  - the explorer's table lists every year in which a member joined or left.
- The pipeline uses DuckDB 2.0.1 and rounds the Jaccard index exactly
  ([#46](https://github.com/datenoio/internacia-web/pull/46)).
- The entity finder index budget is 320 KB gzip instead of 300 KB: the v5.4.0 index is 298 KB
  ([#49](https://github.com/datenoio/internacia-web/pull/49)).
- A page that misses a Lighthouse gate is judged on the median of three runs
  ([#49](https://github.com/datenoio/internacia-web/pull/49)).
- Dependencies: astro 7.4.14, lighthouse 13.8.0, marked 18.4.1, sharp 0.35.6,
  @axe-core/playwright 4.14.1; pyyaml 6.0.4, zstandard 0.26.0, pytest 9.2.0; actions/setup-node
  7.2.0, actions/upload-artifact 7.0.2 ([#45](https://github.com/datenoio/internacia-web/pull/45),
  [#50](https://github.com/datenoio/internacia-web/pull/50)).

### Fixed

- The Chromium install in CI failed when the Microsoft apt source answered 403. CI drops that
  source and tries the install up to three times
  ([#49](https://github.com/datenoio/internacia-web/pull/49)).

## [1.0.0] - 2026-12-12

Built from [internacia-db v5.3.0](https://github.com/datenoio/internacia-db/releases/tag/v5.3.0)
(contract 5.3). First release.

### Added

- Cards with Markdown and JSON twins: 256 countries and territories, 1,775 international
  organizations and groupings, 5,309 trade agreements, 83 block types, 154 topics, continent and
  UN M49 subregion pages.
- Maps and explorers (`/explore/`): membership maps, memberships per country, accession and
  founding timelines, headquarters map, comparison of organizations and of countries,
  organization hierarchy, statistics and coverage.
- Trade agreements registry (`/agreements/`): index with search and facets; cards with parties,
  roles, instruments and catalogue IDs; a coverage map on every agreement card; trading partners
  on country cards; agreements by year (`/explore/agreements/`).
- Machine-readable layer: static JSON API (`/api/v1/`) with OpenAPI and JSON Schemas, `llms.txt`,
  schema.org JSON-LD, Atom feed of data releases.
- Search: multilingual entity finder and full-text search (Pagefind).
- Embeds: an organization's membership map or a country's memberships, as an iframe or the
  `<internacia-embed>` web component (`/embed/`).
- Hosting: the AX42 server at internacia.io, with GitHub Pages as the fallback; both deploy from
  `main`.
- Quality gates on every build: `check_site.py` compares every card and twin with the release's
  tables and views and holds the size budgets; `astro check` in CI; axe in light and dark themes;
  Lighthouse on sample pages (scores ≥ 0.95, LCP ≤ 2.5 s). The daily data bump opens a pull
  request only after the build, the checks and the audit.

### Changes before 1.0.0

The site had no versions before 1.0.0. The milestones and data moves, by pull request:

- 2026-11-19 — M0: pinned data pipeline, placeholder site and CI
  ([#1](https://github.com/datenoio/internacia-web/pull/1)); M1a: country and organization cards
  with Markdown and JSON twins ([#5](https://github.com/datenoio/internacia-web/pull/5)); M1b:
  membership maps, multilingual finder, OpenAPI and audits
  ([#6](https://github.com/datenoio/internacia-web/pull/6)); M2a: block type, topic, geography
  and statistics pages ([#7](https://github.com/datenoio/internacia-web/pull/7)); M2b: explorers
  ([#8](https://github.com/datenoio/internacia-web/pull/8)); M2c: full-text search and social
  images ([#9](https://github.com/datenoio/internacia-web/pull/9)); M3a: embeddable widgets and
  `repository_dispatch` for data bumps ([#10](https://github.com/datenoio/internacia-web/pull/10)).
- 2026-11-20 — usability rework of navigation, cards, tables and explorers
  ([#11](https://github.com/datenoio/internacia-web/pull/11),
  [#12](https://github.com/datenoio/internacia-web/pull/12)); M3c: the site at internacia.io
  ([#13](https://github.com/datenoio/internacia-web/pull/13)); data v4.0.0
  ([#14](https://github.com/datenoio/internacia-web/pull/14)).
- 2026-11-21 to 2026-11-22 — data v4.1.0 to v4.4.0
  ([#15](https://github.com/datenoio/internacia-web/pull/15),
  [#16](https://github.com/datenoio/internacia-web/pull/16),
  [#17](https://github.com/datenoio/internacia-web/pull/17),
  [#19](https://github.com/datenoio/internacia-web/pull/19)); compare explorer with maps per
  combination and per organization ([#18](https://github.com/datenoio/internacia-web/pull/18));
  trimmed HTML and compact entity JSON to fit the size target
  ([#20](https://github.com/datenoio/internacia-web/pull/20)).
- 2026-11-23 — data v5.0.0 with the trade agreements registry
  ([#21](https://github.com/datenoio/internacia-web/pull/21),
  [#23](https://github.com/datenoio/internacia-web/pull/23),
  [#24](https://github.com/datenoio/internacia-web/pull/24),
  [#27](https://github.com/datenoio/internacia-web/pull/27)); data v5.1.0: investment treaties,
  roles, provisional application, instruments
  ([#25](https://github.com/datenoio/internacia-web/pull/25)); deploy to the AX42 server next to
  GitHub Pages ([#26](https://github.com/datenoio/internacia-web/pull/26),
  [#28](https://github.com/datenoio/internacia-web/pull/28)).
- 2026-11-24 to 2026-11-29 — data v5.2.0
  ([#29](https://github.com/datenoio/internacia-web/pull/29)) and v5.3.0 with DESTA and EDIT IDs
  ([#32](https://github.com/datenoio/internacia-web/pull/32)).
- 2026-12-12 — agreement maps: coverage, trading partners, agreements by year
  ([#43](https://github.com/datenoio/internacia-web/pull/43)); finder index budget, audit in data
  bumps, type checks in CI ([#41](https://github.com/datenoio/internacia-web/pull/41)); review
  fixes ([#42](https://github.com/datenoio/internacia-web/pull/42)); a 51 KB membership edges file
  for the map's count mode instead of the 378 KB `memberships.json`
  ([#44](https://github.com/datenoio/internacia-web/pull/44)).

[Unreleased]: https://github.com/datenoio/internacia-web/compare/v1.1.1...HEAD
[1.1.1]: https://github.com/datenoio/internacia-web/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/datenoio/internacia-web/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/datenoio/internacia-web/releases/tag/v1.0.0
