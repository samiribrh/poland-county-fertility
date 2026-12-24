"""Loading and caching for the dashboard. Every function reads the SQLite database, never the BDL API.

Caching is keyed on the database path and its file time, so a rebuilt database is reloaded automatically.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard.helpers import short_name
from src import config, geo
from src.db import connect, load_metrics_named, load_national, run_query
from src.logic import detect_anomalies, relative_jumps
from src.standardise import decompose_from_tables


@st.cache_data(show_spinner="Loading data…")
def load_tables(db_path: str, modified: float) -> dict[str, pd.DataFrame]:
    """All tables the app needs, with county labels and only the years in which every county has data."""
    conn = connect(db_path)
    try:
        tables = {
            "metrics": load_metrics_named(conn),
            "national": load_national(conn),
            "unit_map": pd.read_sql_query("SELECT * FROM unit_map", conn),
            "missing": run_query(conn, "missing_data_report"),
            "validation": run_query(conn, "tfr_validation"),
            "women_age": pd.read_sql_query("SELECT * FROM county_women_age", conn),
            "asfr": pd.read_sql_query("SELECT * FROM national_asfr", conn),
        }
    finally:
        conn.close()
    complete_years = set(tables["national"]["year"])            # load_national keeps complete years only
    metrics = tables["metrics"][tables["metrics"]["year"].isin(complete_years)].copy()
    metrics["county"] = [county_label(name, voivodeship)
                         for name, voivodeship in zip(metrics["name"], metrics["voivodeship"], strict=True)]
    tables["metrics"] = metrics
    return tables


def county_label(name: str, voivodeship: str) -> str:
    """'kartuski (Pomorskie)', 'Siedlce (city, Mazowieckie)': names repeat across voivodeships."""
    short = short_name(name)
    return f"{short[:-1]}, {voivodeship})" if short.endswith(" (city)") else f"{short} ({voivodeship})"


@st.cache_data(show_spinner="Loading county borders…")
def _load_borders() -> dict:
    return geo.load_geojson(config.GEOJSON_URL, config.GEOJSON_CACHE)


def load_borders() -> dict | None:
    """County borders, or None if they cannot be downloaded (a failure is not cached, so it retries)."""
    try:
        return _load_borders()
    except Exception:  # noqa: BLE001 - no network: the map shows a warning instead of failing
        return None


@st.cache_data(show_spinner="Decomposing births…")
def decomposition(db_path: str, modified: float, county_ids: tuple[str, ...], start: int, end: int) -> pd.DataFrame:
    """Births decomposition for a selection of counties (cached per selection and period)."""
    tables = load_tables(db_path, modified)
    metrics, selected = tables["metrics"], set(county_ids)
    women = tables["women_age"][tables["women_age"]["county_id"].isin(selected)]
    births = metrics.loc[metrics["county_id"].isin(selected), ["county_id", "year", "births"]]
    groups = metrics.drop_duplicates("county_id").set_index("county_id")["area_type"]
    return decompose_from_tables(women, tables["asfr"], births, groups, start, end)


@st.cache_data(show_spinner=False)
def unusual_jumps(db_path: str, modified: float) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Per county: births jumps >30%, women 15–49 jumps >10% outside census years, and years in which
    births broke away from Poland's trend beyond chance (|z| ≥ 4.5, see logic.relative_jumps)."""
    tables = load_tables(db_path, modified)
    known = {int(y) for y in tables["unit_map"]["change_year"].dropna()}
    national_births = tables["national"].set_index("year")["births"]
    jumps, transfers, breaks = [], [], []
    for label, part in tables["metrics"].groupby("county"):
        by_year = part.set_index("year")
        jumps += [{"County": label, "Year": str(y)} for y in detect_anomalies(by_year["births"], known)]
        transfers += [{"County": label, "Year": str(y)} for y in detect_anomalies(
            by_year["women_15_49"], known | set(config.CENSUS_REBASING_YEARS),
            threshold_pct=config.TYPOLOGY["boundary_jump_pct"])]
        breaks += [{"County": label, "Year": str(y),
                    "Births": f"{by_year.loc[y - 1, 'births']:,.0f} → {by_year.loc[y, 'births']:,.0f}",
                    "Poland": f"{(national_births[y] / national_births[y - 1] - 1) * 100:+.0f}%"}
                   for y in relative_jumps(by_year["births"], national_births)]
    return (pd.DataFrame(jumps, columns=["County", "Year"]), pd.DataFrame(transfers, columns=["County", "Year"]),
            pd.DataFrame(breaks, columns=["County", "Year", "Births", "Poland"]))
