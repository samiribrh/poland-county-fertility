-- Number of counties of each wage × fertility group per area type (3-table JOIN + GROUP BY).
SELECT c.area_type,
       t.type,
       COUNT(*) AS n_counties
FROM county_typology AS t
JOIN counties        AS c ON c.county_id = t.county_id
GROUP BY c.area_type, t.type
ORDER BY c.area_type, n_counties DESC;
