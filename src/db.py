"""SQLite layer: create the schema, load DataFrames, run the named queries in sql/."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
import requests

from src.config import SQL_DIR

# Parent tables first, so foreign keys are satisfied while loading.
LOAD_ORDER = [
    "voivodeships", "counties", "unit_map", "variables", "flags",
    "observations", "county_metrics", "county_typology", "official_tfr",
    "county_women_age", "national_asfr",
]


def _is_valid_database(path: Path) -> bool:
    """True if the file exists, is not empty and contains the project tables."""
    if not path.exists() or path.stat().st_size == 0:
        return False
    try:
        # closing(...) really closes the file; "with sqlite3.connect()" alone only commits
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='county_metrics'"
            ).fetchone()[0] == 1
    except sqlite3.DatabaseError:
        return False


def ensure_database(path: Path | str, url: str) -> Path:
    """Return a usable DB path; download the published database if the file is missing, empty or broken."""
    path = Path(path)
    if _is_valid_database(path):
        return path
    if not url:
        raise FileNotFoundError(
            f"{path} not found. Run `python scripts/run_pipeline.py` (needs a BDL API key) "
            "or set DB_DOWNLOAD_URL in src/config.py."
        )
    response = requests.get(url, timeout=120)
    response.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".download")
    tmp.write_bytes(response.content)
    if not _is_valid_database(tmp):            # e.g. an HTML error page or a cut-off download
        tmp.unlink()
        raise ValueError(f"The file downloaded from {url} is not the project database.")
    tmp.replace(path)
    return path


def connect(path: Path | str) -> sqlite3.Connection:
    """Open a connection with foreign-key checks switched on (SQLite has them off by default)."""
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    """Create all tables from sql/schema.sql."""
    conn.executescript((SQL_DIR / "schema.sql").read_text(encoding="utf-8"))


def load_tables(conn: sqlite3.Connection, tables: dict[str, pd.DataFrame]) -> None:
    """Insert DataFrames into the existing tables, parents before children."""
    unknown = set(tables) - set(LOAD_ORDER)
    if unknown:
        raise ValueError(f"Unknown tables: {sorted(unknown)}")
    for name in LOAD_ORDER:
        if name in tables:
            tables[name].to_sql(name, conn, if_exists="append", index=False)
    conn.commit()


def run_query(conn: sqlite3.Connection, name: str, params: dict | None = None) -> pd.DataFrame:
    """Run sql/queries/<name>.sql with named parameters (e.g. ``:year``) → DataFrame."""
    sql = (SQL_DIR / "queries" / f"{name}.sql").read_text(encoding="utf-8")
    return pd.read_sql_query(sql, conn, params=params or {})


# --- Ready-made views used by the notebook and the Streamlit app -------------
METRICS_NAMED_SQL = """
SELECT m.*, c.name, c.county_type, c.teryt, c.subregion_id, c.area_type, c.rebasing_effect,
       v.name AS voivodeship,
       c.name || ' (' || v.name || ')' AS label,   -- unique: 10 county names occur twice in Poland
       t.type, t.quality_grade
FROM county_metrics AS m
JOIN counties       AS c ON c.county_id = m.county_id
JOIN voivodeships   AS v ON v.voiv_id   = c.voiv_id
LEFT JOIN county_typology AS t ON t.county_id = m.county_id
ORDER BY c.name, m.year
"""

NATIONAL_SQL = """
SELECT year,
       SUM(births)                                AS births,
       SUM(women_15_49)                           AS women_15_49,
       1000.0 * SUM(births) / SUM(women_15_49)    AS gfr,
       1000.0 * SUM(births) / SUM(population)     AS crude_birth_rate,
       (SELECT 5 * SUM(a.asfr) FROM national_asfr AS a WHERE a.year = county_metrics.year) AS tfr,
       (SELECT t.tfr FROM official_tfr AS t
        WHERE t.subregion_id = 'PL' AND t.year = county_metrics.year)                  AS official_tfr
FROM county_metrics
WHERE births IS NOT NULL AND women_15_49 IS NOT NULL AND population IS NOT NULL
GROUP BY year
HAVING COUNT(*) = (SELECT COUNT(*) FROM counties)   -- only years where every county has data
ORDER BY year
"""


def load_metrics_named(conn: sqlite3.Connection) -> pd.DataFrame:
    """County metrics with county name, type, voivodeship and typology (one row per county-year)."""
    return pd.read_sql_query(METRICS_NAMED_SQL, conn)


def load_national(conn: sqlite3.Connection) -> pd.DataFrame:
    """National totals per year; GFR from summed births and women (never an average of rates)."""
    return pd.read_sql_query(NATIONAL_SQL, conn)
