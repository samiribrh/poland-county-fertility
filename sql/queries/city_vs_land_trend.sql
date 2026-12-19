-- GFR trend for city counties vs land (mostly rural) counties.
SELECT c.county_type,
       m.year,
       COUNT(*)                                    AS n_counties,
       1000.0 * SUM(m.births) / SUM(m.women_15_49) AS gfr
FROM county_metrics AS m
JOIN counties       AS c ON c.county_id = m.county_id
WHERE m.births IS NOT NULL AND m.women_15_49 IS NOT NULL
GROUP BY c.county_type, m.year
ORDER BY c.county_type, m.year;
