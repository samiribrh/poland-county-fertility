-- GFR and age-standardised SFR per voivodeship and year, pooled: total births / total women
-- (or total expected births).
-- HAVING keeps only years in which EVERY county of the voivodeship has data
-- (a partly published year would otherwise look like a fake drop).
SELECT v.name AS voivodeship,
       m.year,
       SUM(m.births)                              AS births,
       SUM(m.women_15_49)                         AS women_15_49,
       1000.0 * SUM(m.births) / SUM(m.women_15_49) AS gfr,
       SUM(m.births) / SUM(m.expected_births)      AS sfr
FROM county_metrics AS m
JOIN counties       AS c ON c.county_id = m.county_id
JOIN voivodeships   AS v ON v.voiv_id   = c.voiv_id
WHERE m.births IS NOT NULL AND m.women_15_49 IS NOT NULL
GROUP BY v.voiv_id, v.name, m.year
HAVING COUNT(*) = (SELECT COUNT(*) FROM counties AS c2 WHERE c2.voiv_id = v.voiv_id)
ORDER BY v.name, m.year;
