-- Counties split into 5 equal groups by wage level (NTILE) in :year; fertility of each group.
-- Pooled SFR = all births / all expected births of the group: a flat profile means no wage gradient.
WITH quintiles AS (
    SELECT county_id, wage_index, births, expected_births,
           NTILE(5) OVER (ORDER BY wage_index) AS wage_quintile
    FROM county_metrics
    WHERE year = :year AND wage_index IS NOT NULL AND births IS NOT NULL AND expected_births > 0
)
SELECT wage_quintile,
       COUNT(*)                                       AS n_counties,
       ROUND(MIN(wage_index), 1)                      AS min_wage_index,
       ROUND(MAX(wage_index), 1)                      AS max_wage_index,
       CAST(SUM(births) AS INTEGER)                   AS births,
       ROUND(SUM(births) / SUM(expected_births), 3)   AS pooled_sfr
FROM quintiles
GROUP BY wage_quintile
ORDER BY wage_quintile;
