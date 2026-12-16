import json

import duckdb
import pytest

from build_data import BuildError, build_meta, check_duckdb_version, load_releases

META_ROW = "('{name}', '{version}', '2026-10-22T11:26:42Z', '{commit}', {rows}, 'hash', 'CC-BY-4.0', '{contract}')"


def make_release(cache_root, lock, *, version=None, commit="e3500d4", contract="5.0", row_counts=None):
    """Write a tiny internacia.duckdb and contract.json shaped like a real release."""
    assets = cache_root / lock.tag / "assets"
    assets.mkdir(parents=True)
    (assets / "contract.json").write_text(json.dumps({"contract_version": contract, "min_duckdb": "1.0.0"}))
    rows = {"countries": 3, "intblocks": 2, "blocktypes": 1, "memberships": 3, **(row_counts or {})}
    con = duckdb.connect(str(assets / "internacia.duckdb"))
    con.execute("""
        CREATE TABLE countries AS SELECT * FROM (VALUES
            ('FR', 'official_iso3166_1'), ('DE', 'official_iso3166_1'), ('XK', 'user_assigned')
        ) t(code, code_status);
        CREATE TABLE intblocks AS
            SELECT 'EU' AS id, [{'key': 'economy', 'name': 'Economy'}, {'key': 'trade', 'name': 'Trade'}] AS topics
            UNION ALL SELECT 'NATO', [{'key': 'trade', 'name': 'Trade'}];
        CREATE TABLE blocktypes AS SELECT 'intorg' AS id;
        CREATE TABLE memberships AS SELECT * FROM (VALUES
            ('EU', 'FR', 'member', NULL), ('EU', 'DE', 'member', NULL), ('NATO', 'XK', 'former_member', '2020')
        ) t(intblock_id, country_code, status, "left");
        CREATE VIEW current_memberships AS SELECT * FROM memberships WHERE "left" IS NULL;
        CREATE TABLE trade_agreements AS SELECT * FROM (VALUES ('USKR', 'in_force'), ('EUMX', 'terminated')) t(id, status);
        CREATE TABLE _meta (dataset VARCHAR, version VARCHAR, build_date VARCHAR, git_commit VARCHAR,
            row_count BIGINT, schema_hash VARCHAR, data_license VARCHAR, contract_version VARCHAR);
    """)
    values = ", ".join(
        META_ROW.format(name=name, version=version or lock.version, commit=commit, rows=n, contract=contract)
        for name, n in rows.items()
    )
    con.execute(f"INSERT INTO _meta VALUES {values}")
    con.close()


def test_build_writes_meta(tmp_path, lock):
    make_release(tmp_path / "cache", lock)
    meta = build_meta(lock, tmp_path / "cache")
    assert meta["counts"] == {
        "countries": 3,
        "iso_countries": 2,
        "intblocks": 2,
        "blocktypes": 1,
        "topics": 2,
        "memberships": 3,
        "current_memberships": 2,
        "trade_agreements": 2,
        "trade_agreements_in_force": 1,
    }
    assert meta["data"]["version"] == "5.0.0"
    assert meta["data"]["contract_version"] == "5.0"
    assert meta["data"]["build_date"] == "2026-10-22T11:26:42Z"


def test_build_requires_fetch(tmp_path, lock):
    with pytest.raises(BuildError, match="run pipeline/fetch.py first"):
        build_meta(lock, tmp_path / "cache")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"version": "3.1.0"}, "lock file pins 5.0.0"),
        ({"commit": "deadbee"}, "git_commit"),
        ({"contract": "4.4"}, "supports MAJOR 5"),
        ({"contract": "6.0"}, "supports MAJOR 5"),
        ({"row_counts": {"countries": 256}}, "row_count of countries is 256"),
    ],
)
def test_build_rejects_mismatch(tmp_path, lock, kwargs, message):
    make_release(tmp_path / "cache", lock, **kwargs)
    with pytest.raises(BuildError, match=message):
        build_meta(lock, tmp_path / "cache")


def test_check_duckdb_version():
    check_duckdb_version({"min_duckdb": "1.5.4"}, installed="1.5.4")
    check_duckdb_version({}, installed="0.1.0")
    with pytest.raises(BuildError, match="older than min_duckdb"):
        check_duckdb_version({"min_duckdb": "1.5.4"}, installed="1.5.3")


@pytest.mark.parametrize("sql_name", ["similar_blocks", "similar_countries"])
def test_jaccard_rounds_ties_half_up(sql_name):
    """97 shared of 160 is 0.60625: 0.6063 on every DuckDB version (2.0 rounds the DOUBLE down)."""
    from build_data import query_rows

    con = duckdb.connect()
    # similar_blocks: blocks A and B share 97 of 160 countries. similar_countries: countries A and
    # B share 97 of 160 blocks (the same table with the columns swapped).
    a = [f"S{i}" for i in range(97)] + [f"A{i}" for i in range(30)]
    b = [f"S{i}" for i in range(97)] + [f"B{i}" for i in range(33)]
    rows = [("A", x) for x in a] + [("B", x) for x in b]
    if sql_name == "similar_countries":
        rows = [(x, y) for y, x in rows]
    con.execute("CREATE TABLE current_memberships (intblock_id VARCHAR, country_code VARCHAR, include_type VARCHAR)")
    con.executemany("INSERT INTO current_memberships VALUES (?, ?, 'country')", rows)
    got = {(r.get("id") or r.get("code"), r["other"]): r["jaccard"] for r in query_rows(con, sql_name)}
    assert got[("A", "B")] == 0.6063


PINNED = {"tag": "v5.3.0", "build_date": "2026-12-01T10:00:00Z", "release_url": "https://example.org/releases/tag/v5.3.0"}


def _listed(*tags):
    return [{"tag": t, "name": t, "published_at": "2026-12-01T12:00:00Z", "url": f"u/{t}", "body": "notes"} for t in tags]


def test_load_releases_drops_newer_than_pinned(tmp_path):
    (tmp_path / "releases.json").write_text(json.dumps(_listed("v5.4.0", "v5.3.0", "v5.2.10", "v5.10.0")))
    assert [r["tag"] for r in load_releases(tmp_path, PINNED)] == ["v5.3.0", "v5.2.10"]


@pytest.mark.parametrize("listed", [None, [], _listed("v5.4.0", "v5.2.0")])
def test_load_releases_keeps_pinned_entry(tmp_path, listed):
    if listed is not None:
        (tmp_path / "releases.json").write_text(json.dumps(listed))
    got = load_releases(tmp_path, PINNED)
    assert got[0] == {"tag": "v5.3.0", "name": "v5.3.0", "published_at": PINNED["build_date"], "url": PINNED["release_url"], "body": ""}
    assert [r["tag"] for r in got[1:]] == (["v5.2.0"] if listed else [])
