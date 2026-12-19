"""SQLite layer: create the schema, load DataFrames, run the named queries in sql/."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from src.config import SQL_DIR

# Parent tables first, so foreign keys are satisfied while loading.
LOAD_ORDER = [
    "voivodeships", "counties", "unit_map", "variables", "flags",
    "observations", "county_metrics", "county_typology", "official_tfr",
]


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
