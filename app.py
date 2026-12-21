"""Streamlit dashboard: "Where are Polish babies still born?"

Run:  streamlit run app.py
Reads only data/project.db (built by scripts/run_pipeline.py). If the file is
missing, it is downloaded from the project's GitHub repository, so the app works
straight from the code-only submission zip. No BDL API calls are made here.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import plotly.express as px
import streamlit as st

from src import config, geo, plots
from src.db import connect, ensure_database, load_metrics_named, load_national, run_query
from src.logic import detect_anomalies
from src.standardise import decompose_from_tables
from src.transform import availability_summary

st.set_page_config(page_title="Where are Polish babies still born?", page_icon="📉", layout="wide")

FIRST, LAST, BASE = config.YEARS[0], config.LAST_YEAR, config.BASE_YEAR
DECOMPOSITION_START = 2017                        # peak of births before the decline
CENSUS_BASE_START = 2020                          # first year on the 2021-census population base
MIN_COUNTIES_FOR_STATS = 15                       # below this, correlations are noise

METRICS = {  # metric column -> label shown to the user
    "gfr": "GFR – births per 1000 women aged 15–49",
    "sfr": "SFR – age-standardised fertility (Poland = 1)",
    "tfr_std": "Age-standardised TFR (children per woman)",
    "crude_birth_rate": "Crude birth rate – births per 1000 people",
    "wage_index": "Wage index (Poland = 100)",
    "unemployment": "Registered unemployment rate (%)",
    "nursery_places_per_100": "Nursery places per 100 children under 3",
    "dwellings_per_1000": "New dwellings per 1000 people",
    "net_migration": "Net migration per 1000 people",
    "urban_share": "Urban population (%)",
}
SHORT = {  # short names for headings, selectors and table columns
    "gfr": "GFR", "sfr": "SFR", "tfr_std": "TFR (age-std.)", "crude_birth_rate": "Crude birth rate",
    "wage_index": "Wage index", "unemployment": "Unemployment %", "nursery_places_per_100": "Nursery places /100",
    "dwellings_per_1000": "New dwellings /1000", "net_migration": "Net migration /1000",
    "urban_share": "Urban %", "births": "Births", "women_15_49": "Women 15–49", "population": "Population",
    "label": "County", "area_type": "Area type", "county_type": "City/land", "rebasing_effect": "Census effect (pp)",
}
EXPLANATORY = ["dwellings_per_1000", "net_migration", "unemployment", "urban_share",
               "wage_index", "nursery_places_per_100"]
FIRST_YEAR_OF = {"unemployment": 2011, "urban_share": 2010, "nursery_places_per_100": 2014, "net_migration": 2003}
AREA_ORDER = ["Metro core", "Suburban ring", "Other city", "Periphery"]
AREA_COLORS = {"Metro core": plots.BLUE, "Suburban ring": plots.ORANGE, "Other city": plots.AQUA,
               "Periphery": plots.NEUTRAL}
DEFINITIONS = """
| Term | Meaning |
|---|---|
| **GFR** | General fertility rate: live births per 1000 women aged 15–49. |
| **SFR** | Standardised fertility ratio: births ÷ births *expected* if the county's women (by 5-year age group) had Poland's age-specific rates that year. 1.10 = 10% above Poland, independent of age structure. |
| **TFR** | Total fertility rate: children per woman at that year's rates (≈2.1 keeps a population stable). Our national TFR is estimated from end-of-year numbers of women, so it runs about 0.015 above the official GUS value (2025: 1.082 vs 1.068). *Age-standardised TFR* = SFR × our national TFR. |
| **Area type** | *Metro core*: city county of a regional capital · *Suburban ring*: land county bordering a metro core · *Other city* · *Periphery*: other land counties. (In the Silesian conurbation Katowice's neighbours are mostly city counties, so they count as *Other city*.) |
| **County type** | Compares pooled SFR 2020–22 with 2023–25 (one census population base). *Faster decline*: the county's SFR (fertility relative to Poland) fell by more than 10%. Otherwise wage above/below the **median county** × SFR above/below the median county. The wage index is workplace-based (wages paid by local firms). |
| **Census effect** | Extra % change of women 15–49 in 2020, when GUS re-based population on the 2021 census (beyond the usual yearly trend). |
| **Quality grade** | A = ≤5% missing values and ≥300 births a year; B = small county or ≤20% missing; C = more missing. |
"""


# --- Data -------------------------------------------------------------------
@st.cache_data(show_spinner="Loading data…")
def load_data(db_path: str, modified: float) -> dict[str, pd.DataFrame]:
    """All tables the app needs. ``modified`` (file time) makes a rebuilt database reload."""
    conn = connect(db_path)
    try:
        return {
            "metrics": load_metrics_named(conn),
            "national": load_national(conn),
            "unit_map": pd.read_sql_query("SELECT * FROM unit_map", conn),
            "missing": run_query(conn, "missing_data_report"),
            "validation": run_query(conn, "tfr_validation"),
            "areas": run_query(conn, "area_type_trend"),
            "women_age": pd.read_sql_query("SELECT * FROM county_women_age", conn),
            "asfr": pd.read_sql_query("SELECT * FROM national_asfr", conn),
        }
    finally:
        conn.close()


@st.cache_data(show_spinner="Loading county borders…")
def _load_borders() -> dict:
    return geo.load_geojson(config.GEOJSON_URL, config.GEOJSON_CACHE)


def load_borders() -> dict | None:
    """County borders, or None if they cannot be downloaded (a failure is not cached, so it retries)."""
    try:
        return _load_borders()
    except Exception:  # noqa: BLE001 - no network: the map tab shows a warning instead of failing
        return None


def pooled(df: pd.DataFrame, rate: str = "gfr") -> float:
    """Rate of a group of counties: total births / total denominator (never a mean of rates)."""
    denominator, scale = ("women_15_49", 1000.0) if rate == "gfr" else ("expected_births", 1.0)
    valid = df.dropna(subset=["births", denominator])
    total = valid[denominator].sum()
    return float(valid["births"].sum() / total * scale) if total else float("nan")


def show(fig) -> None:
    """Render a Matplotlib figure and free its memory."""
    st.pyplot(fig, clear_figure=True)
    plt.close(fig)


def line_chart(wide: pd.DataFrame, y_title: str, colors: dict | None = None) -> None:
    """Interactive line chart (years on x, one line per column), years shown as whole numbers."""
    x = wide.index.name or "index"
    long = wide.reset_index().melt(id_vars=x, var_name="series", value_name="value")
    fig = px.line(long, x=x, y="value", color="series", markers=True, color_discrete_map=colors or {},
                  color_discrete_sequence=[plots.BLUE, plots.ORANGE, plots.AQUA, plots.NEUTRAL])
    fig.update_layout(height=380, xaxis_title="Year", yaxis_title=y_title, legend_title_text="",
                      margin={"l": 10, "r": 10, "t": 10, "b": 10}, font={"size": 14})
    fig.update_xaxes(tickformat="d", dtick=2 if len(wide) > 8 else 1,
                     range=[wide.index.min() - 0.3, wide.index.max() + 0.3])
    st.plotly_chart(fig, width="stretch")


def table(df: pd.DataFrame, **kwargs) -> None:
    """Dataframe with readable column names; counts as whole numbers, rates with decimals."""
    counts = {"births", "women_15_49", "population", "n", "first_year", "last_year", "year", "n_counties"}
    columns = {}
    for c in df.columns:
        title = SHORT.get(c, c.replace("_", " ").capitalize())
        if c in counts:
            columns[c] = st.column_config.NumberColumn(title, format="%d")
        elif pd.api.types.is_numeric_dtype(df[c]):
            columns[c] = st.column_config.NumberColumn(title, format="%.2f" if c in ("sfr", "tfr_std") else "%.1f")
        else:
            columns[c] = st.column_config.TextColumn(title, width="large" if c in ("label", "county", "Group") else None)
    st.dataframe(df, column_config=columns, width="stretch", **kwargs)


try:
    db_path = ensure_database(config.DB_PATH, config.DB_DOWNLOAD_URL)
    data = load_data(str(db_path), db_path.stat().st_mtime)
except Exception as exc:  # noqa: BLE001 - shown to the user instead of a traceback
    st.error(f"Database not available: {exc}")
    st.stop()

metrics, national = data["metrics"], data["national"]
years = sorted(national["year"].unique())          # only years where every county has data
metrics = metrics[metrics["year"].isin(years)]
nat = national.set_index("year")
LAST = int(years[-1])                              # the data decide, not the settings
START = DECOMPOSITION_START if DECOMPOSITION_START in years else int(years[0])
BASE = BASE if BASE in years else int(years[0])

# --- Sidebar filters --------------------------------------------------------
st.sidebar.header("Filters")
year = st.sidebar.slider("Year", min_value=int(years[0]), max_value=int(years[-1]), value=int(years[-1]),
                         key="year")
trend_range = st.sidebar.slider("Trend period", min_value=int(years[0]), max_value=int(years[-1]),
                                value=(int(years[0]), int(years[-1])), key="trend_range",
                                help="Used by the Trends tab and the county profile. At least 3 years.")
voivs = st.sidebar.multiselect("Voivodeships (empty = all)",
                               sorted(metrics["voivodeship"].unique(), key=plots.polish_sort_key),
                               key="voivodeships")
areas = st.sidebar.multiselect("Area type (empty = all)", AREA_ORDER, key="area_type",
                               help="Metro core = regional capital city; Suburban ring = land county "
                                    "bordering one; Other city; Periphery = other land counties.")
county_types = st.sidebar.multiselect("City or land county (empty = all)", ["city", "land"], key="county_type")
typologies = st.sidebar.multiselect("County type (empty = all)", sorted(metrics["type"].dropna().unique()),
                                    key="typology",
                                    help="Compares age-standardised fertility 2020–22 with 2023–25. "
                                         "See 'About & definitions'.")
metric = st.sidebar.selectbox("Map and ranking measure", list(METRICS), format_func=SHORT.get, key="metric",
                              help="Changes the Map tab and the Highest/Lowest tables.")
st.sidebar.caption("Data: GUS Bank Danych Lokalnych (Statistics Poland). Open filters on a phone with ›› "
                   "at the top left.")

filtered = metrics
if voivs:
    filtered = filtered[filtered["voivodeship"].isin(voivs)]
if areas:
    filtered = filtered[filtered["area_type"].isin(areas)]
if county_types:
    filtered = filtered[filtered["county_type"].isin(county_types)]
if typologies:
    filtered = filtered[filtered["type"].isin(typologies)]

st.title("Where are Polish babies still born?")
active = [f"{len(voivs)} voivodeship(s)" if voivs else "", ", ".join(areas), ", ".join(county_types),
          ", ".join(typologies)]
active_text = " · ".join(a for a in active if a) or "all 379 counties"
st.caption(f"Fertility and local conditions across Poland's counties, {FIRST}–{LAST}. "
           f"Showing: {active_text}. All relationships are associations, not causal effects.")

if filtered.empty:
    st.info("No counties match the filters. Remove a filter in the sidebar.")
    st.stop()

in_year = filtered[filtered["year"] == year]
in_range = filtered[filtered["year"].between(*trend_range)]
n_counties = in_year["county_id"].nunique()

tabs = st.tabs(["Overview", "Map", "Trends", "Why births fell", "Relationships", "County profile",
                "Data quality", "About & definitions"])

# --- Overview ---------------------------------------------------------------
with tabs[0]:
    peak, last = nat.loc[START], nat.loc[LAST]
    by_area = data["areas"].set_index(["area_type", "year"])["births"]
    base = CENSUS_BASE_START if CENSUS_BASE_START in years else START
    area_change = {}
    for area in AREA_ORDER:
        if (area, base) in by_area.index and (area, LAST) in by_area.index:
            area_change[area] = (by_area[(area, LAST)] / by_area[(area, base)] - 1) * 100
    official = f" (GUS: {last['official_tfr']:.3f})" if pd.notna(last.get("official_tfr")) else ""
    text = (f"**Key findings.** Births in Poland fell by **{(1 - last['births'] / peak['births']) * 100:.0f}%** "
            f"between {START} and {LAST} ({peak['births']:,.0f} → {last['births']:,.0f}); the total fertility rate "
            f"fell from **{peak['tfr']:.2f} to {last['tfr']:.2f}** children per woman{official}. About half of the "
            "fall in births is lower fertility, the rest is fewer and older women (tab *Why births fell*).")
    if len(area_change) >= 2:
        plural = {"Metro core": "metro cores", "Suburban ring": "suburban rings of the regional capitals",
                  "Other city": "other cities", "Periphery": "periphery"}
        best, worst = max(area_change, key=area_change.get), min(area_change, key=area_change.get)
        text += (f" Since {base}, births held up best in the **{plural[best]}** (**{area_change[best]:+.0f}%**) "
                 f"and fell most in the **{plural[worst]}** (**{area_change[worst]:+.0f}%**).")
    st.info(text)
    compare_year = BASE if year != BASE else LAST          # for the distribution chart
    kpi_base = START if year != START else LAST           # KPIs compare with the 2017 peak
    c1, c2, c3, c4 = st.columns(4)
    official_now = nat.loc[year].get("official_tfr")
    c1.metric(f"Poland TFR {year}", f"{nat.loc[year, 'tfr']:.2f}",
              f"{nat.loc[year, 'tfr'] - nat.loc[kpi_base, 'tfr']:+.2f} children vs {kpi_base}",
              help="Total fertility rate: children per woman (2.1 = replacement). Our estimate from GUS births by "
                   "age of mother" + (f"; official GUS value {official_now:.3f}." if pd.notna(official_now) else "."))
    c2.metric(f"Poland births {year}", f"{nat.loc[year, 'births']:,.0f}",
              f"{(nat.loc[year, 'births'] / nat.loc[kpi_base, 'births'] - 1) * 100:+.1f}% vs {kpi_base}")
    c3.metric("Counties in filter", f"{n_counties}")
    c4.metric(f"Selected counties {year}", f"GFR {pooled(in_year):.1f} · SFR {pooled(in_year, 'sfr'):.2f}",
              help="GFR: births per 1000 women 15–49. SFR: age-standardised fertility, Poland = 1.")

    ranked = in_year.dropna(subset=[metric]).sort_values(metric, ascending=False)
    if ranked.empty:
        start = FIRST_YEAR_OF.get(metric, FIRST)
        st.info(f"No county data for {SHORT[metric]} in {year}: this series is available from {start}.")
    else:
        cols = ["label", metric, "area_type"]
        if len(ranked) <= 20:
            st.subheader(f"{SHORT[metric]} by county, {year}")
            table(ranked[cols], hide_index=True)
        else:
            left, right = st.columns(2)
            with left:
                st.subheader(f"Highest {SHORT[metric]}, {year}")
                table(ranked[cols].head(10), hide_index=True)
            with right:
                st.subheader(f"Lowest {SHORT[metric]}, {year}")
                table(ranked[cols].tail(10).iloc[::-1], hide_index=True)
    st.caption(METRICS[metric])

    if n_counties >= MIN_COUNTIES_FOR_STATS:
        early, late = sorted((compare_year, year))
        chart, note = st.columns([3, 2])
        with chart:
            show(plots.plot_gfr_distribution(filtered, years=(early, late)))
        g0 = filtered.loc[filtered["year"] == early, "gfr"].median()
        later = filtered.loc[filtered["year"] == late, "gfr"]
        note.markdown(f"**How to read it.** Distribution of county GFR in {early} and {late} (density). "
                      f"The {early} county median was **{g0:.1f}**; in {late}, **{(later >= g0).mean() * 100:.0f}%** "
                      "of the selected counties reach it. GFR does not adjust for the ageing of women within "
                      "15–49 (see SFR).")

# --- Map --------------------------------------------------------------------
with tabs[1]:
    borders = load_borders()
    if borders is None:
        st.warning("County borders could not be downloaded, so the map is unavailable offline.")
    else:
        values = geo.values_by_teryt(in_year[["county_id", metric]].rename(columns={metric: "value"}),
                                     data["unit_map"])
        all_year = metrics.loc[metrics["year"] == year, metric]
        county_labels = metrics.drop_duplicates("county_id")[["county_id", "label"]].rename(columns={"label": "value"})
        names = dict(geo.values_by_teryt(county_labels, data["unit_map"]).values)
        fig = geo.choropleth_figure(borders, values, SHORT[metric], value_range=(all_year.min(), all_year.max()),
                                    given_names=names, diverging=metric == "net_migration",
                                    value_format=".2f" if metric in ("sfr", "tfr_std") else ".1f")
        if fig is None:
            start = FIRST_YEAR_OF.get(metric, FIRST)
            st.info(f"No county data for {SHORT[metric]} in {year}: this series is available from {start}.")
        else:
            st.plotly_chart(fig, width="stretch")
            n_values = len(fig.data[1].locations)
            st.caption(f"{METRICS[metric]}, {year}. The colour scale covers all Polish counties that year, so "
                       f"colours are comparable between filters. Grey = not in the filter or no data "
                       f"({len(borders['features']) - n_values} of {len(borders['features'])} map areas). "
                       "Borders: jusuff/PolandGeoJson (public domain).")

# --- Trends -----------------------------------------------------------------
with tabs[2]:
    if trend_range[1] - trend_range[0] < 2:
        st.info("Choose a trend period of at least 3 years in the sidebar.")
    else:
        period = national[national["year"].between(*trend_range)]
        show(plots.plot_national_trend(period, list(config.CENSUS_REBASING_YEARS), "census rebasing",
                                       config.POLICY_EVENTS, rate_col="tfr",
                                       rate_label="TFR (children per woman)"))
        st.caption("Orange dotted lines: timing markers only (500+ child benefit 2016, extended 2019; COVID-19; "
                   "800+ 2024). The chart cannot show whether any of them changed fertility.")
        area = data["areas"][data["areas"]["year"].between(*trend_range)]
        st.subheader("Births by area type (start of period = 100)")
        births_index = area.pivot(index="year", columns="area_type", values="births")
        births_index = births_index[[a for a in AREA_ORDER if a in births_index.columns]]
        births_index = births_index / births_index.iloc[0] * 100
        line_chart(births_index, "Births (index)", AREA_COLORS)
        by_voiv = (in_range.dropna(subset=["births", "women_15_49"])
                   .groupby(["voivodeship", "year"])[["births", "women_15_49"]].sum().reset_index())
        by_voiv["gfr"] = by_voiv["births"] / by_voiv["women_15_49"] * 1000
        show(plots.plot_voiv_small_multiples(by_voiv, national))

# --- Why births fell --------------------------------------------------------
with tabs[3]:
    periods = {f"{CENSUS_BASE_START}–{LAST} (one census population base; best for comparing areas)": CENSUS_BASE_START,
               f"{START}–{LAST} (since the 2017 peak; crosses the 2020 census rebasing)": START}
    period_start = periods[st.radio("Period", list(periods), key="decomposition_period")]
    selected = set(filtered["county_id"])
    if len(selected) < MIN_COUNTIES_FOR_STATS:
        st.warning(f"Only {len(selected)} {'county' if len(selected) == 1 else 'counties'} selected: too few for a stable decomposition. "
                   f"Widen the filters (at least {MIN_COUNTIES_FOR_STATS}).")
    else:
        groups = metrics.drop_duplicates("county_id").set_index("county_id")["area_type"]
        births = metrics[["county_id", "year", "births"]]
        overall = decompose_from_tables(data["women_age"], data["asfr"], births, groups, period_start, LAST)
        parts = overall[overall["group"] == "Poland"]
        if len(selected) < metrics["county_id"].nunique():
            chosen = decompose_from_tables(data["women_age"][data["women_age"]["county_id"].isin(selected)],
                                           data["asfr"], births[births["county_id"].isin(selected)],
                                           groups, period_start, LAST)
            chosen["group"] = chosen["group"].replace({"Poland": "Selected counties"})
            parts = pd.concat([parts, chosen])
        else:
            parts = overall
        order = ["Poland", "Selected counties"] + AREA_ORDER
        parts = parts.assign(rank=parts["group"].map(order.index)).sort_values("rank").drop(columns="rank")
        show(plots.plot_births_decomposition(parts, period_start, LAST))
        st.markdown(
            "**How to read it.** Births = women 15–49 × (expected births per woman, given their ages) × "
            "(actual ÷ expected births). Each bar splits the change in births into these three parts (shares of "
            f"the log change, summing to 100%); expected births in both years use the national rates of {period_start}. "
            "A part to the **left of 0** worked *against* the fall (e.g. a county that gained women). The "
            "*older age structure* part is mainly the 1980s baby-boom generation moving from its 30s into its 40s.")
        shown = parts.astype({"births_start": int, "births_end": int}).rename(columns={
            "group": "Group", "births_start": f"Births {period_start}", "births_end": f"Births {LAST}",
            "births_change_pct": "Change %", "share_women": "Fewer women (share %)",
            "share_age_structure": "Older ages (share %)", "share_fertility": "Lower fertility (share %)"})
        table(shown, hide_index=True)

# --- Relationships ----------------------------------------------------------
with tabs[4]:
    x = st.selectbox("Explanatory variable", EXPLANATORY, format_func=SHORT.get, key="x_var")
    usable = in_year.dropna(subset=[x, "gfr"])
    if usable.empty:
        st.info(f"No data for {SHORT[x]} in {year}: this series is available from {FIRST_YEAR_OF.get(x, FIRST)}.")
    elif len(usable) < MIN_COUNTIES_FOR_STATS:
        st.warning(f"Only {len(usable)} {'county' if len(usable) == 1 else 'counties'} selected: too few for a meaningful correlation. "
                   f"Widen the filters (at least {MIN_COUNTIES_FOR_STATS}).")
    else:
        show(plots.plot_wage_vs_gfr(filtered, year, x=x))
        show(plots.plot_correlation_heatmap(filtered, year))
        st.caption("Each county counts once (Sopot as much as Warsaw). Correlation is not causation: e.g. "
                   "nursery places correlate negatively with GFR only because they are concentrated in cities "
                   "(the association disappears once urbanisation is controlled for).")

# --- County profile ---------------------------------------------------------
with tabs[5]:
    labels = sorted(filtered["label"].unique(), key=plots.polish_sort_key)
    top = in_year.sort_values("sfr", ascending=False)["label"]
    default = labels.index(top.iloc[0]) if len(top) and top.iloc[0] in labels else 0
    county = st.selectbox("County", labels, index=default, key="profile_county",
                          help="Starts with the selected county with the highest age-standardised fertility.")
    one = metrics[metrics["label"] == county].sort_values("year")
    info = one.iloc[-1]
    st.markdown(
        f"**{info['area_type']}** in **{info['voivodeship']}** · county type (2020–22 vs 2023–25): "
        f"**{info['type'] if pd.notna(info['type']) else '–'}** · data quality **{info['quality_grade']}** · "
        f"census effect 2020: **{info['rebasing_effect']:+.1f} pp**")
    voiv_all = metrics[metrics["voivodeship"] == info["voivodeship"]]
    compare = pd.DataFrame({
        info["name"]: one.set_index("year")["sfr"],
        info["voivodeship"]: voiv_all.groupby("year").apply(pooled, "sfr", include_groups=False),
    })
    compare["Poland"] = 1.0
    compare.index.name = "year"
    st.subheader("Age-standardised fertility (SFR, Poland = 1)")
    line_chart(compare.loc[trend_range[0]:trend_range[1]], "SFR",
               {info["name"]: plots.BLUE, info["voivodeship"]: plots.ORANGE, "Poland": plots.NEUTRAL})
    profile = one.set_index("year")[["births", "gfr", "sfr", "tfr_std", "wage_index", "unemployment",
                                     "dwellings_per_1000", "net_migration", "urban_share",
                                     "nursery_places_per_100", "women_15_49"]]
    profile.index = profile.index.astype(str)
    counts = {"births", "women_15_49"}
    shown = pd.DataFrame({SHORT[c]: [("–" if pd.isna(v) else f"{v:,.0f}" if c in counts else f"{v:.2f}")
                                     for v in profile[c]] for c in profile.columns}, index=profile.index)
    st.dataframe(shown, width="stretch")
    st.caption("– = no value: the series starts later (unemployment 2011, urbanisation 2010, nurseries 2014) "
               "or GUS marked it confidential (net migration 2015).")

# --- Data quality -----------------------------------------------------------
with tabs[6]:
    st.subheader("Does our measure rank regions like the official fertility rate?")
    rho = (data["validation"].groupby("year")
           .apply(lambda g: pd.Series({"GFR": g[["gfr", "tfr"]].corr(method="spearman").iloc[0, 1],
                                       "Age-standardised (SFR)": g[["sfr", "tfr"]].corr(method="spearman").iloc[0, 1]}),
                  include_groups=False))
    line_chart(rho, "Spearman ρ vs official TFR (73 subregions)")
    st.caption("GFR agrees less and less with the official TFR as age structures diverge (lowest 0.75 in 2021); "
               "the age-standardised ratio stays between 0.96 and 0.995 in every year.")
    st.subheader("Census rebasing 2020: extra change of women 15–49 (percentage points)")
    effect = metrics[metrics["year"] == LAST].drop_duplicates("county_id").sort_values("rebasing_effect")
    left, right = st.columns(2)
    with left:
        st.markdown("**Census removed residents (most negative)**")
        table(effect[["label", "rebasing_effect"]].head(8), hide_index=True)
    with right:
        st.markdown("**Census added residents (most positive)**")
        table(effect[["label", "rebasing_effect"]].tail(8).iloc[::-1], hide_index=True)
    st.caption("Positive = the census found more residents (big cities, students); negative = fewer "
               "(emigration). Changes that cross 2020 compare different population bases, so county types "
               "use 2020–22 vs 2023–25 only.")
    st.subheader("Flagged values (GUS quality flags)")
    flagged = data["missing"][["variable", "flag_symbol", "policy", "n", "first_year", "last_year"]].copy()
    flagged["variable"] = flagged["variable"].map(lambda v: SHORT.get(v, v))
    flagged["policy"] = flagged["policy"].str.replace("_", " ")
    table(flagged, hide_index=True)
    st.caption("x = data not available / confidential (GUS). Such values are stored as missing, never as 0.")
    st.subheader("Territorial changes")
    table(data["unit_map"].query("reason != 'unchanged'")[["original_name", "reason"]], hide_index=True)
    known = {int(y) for y in data["unit_map"]["change_year"].dropna()}
    jumps, transfers = [], []
    for label, part in metrics.groupby("label"):
        by_year = part.set_index("year")
        jumps += [{"County": label, "Year": str(y)} for y in detect_anomalies(by_year["births"], known)]
        transfers += [{"County": label, "Year": str(y)} for y in detect_anomalies(
            by_year["women_15_49"], known | set(config.CENSUS_REBASING_YEARS),
            threshold_pct=config.TYPOLOGY["boundary_jump_pct"])]
    left, right = st.columns(2)
    with left:
        st.markdown("**Unexplained jumps in births (>30%)**")
        st.dataframe(pd.DataFrame(jumps, columns=["County", "Year"]), hide_index=True)
        st.caption("Small counties: small-number noise, kept as published.")
    with right:
        st.markdown("**Possible municipality transfers (women 15–49 jump >10%)**")
        st.dataframe(pd.DataFrame(transfers, columns=["County", "Year"]), hide_index=True)
        st.caption("Part of a county moved to its neighbour (e.g. Zielona Góra 2015).")
    st.subheader("Data availability")
    sources = ["births", "women_15_49", "population", "wage_index", "unemployment", "nursery_places_per_100",
               "dwellings_per_1000", "net_migration", "urban_share"]
    availability = availability_summary(metrics, sources)
    reasons = (data["missing"].groupby("variable")
               .apply(lambda g: "; ".join(f"{p.replace('_', ' ')} ({n})" for p, n in zip(g["policy"], g["n"])),
                      include_groups=False))
    availability["flagged by GUS"] = availability["variable"].map(reasons).fillna("–")
    availability["variable"] = availability["variable"].map(lambda v: SHORT.get(v, v))
    table(availability, hide_index=True)
    st.caption("Years before a series starts are simply not published at county level. GFR, SFR and the crude "
               "birth rate are computed from births and population, so they have no gaps of their own. Gaps count "
               "the 379 analysis counties; GUS flags count the 380 units it publishes (Wałbrzych city separately).")

# --- About ------------------------------------------------------------------
with tabs[7]:
    st.markdown(f"""
**Question.** Across Poland's 379 counties, where is fertility holding up or collapsing, and which local
conditions are *associated* with it ({FIRST}–{LAST})?

**Data.** [GUS Bank Danych Lokalnych](https://bdl.stat.gov.pl/bdl/start) (Statistics Poland), API v1: live births,
women by age, population, births by single age of mother (national), wages, registered unemployment, nursery
places, new dwellings, net migration, urbanisation; official TFR by subregion for validation.
County borders: [jusuff/PolandGeoJson](https://github.com/jusuff/PolandGeoJson) (public domain).
Code: [github.com/samiribrh/poland-county-fertility](https://github.com/samiribrh/poland-county-fertility).
Individual project, *Python and SQL: intro*, University of Warsaw, 2026/27 — Samir Ibrahimov.
""")
    st.markdown(DEFINITIONS)
    st.markdown("""
**Limitations.**
- County-level (ecological) data: associations between counties say nothing about individual decisions.
- Confounding: urbanisation, age structure and migration are intertwined; nothing here is causal.
- Census rebasing (2010, 2020) changes population denominators by −9% to +14% in single counties; area and
  city/land comparisons of change therefore use 2020 onward. Between censuses, fast-growing counties' registered
  population lags behind real arrivals, which can overstate their SFR.
- Territorial changes: Wałbrzych (whole-county splits) harmonised; municipality transfers only flagged.
- Series breaks: nursery data stitched from two GUS series (2014–2021, 2022–2025); unemployment from 2011.
- Small counties have noisy year-to-year values.
""")
