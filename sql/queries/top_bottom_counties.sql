-- Top and bottom :n counties by GFR in :year, with voivodeship names (3-table JOIN).
WITH ranked AS (
    SELECT c.name  AS county_name,
           v.name  AS voivodeship,
           c.county_type,
           m.gfr,
           ROW_NUMBER() OVER (ORDER BY m.gfr DESC) AS rank_desc,
           ROW_NUMBER() OVER (ORDER BY m.gfr ASC)  AS rank_asc
    FROM county_metrics AS m
    JOIN counties       AS c ON c.county_id = m.county_id
    JOIN voivodeships   AS v ON v.voiv_id   = c.voiv_id
    WHERE m.year = :year AND m.gfr IS NOT NULL
)
SELECT 'top' AS group_label, county_name, voivodeship, county_type, ROUND(gfr, 2) AS gfr
FROM ranked WHERE rank_desc <= :n
UNION ALL
SELECT 'bottom', county_name, voivodeship, county_type, ROUND(gfr, 2)
FROM ranked WHERE rank_asc <= :n
ORDER BY group_label DESC, gfr DESC;
