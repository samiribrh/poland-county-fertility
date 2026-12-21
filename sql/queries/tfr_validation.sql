-- Our GFR and age-standardised TFR aggregated to subregions vs the official GUS TFR (validation).
WITH sub AS (
    SELECT c.subregion_id,
           m.year,
           1000.0 * SUM(m.births) / SUM(m.women_15_49) AS gfr,
           SUM(m.births) / SUM(m.expected_births)      AS sfr
    FROM county_metrics AS m
    JOIN counties       AS c ON c.county_id = m.county_id
    WHERE m.births IS NOT NULL AND m.women_15_49 IS NOT NULL AND m.expected_births IS NOT NULL
    GROUP BY c.subregion_id, m.year
)
SELECT sub.subregion_id, sub.year, ROUND(sub.gfr, 2) AS gfr, ROUND(sub.sfr, 4) AS sfr, t.tfr
FROM sub
JOIN official_tfr AS t ON t.subregion_id = sub.subregion_id AND t.year = sub.year
ORDER BY sub.year, sub.subregion_id;
