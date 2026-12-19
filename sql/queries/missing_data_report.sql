-- Which variables have flagged (not normal) values, by flag (3-table JOIN + HAVING).
SELECT var.short_name   AS variable,
       f.symbol         AS flag_symbol,
       f.description    AS flag_description,
       f.policy,
       COUNT(*)         AS n,
       MIN(o.year)      AS first_year,
       MAX(o.year)      AS last_year
FROM observations AS o
JOIN flags        AS f   ON f.flag_id       = o.flag_id
JOIN variables    AS var ON var.variable_id = o.variable_id
WHERE f.policy <> 'keep'
GROUP BY var.short_name, f.flag_id
HAVING COUNT(*) > 0
ORDER BY n DESC;
