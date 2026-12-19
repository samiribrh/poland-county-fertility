-- Counties split into 5 wage groups (NTILE) in :year; fertility per group.
WITH quintiles AS (
    SELECT county_id, wage_index, gfr, births, women_15_49,
           NTILE(5) OVER (ORDER BY wage_index) AS wage_quintile
    FROM county_metrics
    WHERE year = :year AND wage_index IS NOT NULL AND gfr IS NOT NULL
)
SELECT wage_quintile,
       COUNT(*)                                    AS n_counties,
       ROUND(MIN(wage_index), 1)                   AS min_wage_index,
       ROUND(MAX(wage_index), 1)                   AS max_wage_index,
       ROUND(AVG(gfr), 2)                          AS avg_county_gfr,
       ROUND(1000.0 * SUM(births) / SUM(women_15_49), 2) AS pooled_gfr
FROM quintiles
GROUP BY wage_quintile
ORDER BY wage_quintile;
