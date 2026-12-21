-- Change in fertility per county between two 3-year windows, ranked inside each voivodeship.
-- Windows: :y0 .. :y0+2 and :y1-2 .. :y1 (e.g. 2020–22 vs 2023–25), pooled as total births / total
-- denominator, so single-year noise in small counties is reduced. Ranked by the change in the
-- age-standardised ratio (SFR); GFR change shown too. Use windows on one census base (2020 or later).
WITH windows AS (
    SELECT county_id,
           CASE WHEN year BETWEEN :y0 AND :y0 + 2 THEN 'start'
                WHEN year BETWEEN :y1 - 2 AND :y1 THEN 'end' END AS window,
           births, women_15_49, expected_births
    FROM county_metrics
    WHERE (year BETWEEN :y0 AND :y0 + 2 OR year BETWEEN :y1 - 2 AND :y1) AND births IS NOT NULL
),
pooled AS (
    SELECT county_id, window,
           1000.0 * SUM(births) / SUM(women_15_49) AS gfr,
           SUM(births) / SUM(expected_births)      AS sfr,
           SUM(births) / COUNT(*)                   AS births_per_year
    FROM windows
    GROUP BY county_id, window
),
changes AS (
    SELECT c.county_id, c.name AS county_name, c.voiv_id, c.area_type,
           s.gfr AS gfr_0, e.gfr AS gfr_1, s.sfr AS sfr_0, e.sfr AS sfr_1, e.births_per_year,
           100.0 * (e.gfr - s.gfr) / s.gfr AS pct_change,
           100.0 * (e.sfr - s.sfr) / s.sfr AS sfr_pct_change
    FROM pooled   AS s
    JOIN pooled   AS e ON e.county_id = s.county_id AND e.window = 'end'
    JOIN counties AS c ON c.county_id = s.county_id
    WHERE s.window = 'start' AND s.gfr > 0
)
SELECT ch.county_name,
       v.name AS voivodeship,
       ch.area_type,
       :y0 AS window_start,
       :y1 AS window_end,
       ROUND(ch.births_per_year) AS births_per_year,
       ROUND(ch.sfr_0, 3) AS sfr_start,
       ROUND(ch.sfr_1, 3) AS sfr_end,
       ROUND(ch.pct_change, 1) AS pct_change,
       ROUND(ch.sfr_pct_change, 1) AS sfr_pct_change,
       RANK() OVER (PARTITION BY ch.voiv_id ORDER BY ch.sfr_pct_change DESC) AS rank_in_voiv
FROM changes AS ch
JOIN voivodeships AS v ON v.voiv_id = ch.voiv_id
ORDER BY v.name, rank_in_voiv;
