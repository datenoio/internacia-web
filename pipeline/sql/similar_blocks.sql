-- Five intblocks with the highest Jaccard overlap of current member countries (SPEC §6.5, item 8).
-- Only blocks with at least three current country members take part, so tiny rosters do not
-- produce meaningless perfect matches.
WITH m AS (
    SELECT DISTINCT intblock_id AS id, country_code AS code
    FROM current_memberships
    WHERE include_type IN ('country', 'territory')
),
n AS (
    SELECT id, count(*) AS total FROM m GROUP BY id HAVING count(*) >= 3
),
mm AS (
    SELECT m.* FROM m JOIN n USING (id)
),
pairs AS (
    SELECT a.id AS id, b.id AS other, count(*) AS shared
    FROM mm AS a
    JOIN mm AS b ON a.code = b.code AND a.id <> b.id
    GROUP BY ALL
)
SELECT
    p.id,
    p.other,
    p.shared,
    -- Rounded half up in integer arithmetic: DuckDB 1.5 and 2.0 round a DOUBLE that falls on a
    -- tie differently (round(97 / 160, 4) is 0.6063 on 1.5.4, 0.6062 on 2.0.1).
    (p.shared * 20000 + (na.total + nb.total - p.shared)) // (2 * (na.total + nb.total - p.shared)) / 10000 AS jaccard
FROM pairs AS p
JOIN n AS na ON na.id = p.id
JOIN n AS nb ON nb.id = p.other
QUALIFY row_number() OVER (PARTITION BY p.id ORDER BY jaccard DESC, p.shared DESC, p.other) <= 5
ORDER BY p.id, jaccard DESC, p.shared DESC, p.other
