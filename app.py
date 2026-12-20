"""Streamlit dashboard: "Where are Polish babies still born?"

Run:  streamlit run app.py
Reads only data/project.db (built by scripts/run_pipeline.py). If the file is
missing, it is downloaded from the project's GitHub repository, so the app
works straight from the code-only submission zip.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import plotly.express as px
import requests
import streamlit as st

from src import config, geo, plots
from src.db import connect, load_metrics_named, load_national, run_query
from src.logic import detect_anomalies

st.set_page_config(page_title="Where are Polish babies still born?", page_icon="📉", layout="wide")

METRICS = {  # metric column -> label shown to the user
    "gfr": "GFR: births per 1000 women aged 15–49",
    "crude_birth_rate": "Crude birth rate: births per 1000 people",
    "wage_index": "Wage index (Poland = 100)",
    "unemployment": "Registered unemployment rate (%)",
    "nursery_places_per_100": "Nursery places per 100 children under 3",
    "dwellings_per_1000": "New dwellings per 1000 people",
    "net_migration": "Net migration per 1000 people",
    "urban_share": "Urban population (%)",
}
SHORT = {  # short names for headings and table columns
    "gfr": "GFR", "crude_birth_rate": "Crude birth rate", "wage_index": "Wage index",
    "unemployment": "Unemployment %", "nursery_places_per_100": "Nursery places /100",
    "dwellings_per_1000": "New dwellings /1000", "net_migration": "Net migration /1000",
    "urban_share": "Urban %", "births": "Births", "women_15_49": "Women 15–49", "population": "Population",
}
EXPLANATORY = [m for m in METRICS if m not in ("gfr", "crude_birth_rate")]
TYPE_COLORS = {"city": plots.BLUE, "land": plots.ORANGE}


# --- Data -------------------------------------------------------------------
def ensure_database(path: Path, url: str) -> Path:
    """Return the DB path, downloading the published database first if it is missing."""
    path = Path(path)
    if path.exists():
        return path
    if not url:
        raise FileNotFoundError(
            f"{path} not found. Run `python scripts/run_pipeline.py` (needs a BDL API key) "
            "or set DB_DOWNLOAD_URL in src/config.py."
        )
    response = requests.get(url, timeout=120)
    response.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    return path


@st.cache_data(show_spinner="Loading data…")
def load_data(db_path: str) -> dict[str, pd.DataFrame]:
    conn = connect(db_path)
    data = {
        "metrics": load_metrics_named(conn),
        "national": load_national(conn),
        "unit_map": pd.read_sql_query("SELECT * FROM unit_map", conn),
        "missing": run_query(conn, "missing_data_report"),
        "validation": run_query(conn, "tfr_validation"),
    }
    conn.close()
    return data


@st.cache_data(show_spinner="Loading county borders…")
def load_borders() -> dict | None:
    try:
        return geo.load_geojson(config.GEOJSON_URL, config.GEOJSON_CACHE)
    except Exception:  # no network: the map tab shows a warning instead of failing
        return None


def pooled_gfr(df: pd.DataFrame) -> float:
    """GFR of a group of counties: total births / total women (never a mean of rates)."""
    valid = df.dropna(subset=["births", "women_15_49"])
    women = valid["women_15_49"].sum()
    return float(valid["births"].sum() / women * 1000) if women else float("nan")


def show(fig) -> None:
    st.pyplot(fig, clear_figure=True)
    plt.close(fig)


def line_chart(wide: pd.DataFrame, y_title: str, colors: dict | None = None) -> None:
    """Interactive line chart (years on x, one line per column), years shown without separators."""
    long = wide.reset_index().melt(id_vars=wide.index.name or "index", var_name="series", value_name="value")
    x = wide.index.name or "index"
    fig = px.line(long, x=x, y="value", color="series", markers=True, color_discrete_map=colors or {},
                  color_discrete_sequence=[plots.BLUE, plots.ORANGE, plots.AQUA])
    fig.update_layout(height=380, xaxis_title="Year", yaxis_title=y_title, legend_title_text="",
                      margin={"l": 10, "r": 10, "t": 10, "b": 10})
    fig.update_xaxes(tickformat="d")
    st.plotly_chart(fig, use_container_width=True)


def table(df: pd.DataFrame, **kwargs) -> None:
    """Dataframe with readable column names and one decimal for numbers."""
    counts = {"births", "women_15_49", "population", "n"}
    config = {c: st.column_config.NumberColumn(SHORT.get(c, c), format="%d" if c in counts else "%.1f")
              for c in df.columns if pd.api.types.is_numeric_dtype(df[c])}
    config.update({c: st.column_config.TextColumn(SHORT.get(c, c.replace("_", " ").capitalize()))
                   for c in df.columns if c not in config})
    st.dataframe(df, column_config=config, use_container_width=True, **kwargs)


try:
    db_path = ensure_database(config.DB_PATH, config.DB_DOWNLOAD_URL)
except Exception as exc:  # noqa: BLE001 - shown to the user
    st.error(f"Database not available: {exc}")
    st.stop()

data = load_data(str(db_path))
metrics, national = data["metrics"], data["national"]
years = sorted(metrics["year"].unique())

# --- Sidebar filters --------------------------------------------------------
st.sidebar.header("Filters")
year = st.sidebar.slider("Year", min_value=int(years[0]), max_value=int(years[-1]), value=int(years[-1]), key="year")
trend_range = st.sidebar.slider("Trend period", min_value=int(years[0]), max_value=int(years[-1]),
                                value=(int(years[0]), int(years[-1])), key="trend_range")
voivs = st.sidebar.multiselect("Voivodeships (empty = all)", sorted(metrics["voivodeship"].unique(),
                               key=plots.polish_sort_key), key="voivodeships")
county_types = st.sidebar.multiselect("County type (empty = all)", ["city", "land"], key="county_type")
typologies = st.sidebar.multiselect("County typology (empty = all)",
                                    sorted(metrics["type"].dropna().unique()), key="typology")
metric = st.sidebar.selectbox("Metric for map and rankings", list(METRICS), format_func=METRICS.get, key="metric")
st.sidebar.caption("Data: GUS Bank Danych Lokalnych. County types use 2014–2024 changes.")

filtered = metrics
if voivs:
    filtered = filtered[filtered["voivodeship"].isin(voivs)]
if county_types:
    filtered = filtered[filtered["county_type"].isin(county_types)]
if typologies:
    filtered = filtered[filtered["type"].isin(typologies)]

st.title("Where are Polish babies still born?")
st.caption("Fertility and local conditions across Poland's counties, 2002–2024. "
           "All relationships shown are associations, not causal effects.")

if filtered.empty:
    st.info("No counties match the filters. Remove a filter in the sidebar.")
    st.stop()

in_year = filtered[filtered["year"] == year]
in_range = filtered[filtered["year"].between(*trend_range)]

tabs = st.tabs(["Overview", "Map", "Trends", "Relationships", "County profile", "Data quality", "About & limitations"])

# --- Overview ---------------------------------------------------------------
with tabs[0]:
    nat = national.set_index("year")
    base_year = 2014 if 2014 in nat.index else years[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(f"Poland GFR {year}", f"{nat.loc[year, 'gfr']:.1f}",
              f"{nat.loc[year, 'gfr'] - nat.loc[base_year, 'gfr']:+.1f} vs {base_year}", delta_color="normal")
    c2.metric(f"Poland births {year}", f"{nat.loc[year, 'births']:,.0f}",
              f"{(nat.loc[year, 'births'] / nat.loc[base_year, 'births'] - 1) * 100:+.1f}% vs {base_year}")
    c3.metric("Counties in filter", f"{in_year['county_id'].nunique()}")
    c4.metric(f"GFR of filtered counties {year}", f"{pooled_gfr(in_year):.1f}")

    st.caption(f"{METRICS[metric]}, {year}")
    left, right = st.columns(2)
    ranked = in_year.dropna(subset=[metric]).sort_values(metric, ascending=False)
    cols = ["label", "county_type", metric]
    with left:
        st.subheader(f"Highest {SHORT[metric]}")
        table(ranked[cols].head(10).rename(columns={"label": "County"}), hide_index=True)
    with right:
        st.subheader(f"Lowest {SHORT[metric]}")
        table(ranked[cols].tail(10).iloc[::-1].rename(columns={"label": "County"}), hide_index=True)
    if len(in_year.dropna(subset=["gfr"])) >= 3:
        chart, note = st.columns([3, 2])
        with chart:
            show(plots.plot_gfr_distribution(filtered, years=(base_year, year)) if year != base_year
                 else plots.plot_gfr_distribution(filtered))
        note.markdown("**How to read it.** Each bar is a share of counties. The whole distribution moved "
                      "left: almost no county in 2024 reaches the 2014 median.")

# --- Map --------------------------------------------------------------------
with tabs[1]:
    borders = load_borders()
    if borders is None:
        st.warning("County borders could not be downloaded, so the map is unavailable offline.")
    else:
        values = geo.values_by_teryt(in_year[["county_id", metric]].rename(columns={metric: "value"}),
                                     data["unit_map"])
        geojson, unmatched = geo.attach_values(borders, values)
        frame = pd.DataFrame([{"teryt": f["properties"]["terc"], "county": f["properties"].get("name", ""),
                               "value": f["properties"]["value"]} for f in geojson["features"]])
        fig = px.choropleth(frame, geojson=geojson, locations="teryt", featureidkey="properties.terc",
                            color="value", hover_name="county", color_continuous_scale="Blues",
                            labels={"value": METRICS[metric]})
        fig.update_geos(fitbounds="locations", visible=False)
        fig.update_layout(height=650, margin={"l": 0, "r": 0, "t": 10, "b": 0})
        st.plotly_chart(fig, use_container_width=True)
        st.caption(f"{METRICS[metric]}, {year}. Grey = no data or excluded by the filters "
                   f"({len(unmatched)} counties). Borders: jusuff/PolandGeoJson (public domain).")

# --- Trends -----------------------------------------------------------------
with tabs[2]:
    show(plots.plot_national_trend(national[national["year"].between(*trend_range)]))
    by_voiv = (in_range.dropna(subset=["births", "women_15_49"])
               .groupby(["voivodeship", "year"])[["births", "women_15_49"]].sum().reset_index())
    by_voiv["gfr"] = by_voiv["births"] / by_voiv["women_15_49"] * 1000
    show(plots.plot_voiv_small_multiples(by_voiv))
    by_type = (in_range.dropna(subset=["births", "women_15_49"])
               .groupby(["county_type", "year"])[["births", "women_15_49"]].sum().reset_index())
    by_type["GFR"] = by_type["births"] / by_type["women_15_49"] * 1000
    st.subheader("City vs land counties")
    line_chart(by_type.pivot(index="year", columns="county_type", values="GFR"), "GFR", TYPE_COLORS)

# --- Relationships ----------------------------------------------------------
with tabs[3]:
    x = st.selectbox("Explanatory variable", EXPLANATORY, format_func=METRICS.get, key="x_var")
    if in_year.dropna(subset=[x, "gfr"]).empty:
        st.info(f"No data for {METRICS[x]} in {year} (this series starts later).")
    else:
        show(plots.plot_wage_vs_gfr(filtered, year, x=x))
    show(plots.plot_correlation_heatmap(filtered, year))
    st.caption("Correlation is not causation: e.g. nursery places are concentrated in cities, "
               "which also have lower fertility (a confounder).")

# --- County profile ---------------------------------------------------------
with tabs[4]:
    labels = sorted(filtered["label"].unique(), key=plots.polish_sort_key)
    county = st.selectbox("County", labels, key="profile_county")
    one = metrics[metrics["label"] == county].sort_values("year")
    info = one.iloc[-1]
    st.markdown(f"**Voivodeship:** {info['voivodeship']} &nbsp;·&nbsp; "
                f"**County type (2014–2024):** {info['type'] if pd.notna(info['type']) else '–'} &nbsp;·&nbsp; "
                f"**Data quality grade:** {info['quality_grade'] if pd.notna(info['quality_grade']) else '–'}")
    voiv_all = metrics[metrics["voivodeship"] == info["voivodeship"]]
    compare = pd.DataFrame({
        county: one.set_index("year")["gfr"],
        info["voivodeship"]: voiv_all.groupby("year").apply(pooled_gfr, include_groups=False),
        "Poland": national.set_index("year")["gfr"],
    })
    compare.columns = [info["name"], info["voivodeship"], "Poland"]
    compare.index.name = "year"
    st.subheader("GFR compared with its voivodeship and Poland")
    line_chart(compare.loc[trend_range[0]:trend_range[1]], "GFR")
    profile = one.set_index("year")[list(METRICS) + ["births", "women_15_49", "population"]]
    profile.index = profile.index.astype(str)
    table(profile)
    st.caption("'None' = no value for that year: the series starts later (unemployment 2011, urbanisation "
               "2010, nurseries 2014) or GUS marked it confidential (net migration 2015).")

# --- Data quality -----------------------------------------------------------
with tabs[5]:
    st.subheader("Flagged values (GUS quality flags)")
    table(data["missing"][["variable", "flag_symbol", "policy", "n", "first_year", "last_year"]], hide_index=True)
    st.caption("x = data not available / confidential (GUS). Such values are stored as missing, never as 0.")
    st.subheader("Territorial harmonisation")
    table(data["unit_map"].query("reason != 'unchanged'")[["original_name", "reason"]], hide_index=True)
    st.subheader("Coverage: share of counties with a value")
    coverage = metrics[list(METRICS)].notna().groupby(metrics["year"]).mean()
    coverage.index = coverage.index.astype(str)
    st.dataframe(coverage, use_container_width=True,
                 column_config={c: st.column_config.NumberColumn(SHORT[c], format="%.2f") for c in METRICS})
    st.subheader("Unexplained jumps in births (>30% year on year)")
    jumps = [{"county": label, "year": str(y)} for label, part in metrics.groupby("label")
             for y in detect_anomalies(part.set_index("year")["births"], set())]
    st.dataframe(pd.DataFrame(jumps, columns=["county", "year"]), hide_index=True)
    st.caption("Small counties: small-number noise, kept as published (not corrected).")
    val = data["validation"]
    latest = val[val["year"] == val["year"].max()]
    if len(latest) > 2:
        rho = latest[["gfr", "tfr"]].corr(method="spearman").iloc[0, 1]
        show(plots.plot_tfr_validation(latest, rho))

# --- About ------------------------------------------------------------------
with tabs[6]:
    st.markdown("""
**Question.** Across Poland's ~380 counties, where is fertility holding up or collapsing, and which local
conditions are *associated* with it?

**Data.** [GUS Bank Danych Lokalnych](https://bdl.stat.gov.pl/bdl/start) (API v1): live births, women by age,
population, wages, registered unemployment, nursery places, new dwellings, net migration, urbanisation;
official total fertility rate by subregion for validation. Source: Statistics Poland (GUS).
County borders: [jusuff/PolandGeoJson](https://github.com/jusuff/PolandGeoJson) (public domain).

**Main metric.** General fertility rate (GFR) = live births per 1000 women aged 15–49.

**Limitations.**
- County-level (ecological) data: associations between counties say nothing about individual decisions.
- Confounding: urbanisation, age structure and migration are intertwined; nothing here is causal.
- GFR does not adjust for the age structure within 15–49 (validated against official TFR: rank correlation ≈ 0.8).
- Series breaks: nursery data stitched from two GUS series (2014–2021, 2022–2024); unemployment from 2011.
- Territorial changes harmonised (Wałbrzych: city county until 2002 and again from 2013).
- Small counties have noisy year-to-year values.
""")
