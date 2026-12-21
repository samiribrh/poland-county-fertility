-- Births and fertility by area type (metro core / suburban ring / other city / periphery).
-- GFR and SFR are pooled: total births / total women (or expected births) of the group.
SELECT c.area_type,
       m.year,
       COUNT(*)                                       AS n_counties,
       SUM(m.births)                                  AS births,
       1000.0 * SUM(m.births) / SUM(m.women_15_49)    AS gfr,
       SUM(m.births) / SUM(m.expected_births)         AS sfr
FROM county_metrics AS m
JOIN counties       AS c ON c.county_id = m.county_id
WHERE m.births IS NOT NULL AND m.women_15_49 IS NOT NULL AND m.expected_births IS NOT NULL
GROUP BY c.area_type, m.year
HAVING COUNT(*) = (SELECT COUNT(*) FROM counties AS c2 WHERE c2.area_type = c.area_type)
ORDER BY c.area_type, m.year;
