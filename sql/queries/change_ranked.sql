-- Change in fertility between two years per county, ranked inside each voivodeship.
-- Ranked by the change in the age-standardised ratio (SFR); GFR change shown too. Recommended: years on the
-- same census population base (2020 or later), e.g. :y0 = 2020, :y1 = 2025.
WITH start_year AS (
    SELECT county_id, gfr AS gfr_0, sfr AS sfr_0 FROM county_metrics WHERE year = :y0
),
end_year AS (
    SELECT county_id, gfr AS gfr_1, sfr AS sfr_1 FROM county_metrics WHERE year = :y1
),
changes AS (
    SELECT c.county_id, c.name AS county_name, c.voiv_id, c.area_type,
           s.gfr_0, e.gfr_1, s.sfr_0, e.sfr_1,
           100.0 * (e.gfr_1 - s.gfr_0) / s.gfr_0 AS pct_change,
           100.0 * (e.sfr_1 - s.sfr_0) / s.sfr_0 AS sfr_pct_change
    FROM start_year AS s
    JOIN end_year   AS e ON e.county_id = s.county_id
    JOIN counties   AS c ON c.county_id = s.county_id
    WHERE s.gfr_0 > 0 AND e.gfr_1 IS NOT NULL
)
SELECT ch.county_name,
       v.name AS voivodeship,
       ch.area_type,
       ROUND(ch.gfr_0, 2) AS gfr_start,
       ROUND(ch.gfr_1, 2) AS gfr_end,
       ROUND(ch.pct_change, 2) AS pct_change,
       ROUND(ch.sfr_pct_change, 2) AS sfr_pct_change,
       RANK() OVER (PARTITION BY ch.voiv_id ORDER BY ch.sfr_pct_change DESC) AS rank_in_voiv
FROM changes AS ch
JOIN voivodeships AS v ON v.voiv_id = ch.voiv_id
ORDER BY v.name, rank_in_voiv;
