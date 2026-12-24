"""Streamlit dashboard: "Where are Polish babies still born?"

Run:  streamlit run app.py
Reads only data/project.db (built by scripts/run_pipeline.py). If the file is
missing, it is downloaded from the project's GitHub repository, so the app works
straight from the code-only submission zip. No BDL API calls are made here.

Design rules: the sidebar only chooses counties; a year or a measure is chosen in the
tab that uses it. Every headline is computed from the data the tab shows, and
county or area comparisons start in 2020 (one census population base).

The code lives in the dashboard package: data.py (loading, caching), context.py (values
shared by all tabs), helpers.py, settings.py and one module per tab in dashboard/tabs/.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")                             # draw figures off-screen (server, no display)

import streamlit as st  # noqa: E402 - after choosing the matplotlib backend

from dashboard.context import build_context  # noqa: E402
from dashboard.data import load_tables  # noqa: E402
from dashboard.settings import AREAS  # noqa: E402
from dashboard.tabs import about, associations, births, overview, profile, quality, trends  # noqa: E402
from src import config, plots  # noqa: E402
from src.db import ensure_database  # noqa: E402

TABS = [("Overview", overview), ("Trends", trends), ("Why births fell", births),
        ("What goes with fertility", associations), ("County profile", profile),
        ("Data quality", quality), ("About & definitions", about)]

st.set_page_config(page_title="Where are Polish babies still born?", page_icon="📉", layout="wide")

try:
    db_path = ensure_database(config.DB_PATH, config.DB_DOWNLOAD_URL)
    db_modified = db_path.stat().st_mtime
    voivodeships = sorted(load_tables(str(db_path), db_modified)["metrics"]["voivodeship"].unique(),
                          key=plots.polish_sort_key)
except Exception as exc:  # noqa: BLE001 - shown to the user instead of a traceback
    st.error(f"Database not available: {exc}")
    st.stop()

# --- Sidebar: which counties ------------------------------------------------------------
st.sidebar.header("Which counties")
voivs = st.sidebar.multiselect("Voivodeships (empty = all)", voivodeships, key="voivodeships")
areas = st.sidebar.multiselect("Area type (empty = all)", AREAS, key="area_type",
                               help="Metro core = regional capital city; Suburban ring = land county bordering one; "
                                    "Other city; Periphery = other land counties. (City counties = metro cores + "
                                    "other cities; land counties = rings + periphery.)")
st.sidebar.caption("The filters apply to the map, rankings, trends by area and voivodeship, the births "
                   "decomposition, the associations and the county list. National figures are always all of "
                   "Poland and say so. Data: GUS Bank Danych Lokalnych (Statistics Poland). On a phone, open the "
                   "filters with ›› at the top left.")

ctx = build_context(str(db_path), db_modified, voivs, areas)

st.title("Where are Polish babies still born?")
st.caption(f"Fertility across Poland's counties, {ctx.years[0]}–{ctx.last}. Selected: {ctx.selection}. "
           "All relationships are associations, not causal effects.")
if ctx.filtered.empty:
    st.info("No counties match the filters. Remove a filter in the sidebar.")
    st.stop()

for tab, (_, module) in zip(st.tabs([title for title, _ in TABS]), TABS, strict=True):
    with tab:
        module.render(ctx)
