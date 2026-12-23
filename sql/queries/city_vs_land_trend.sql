-- Age-standardised fertility (pooled SFR) of city counties vs land (mostly rural) counties per year.
SELECT c.county_type,
       m.year,
       COUNT(*)                                AS n_counties,
       SUM(m.births) / SUM(m.expected_births)  AS sfr
FROM county_metrics AS m
JOIN counties       AS c ON c.county_id = m.county_id
WHERE m.births IS NOT NULL AND m.expected_births > 0
GROUP BY c.county_type, m.year
HAVING COUNT(*) = (SELECT COUNT(*) FROM counties AS c2 WHERE c2.county_type = c.county_type)  -- complete years only
ORDER BY c.county_type, m.year;
