-- Number of counties of each type per voivodeship.
SELECT v.name AS voivodeship,
       t.type,
       COUNT(*) AS n_counties
FROM county_typology AS t
JOIN counties        AS c ON c.county_id = t.county_id
JOIN voivodeships    AS v ON v.voiv_id   = c.voiv_id
GROUP BY v.name, t.type
ORDER BY v.name, n_counties DESC;
