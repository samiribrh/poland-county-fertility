-- GFR change 2014 -> 2024 per county, ranked inside each voivodeship (CTE + window function).
WITH start_year AS (
    SELECT county_id, gfr AS gfr_2014 FROM county_metrics WHERE year = 2014
),
end_year AS (
    SELECT county_id, gfr AS gfr_2024 FROM county_metrics WHERE year = 2024
),
changes AS (
    SELECT c.county_id, c.name AS county_name, c.voiv_id,
           s.gfr_2014, e.gfr_2024,
           100.0 * (e.gfr_2024 - s.gfr_2014) / s.gfr_2014 AS pct_change
    FROM start_year AS s
    JOIN end_year   AS e ON e.county_id = s.county_id
    JOIN counties   AS c ON c.county_id = s.county_id
    WHERE s.gfr_2014 > 0 AND e.gfr_2024 IS NOT NULL
)
SELECT ch.county_name,
       v.name AS voivodeship,
       ROUND(ch.gfr_2014, 2) AS gfr_2014,
       ROUND(ch.gfr_2024, 2) AS gfr_2024,
       ROUND(ch.pct_change, 2) AS pct_change,
       RANK() OVER (PARTITION BY ch.voiv_id ORDER BY ch.pct_change DESC) AS rank_in_voiv
FROM changes AS ch
JOIN voivodeships AS v ON v.voiv_id = ch.voiv_id
ORDER BY v.name, rank_in_voiv;
