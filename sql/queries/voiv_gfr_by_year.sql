-- GFR per voivodeship and year, weighted correctly: total births / total women.
SELECT v.name AS voivodeship,
       m.year,
       SUM(m.births)                              AS births,
       SUM(m.women_15_49)                         AS women_15_49,
       1000.0 * SUM(m.births) / SUM(m.women_15_49) AS gfr
FROM county_metrics AS m
JOIN counties       AS c ON c.county_id = m.county_id
JOIN voivodeships   AS v ON v.voiv_id   = c.voiv_id
WHERE m.births IS NOT NULL AND m.women_15_49 IS NOT NULL
GROUP BY v.name, m.year
ORDER BY v.name, m.year;
