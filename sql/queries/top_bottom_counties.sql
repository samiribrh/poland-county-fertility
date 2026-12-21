-- Top and bottom :n counties by age-standardised fertility (SFR) in :year, with voivodeship,
-- area type and births (3-table JOIN). Only counties with at least :min_births births, so the
-- extremes are not small-number noise.
WITH ranked AS (
    SELECT c.name  AS county_name,
           v.name  AS voivodeship,
           c.area_type,
           m.births,
           m.gfr,
           m.sfr,
           ROW_NUMBER() OVER (ORDER BY m.sfr DESC) AS rank_desc,
           ROW_NUMBER() OVER (ORDER BY m.sfr ASC)  AS rank_asc
    FROM county_metrics AS m
    JOIN counties       AS c ON c.county_id = m.county_id
    JOIN voivodeships   AS v ON v.voiv_id   = c.voiv_id
    WHERE m.year = :year AND m.sfr IS NOT NULL AND m.births >= :min_births
)
SELECT 'top' AS group_label, county_name, voivodeship, area_type, CAST(births AS INTEGER) AS births,
       ROUND(sfr, 3) AS sfr, ROUND(gfr, 1) AS gfr
FROM ranked WHERE rank_desc <= :n
UNION ALL
SELECT 'bottom', county_name, voivodeship, area_type, CAST(births AS INTEGER), ROUND(sfr, 3), ROUND(gfr, 1)
FROM ranked WHERE rank_asc <= :n
ORDER BY group_label DESC, sfr DESC;
