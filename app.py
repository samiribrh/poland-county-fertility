"""Streamlit dashboard: "Where are Polish babies still born?"

Run:  streamlit run app.py
Reads only data/project.db (built by scripts/run_pipeline.py). If the file is
missing, it is downloaded from the project's GitHub repository, so the app works
straight from the code-only submission zip. No BDL API calls are made here.

Fertility is shown as the age-standardised ratio (SFR, Poland = 1) by default: the
crude GFR stops ranking regions like the official TFR once age structures diverge
(see the Data quality tab).
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import config, geo, plots
from src.db import connect, ensure_database, load_metrics_named, load_national, run_query
from src.logic import detect_anomalies
from src.metrics import association_table
from src.standardise import decompose_from_tables
from src.transform import availability_summary

st.set_page_config(page_title="Where are Polish babies still born?", page_icon="📉", layout="wide")

PEAK = 2017                                       # peak of fertility (TFR) before the decline
CENSUS_BASE = 2020                                # first year on the 2021-census population base
MIN_COUNTIES = 15                                 # below this, statistics are noise

MEASURES = {  # column -> (short name, full name)
    "sfr": ("SFR", "Age-standardised fertility (SFR, Poland = 1)"),
    "tfr_std": ("TFR (age-std.)", "Age-standardised TFR (children per woman)"),
    "gfr": ("GFR", "GFR: births per 1000 women aged 15–49 (crude)"),
}
VARIABLES = {  # explanatory variables -> full name
    "dwellings_per_1000": "New dwellings per 1000 people",
    "net_migration": "Net migration per 1000 people",
    "unemployment": "Registered unemployment (%)",
    "wage_index": "Average wage (Poland = 100)",
    "nursery_places_per_100": "Nursery places per 100 children under 3",
    "urban_share": "Urban population (%)",
}
FIRST_YEAR_OF = {"unemployment": 2011, "urban_share": 2010, "nursery_places_per_100": 2014, "net_migration": 2003}
AREAS = plots.AREA_ORDER
DEFINITIONS = """
| Term | Meaning |
|---|---|
| **SFR** (age-standardised fertility) | Births ÷ births *expected* if the county's women, by 5-year age group, had Poland's birth rates that year. 1.10 = 10% more births than Poland's rates would give, whatever the age structure. |
| **TFR** | Total fertility rate: children per woman at the year's rates (2.1 = replacement level, keeps a population stable in the long run without migration). Official values from GUS; our own estimate from births by age of mother differs by −0.01 to +0.03. *Age-standardised TFR* of a county = SFR × Poland's TFR. |
| **GFR** | General fertility rate: births per 1000 women aged 15–49. Simple, but depends on the women's ages within 15–49. |
| **Area type** | *Metro core*: city county of one of the 18 regional capitals (plus Gdynia and Sopot). *Suburban ring*: land county bordering a metro core. *Other city*. *Periphery*: other land counties. (Katowice's neighbours are mostly city counties, so they count as *Other city*.) |
| **Wage × fertility group** | Compares pooled SFR 2020–22 with 2023–25. *Faster decline*: the county's SFR fell by more than 10%. Otherwise: wage above/below the median county × SFR above/below the median county. Wages are those paid by local employers. |
| **Census effect** | Extra % change of women 15–49 in 2020, when GUS re-based population on the 2021 census, beyond the usual yearly trend. |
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


@st.cache_data(show_spinner="Decomposing births…")
def decomposition_for(county_ids: tuple[str, ...], start: int, end: int, db_modified: float) -> pd.DataFrame:
    """Births decomposition for a selection of counties (cached per selection and period)."""
    selected = set(county_ids)
    women = data["women_age"][data["women_age"]["county_id"].isin(selected)]
    births = metrics.loc[metrics["county_id"].isin(selected), ["county_id", "year", "births"]]
    groups = metrics.drop_duplicates("county_id").set_index("county_id")["area_type"]
    return decompose_from_tables(women, data["asfr"], births, groups, start, end)


def short_name(name: str) -> str:
    """'City with powiat status Capital City Warszawa' → 'Warszawa (city)'; 'Powiat kartuski' → 'kartuski'."""
    if name.startswith("City with powiat status "):
        return name.removeprefix("City with powiat status ").removeprefix("Capital City ") + " (city)"
    return name.removeprefix("Powiat ")


def pooled(df: pd.DataFrame, rate: str = "sfr") -> float:
    """Rate of a group of counties: total births / total denominator (never a mean of rates)."""
    denominator, scale = ("women_15_49", 1000.0) if rate == "gfr" else ("expected_births", 1.0)
    valid = df.dropna(subset=["births", denominator])
    total = valid[denominator].sum()
    return float(valid["births"].sum() / total * scale) if total else float("nan")


def area_totals(df: pd.DataFrame) -> pd.DataFrame:
    """Births and pooled SFR by area type and year for the given counties."""
    sums = df.groupby(["area_type", "year"])[["births", "expected_births"]].sum().reset_index()
    sums["sfr"] = sums["births"] / sums["expected_births"]
    return sums


def show(fig) -> None:
    """Render a Matplotlib figure and free its memory."""
    st.pyplot(fig, clear_figure=True)
    plt.close(fig)


def table(df: pd.DataFrame, formats: dict[str, str] | None = None, **kwargs) -> None:
    """Dataframe with given number formats; long text columns get room."""
    formats = formats or {}
    columns = {}
    for c in df.columns:
        if c in formats:
            columns[c] = st.column_config.NumberColumn(c, format=formats[c])
        elif not pd.api.types.is_numeric_dtype(df[c]):
            columns[c] = st.column_config.TextColumn(c, width="large" if c in ("County", "Group") else "medium")
    st.dataframe(df, column_config=columns, width="stretch", **kwargs)


try:
    db_path = ensure_database(config.DB_PATH, config.DB_DOWNLOAD_URL)
    db_modified = db_path.stat().st_mtime
    data = load_data(str(db_path), db_modified)
except Exception as exc:  # noqa: BLE001 - shown to the user instead of a traceback
    st.error(f"Database not available: {exc}")
    st.stop()

metrics, national = data["metrics"], data["national"]
years = sorted(national["year"].unique())          # only years where every county has data
metrics = metrics[metrics["year"].isin(years)].copy()
metrics["county"] = [f"{short_name(n)[:-1]}, {v})" if short_name(n).endswith(" (city)") else f"{short_name(n)} ({v})"
                      for n, v in zip(metrics["name"], metrics["voivodeship"])]
nat = national.set_index("year")
LAST = int(years[-1])
START = PEAK if PEAK in years else int(years[0])
BASE = CENSUS_BASE if CENSUS_BASE in years else START
official = nat["official_tfr"].fillna(nat["tfr"]) if "official_tfr" in nat else nat["tfr"]

# --- Sidebar ------------------------------------------------------------------
st.sidebar.header("Filters")
year = st.sidebar.slider("Year", min_value=int(years[0]), max_value=LAST, value=LAST, key="year",
                         help="2010 and 2020: population re-based on census results (small breaks).")
voivs = st.sidebar.multiselect("Voivodeships (empty = all)",
                               sorted(metrics["voivodeship"].unique(), key=plots.polish_sort_key), key="voivodeships")
areas = st.sidebar.multiselect("Area type (empty = all)", AREAS, key="area_type",
                               help="Metro core = regional capital city; Suburban ring = land county bordering one; "
                                    "Other city; Periphery = other land counties.")
county_types = st.sidebar.multiselect("City or land county (empty = all)", ["city", "land"], key="county_type")
groups_filter = st.sidebar.multiselect("Wage × fertility group (empty = all)",
                                       sorted(metrics["type"].dropna().unique()), key="typology",
                                       help="Based on 2020–22 vs 2023–25; see About & definitions.")
measure = st.sidebar.radio("Fertility measure", list(MEASURES), format_func=lambda m: MEASURES[m][1], key="metric",
                           help="SFR removes differences in the ages of women. GFR is the crude measure.")
st.sidebar.caption("Data: GUS Bank Danych Lokalnych (Statistics Poland). On a phone, open the filters with ›› "
                   "at the top left.")

filtered = metrics
if voivs:
    filtered = filtered[filtered["voivodeship"].isin(voivs)]
if areas:
    filtered = filtered[filtered["area_type"].isin(areas)]
if county_types:
    filtered = filtered[filtered["county_type"].isin(county_types)]
if groups_filter:
    filtered = filtered[filtered["type"].isin(groups_filter)]
is_filtered = bool(voivs or areas or county_types or groups_filter)
selection = (" · ".join(x for x in [", ".join(voivs), ", ".join(areas), ", ".join(county_types),
                                    ", ".join(groups_filter)] if x) if is_filtered else "all 379 counties")

st.title("Where are Polish babies still born?")
st.caption(f"Fertility across Poland's counties, {years[0]}–{LAST}. Showing: {selection}. "
           "All relationships are associations, not causal effects.")

if filtered.empty:
    st.info("No counties match the filters. Remove a filter in the sidebar.")
    st.stop()

in_year = filtered[filtered["year"] == year]
n_counties = filtered["county_id"].nunique()
short, full = MEASURES[measure]

tabs = st.tabs(["Overview", "Map", "Trends", "Why births fell", "What goes with fertility", "County profile",
                "Data quality", "About & definitions"])

# --- Overview -----------------------------------------------------------------
with tabs[0]:
    all_areas = area_totals(metrics)
    by_area = all_areas.set_index(["area_type", "year"])
    metro = ["Metro core", "Suburban ring"]
    share_first = by_area.loc[(metro, years[0]), "births"].sum() / nat.loc[years[0], "births"] * 100
    share_last = by_area.loc[(metro, LAST), "births"].sum() / nat.loc[LAST, "births"] * 100
    change_since_base = {a: (by_area.loc[(a, LAST), "births"] / by_area.loc[(a, BASE), "births"] - 1) * 100
                         for a in AREAS if (a, LAST) in by_area.index and (a, BASE) in by_area.index}
    pooled_voiv = (metrics[metrics["year"] == LAST].groupby("voivodeship")[["births", "expected_births"]].sum()
                   .pipe(lambda d: d["births"] / d["expected_births"]).sort_values())
    poland_split = decomposition_for(tuple(sorted(metrics["county_id"].unique())), START, LAST, db_modified)
    split = poland_split[poland_split["group"] == "Poland"].iloc[0]
    findings = (
        f"**Key findings.** **Since the {START} peak, births in Poland fell by "
        f"{(1 - nat.loc[LAST, 'births'] / nat.loc[START, 'births']) * 100:.0f}%** "
        f"({nat.loc[START, 'births']:,.0f} → {nat.loc[LAST, 'births']:,.0f}) and the total fertility rate fell from "
        f"{official[START]:.2f} to **{official[LAST]:.2f}** children per woman (GUS). "
        f"{split['share_fertility']:.0f}% of the fall is lower fertility at each age; "
        f"{split['share_women'] + split['share_age_structure']:.0f}% is fewer and older women.  \n"
        f"**Where:** fertility is highest in {', '.join(pooled_voiv.index[-3:][::-1])} and lowest in "
        f"{', '.join(pooled_voiv.index[:3])} (map). Births are concentrating in the metropolitan areas: metro cores "
        f"and suburban rings had **{share_first:.0f}% of Poland's births in {years[0]} and {share_last:.0f}% in "
        f"{LAST}**.")
    if len(change_since_base) == len(AREAS):
        findings += (f" Since {BASE}, births fell {abs(change_since_base['Suburban ring']):.0f}% in the suburban rings "
                     f"and {abs(change_since_base['Metro core']):.0f}% in the metro cores, against "
                     f"{abs(change_since_base['Periphery']):.0f}% in the periphery and "
                     f"{abs(change_since_base['Other city']):.0f}% in other cities — and fertility fell in every "
                     "area type.")
    st.info(findings)
    c1, c2, c3 = st.columns(3)
    kpi_base = START if year != START else LAST
    c1.metric(f"Total fertility rate {year} (GUS)", f"{official[year]:.2f}",
              f"{official[year] - official[kpi_base]:+.2f} children vs {kpi_base}",
              help="Children per woman; 2.1 = replacement level.")
    c2.metric(f"Births in Poland {year}", f"{nat.loc[year, 'births']:,.0f}",
              f"{(nat.loc[year, 'births'] / nat.loc[kpi_base, 'births'] - 1) * 100:+.1f}% vs {kpi_base}")
    if is_filtered:
        sel_now, sel_base = filtered[filtered["year"] == LAST], filtered[filtered["year"] == BASE]
        c3.metric(f"Selection: births {BASE}→{LAST}",
                  f"{(sel_now['births'].sum() / sel_base['births'].sum() - 1) * 100:+.0f}%",
                  f"SFR {pooled(sel_now):.2f} vs Poland 1.00", delta_color="off",
                  help=f"{n_counties} counties. SFR above 1: more births than Poland's age-specific rates give.")
    else:
        c3.metric(f"Births {BASE}→{LAST}", f"{(nat.loc[LAST, 'births'] / nat.loc[BASE, 'births'] - 1) * 100:+.0f}%",
                  help="Change on one census population base.")

    ranked = in_year.dropna(subset=[measure]).sort_values(measure, ascending=False)
    base_rates = filtered[filtered["year"] == BASE].set_index("county_id")[measure]
    ranked = ranked.assign(change=(ranked[measure] / ranked["county_id"].map(base_rates) - 1) * 100)
    change_col = f"Change since {BASE} %"
    cols = {"county": "County", measure: short, "change": change_col, "births": "Births", "area_type": "Area type"}
    shown = ranked[list(cols)].rename(columns=cols)
    if ranked["area_type"].nunique() == 1:
        shown = shown.drop(columns="Area type")
    formats = {short: "%.2f" if measure != "gfr" else "%.1f", change_col: "%+.0f", "Births": "%d"}
    n_show = 5 if len(ranked) > 10 else len(ranked)
    left, right = st.columns(2)
    with left:
        st.subheader(f"Highest {short}, {year}" if len(ranked) > 10 else f"{short} by county, {year}")
        table(shown.head(n_show), formats, hide_index=True)
    if len(ranked) > 10:
        with right:
            st.subheader(f"Lowest {short}, {year}")
            table(shown.tail(n_show).iloc[::-1], formats, hide_index=True)
        top_voiv = ranked.head(10)["voivodeship"].value_counts()
        bottom_voiv = ranked.tail(10)["voivodeship"].value_counts()
        st.caption(f"Among the top 10: {top_voiv.index[0]} {top_voiv.iloc[0]}×. Among the bottom 10: "
                   f"{bottom_voiv.index[0]} {bottom_voiv.iloc[0]}×. Small counties (few births) jump around from "
                   "year to year.")

    if n_counties >= MIN_COUNTIES and measure in ("sfr", "gfr"):
        early, late = (START, year) if year > START else (year, LAST)
        show(plots.plot_distribution(filtered, (early, late), col=measure))
        st.caption("Coefficient of variation (CV) = spread relative to the level. A larger CV means the counties "
                   "are further apart.")

# --- Map ----------------------------------------------------------------------
with tabs[1]:
    change_label = f"Change in SFR, {BASE}–{str(BASE + 2)[-2:]} vs {LAST - 2}–{str(LAST)[-2:]}"
    view = st.radio("Show", [f"{short} in {year}", change_label], horizontal=True, key="map_view")
    borders = load_borders()
    if borders is None:
        st.warning("County borders could not be downloaded, so the map is unavailable offline.")
    else:
        names_by_id = metrics.drop_duplicates("county_id").set_index("county_id")["county"]
        if view == change_label:
            sums = {k: metrics[metrics["year"].isin(list(w))].groupby("county_id")[["births", "expected_births"]].sum()
                    for k, w in {"start": range(BASE, BASE + 3), "end": range(LAST - 2, LAST + 1)}.items()}
            change_all = ((sums["end"]["births"] / sums["end"]["expected_births"])
                          / (sums["start"]["births"] / sums["start"]["expected_births"]) - 1) * 100
            selected = change_all[change_all.index.isin(set(filtered["county_id"]))]
            values = selected.rename("value").reset_index()
            label, centre, fmt = "SFR change %", 0.0, ".0f"
            value_range = (change_all.min(), change_all.max())
            heading = (f"Blue = fertility rose relative to Poland, red = fell. Largest rise: "
                       f"{names_by_id[selected.idxmax()]} ({selected.max():+.0f}%); largest fall: "
                       f"{names_by_id[selected.idxmin()]} ({selected.min():+.0f}%).")
        else:
            values = in_year[["county_id", measure]].rename(columns={measure: "value"})
            all_year = metrics.loc[metrics["year"] == year, measure]
            label, fmt = short, (".2f" if measure != "gfr" else ".1f")
            centre = 1.0 if measure == "sfr" else None
            value_range = (all_year.min(), all_year.max())
            top = in_year.nlargest(3, measure)["county"].tolist()
            heading = f"Highest: {', '.join(top)}." + (" Blue = above Poland, red = below." if centre else "")
        teryt_values = geo.values_by_teryt(values, data["unit_map"])
        names = dict(geo.values_by_teryt(names_by_id.rename("value").reset_index(), data["unit_map"]).values)
        fig = geo.choropleth_figure(borders, teryt_values, label, value_range=value_range, given_names=names,
                                    diverging=centre is not None, value_format=fmt, centre=centre or 0.0)
        if fig is None:
            st.info(f"No county data for this view in {year}.")
        else:
            st.markdown(f"**{heading}**")
            st.plotly_chart(fig, width="stretch")
            st.caption("The colour scale covers all Polish counties, so colours stay comparable when you filter. "
                       "Grey = not in the filter. The map has 380 areas: Wałbrzych city is drawn separately but "
                       "counted with Powiat wałbrzyski (379 counties). The change view uses pooled 3-year windows "
                       "on one census population base.")

# --- Trends -------------------------------------------------------------------
with tabs[2]:
    trend_national = national.assign(tfr=official.reindex(national["year"]).to_numpy())
    show(plots.plot_national_trend(trend_national, list(config.CENSUS_REBASING_YEARS), "census rebasing",
                                   config.POLICY_EVENTS, rate_label="TFR (children per woman, GUS)"))
    st.caption("Orange dotted lines are timing markers only (500+ child benefit 2016, extended 2019; COVID-19; "
               "800+ 2024): this chart cannot show whether any of them changed fertility.")
    show(plots.plot_area_type_trends(area_totals(filtered), [CENSUS_BASE], total_births=nat["births"]))
    st.caption(("Selected counties only; shares are of all births in Poland. " if is_filtered else "") +
               "A rising share means births fall less there than elsewhere. The SFR jump in 2020 for metro cores "
               "is the census correction of their population, not a change in behaviour.")
    voiv = (filtered.groupby(["voivodeship", "year"])[["births", "expected_births"]].sum().reset_index()
            .assign(sfr=lambda d: d["births"] / d["expected_births"]))
    show(plots.plot_voiv_small_multiples(voiv))

# --- Why births fell ----------------------------------------------------------
with tabs[3]:
    periods = {f"{BASE}–{LAST} (one census population base)": BASE, f"{START}–{LAST} (since the peak)": START}
    period_start = periods[st.radio("Period", list(periods), horizontal=True, key="decomposition_period")]
    if n_counties < MIN_COUNTIES:
        st.warning(f"Only {n_counties} {'county' if n_counties == 1 else 'counties'} selected: too few for a "
                   f"stable decomposition (at least {MIN_COUNTIES}).")
    else:
        parts = decomposition_for(tuple(sorted(filtered["county_id"].unique())), period_start, LAST, db_modified)
        if is_filtered:
            poland = decomposition_for(tuple(sorted(metrics["county_id"].unique())), period_start, LAST, db_modified)
            parts = pd.concat([poland[poland["group"] == "Poland"],
                               parts.replace({"group": {"Poland": "Selected counties"}})])
        order = ["Poland", "Selected counties"] + AREAS
        parts = parts.assign(rank=parts["group"].map(order.index)).sort_values("rank").drop(columns="rank")
        points = parts.set_index("group")[["share_women", "share_age_structure", "share_fertility"]].mul(
            parts.set_index("group")["births_change_pct"], axis=0) / 100
        areas_only = points.loc[[a for a in AREAS if a in points.index], "share_fertility"]
        top_line = (f"**Lower fertility took {abs(points.loc['Poland', 'share_fertility']):.0f} of the "
                    f"{abs(parts.iloc[0]['births_change_pct']):.0f} points by which Poland's births fell.**")
        if len(areas_only) > 1:
            top_line += (f" Its part was largest in the {areas_only.idxmin().lower()} "
                         f"({areas_only.min():+.0f} points) and smallest in the {areas_only.idxmax().lower()} "
                         f"({areas_only.max():+.0f} points).")
        st.markdown(top_line)
        show(plots.plot_births_decomposition(parts, period_start, LAST))
        st.caption("Births = women 15–49 × (expected births per woman, given their ages) × (actual ÷ expected). "
                   "Each bar splits the % change in births into these three parts; expected births in both years use "
                   f"the national rates of {period_start}. A bar to the right of 0 worked against the fall (e.g. more "
                   "women). The age-structure part is mainly the large 1980s generation moving into its 40s.")
        with st.expander("Table"):
            shown = parts.assign(births_start=parts["births_start"].astype(int),
                                 births_end=parts["births_end"].astype(int))
            shown = shown.rename(columns={"group": "Group", "births_start": f"Births {period_start}",
                                          "births_end": f"Births {LAST}", "births_change_pct": "Change %",
                                          "share_women": "Women (share %)", "share_age_structure": "Ages (share %)",
                                          "share_fertility": "Fertility (share %)"})
            table(shown, {c: "%.1f" for c in shown.columns if "%" in c} |
                  {f"Births {period_start}": "%d", f"Births {LAST}": "%d"}, hide_index=True)

# --- What goes with fertility ---------------------------------------------------
with tabs[4]:
    x = st.selectbox("Variable", list(VARIABLES), format_func=VARIABLES.get, key="x_var")
    usable = in_year.dropna(subset=[x, "sfr"])
    if usable.empty:
        st.info(f"No data for {VARIABLES[x]} in {year}: available from {FIRST_YEAR_OF.get(x, years[0])}.")
    elif len(usable) < MIN_COUNTIES:
        st.warning(f"Only {len(usable)} counties selected: too few for a meaningful correlation "
                   f"(at least {MIN_COUNTIES}).")
    else:
        women = data["women_age"]
        women = women[(women["year"] == year) & women["county_id"].isin(set(in_year["county_id"]))]
        by_age = women.pivot_table(index="county_id", columns="age_group", values="women")
        young = ((by_age["women_25_29"] + by_age["women_30_34"]) / by_age.sum(axis=1)).rename("share_25_34")
        frame = in_year.merge(young, left_on="county_id", right_index=True)
        candidates = [v for v in VARIABLES if v != "urban_share" and frame[v].notna().sum() >= MIN_COUNTIES]
        assoc = association_table(frame, candidates, ["urban_share", "share_25_34"])
        strongest = assoc["controlled"].abs().idxmax()
        st.markdown(f"**Strongest association with fertility in {year}: "
                    f"{VARIABLES[strongest].split(' (')[0].lower()} "
                    f"(r = {assoc.loc[strongest, 'controlled']:+.2f} after controlling for urbanisation and the "
                    f"share of women aged 25–34).** New housing and in-migration move together, so they are largely "
                    "one signal: growing counties that attract young families.")
        show(plots.plot_relationship(filtered, year, x=x))
        assoc.index = [VARIABLES[v] for v in assoc.index]
        show(plots.plot_associations(assoc, year))
        st.caption("Each county counts once. Associations between counties say nothing about individual "
                   "decisions, and the direction can run both ways (families also create demand for housing).")

# --- County profile -------------------------------------------------------------
with tabs[5]:
    labels = sorted(filtered["county"].unique(), key=plots.polish_sort_key)
    top = in_year.sort_values("sfr", ascending=False)["county"]
    default = labels.index(top.iloc[0]) if len(top) and top.iloc[0] in labels else 0
    county = st.selectbox("County", labels, index=default, key="profile_county",
                          help="Starts with the selected county with the highest age-standardised fertility.")
    one = metrics[metrics["county"] == county].set_index("year").sort_index()
    births_change = (one.loc[LAST, "births"] / one.loc[BASE, "births"] - 1) * 100
    poland_change = (nat.loc[LAST, "births"] / nat.loc[BASE, "births"] - 1) * 100
    st.markdown(
        f"**{county}** — {one['area_type'].iloc[-1].lower()}. Births {BASE}→{LAST}: **{births_change:+.0f}%** "
        f"(Poland {poland_change:+.0f}%). Fertility in {LAST}: **{(one.loc[LAST, 'sfr'] - 1) * 100:+.0f}% vs Poland** "
        f"(age-standardised; {one.loc[BASE, 'sfr']:.2f} → {one.loc[LAST, 'sfr']:.2f}), about "
        f"{one.loc[LAST, 'tfr_std']:.2f} children per woman. Group: {one['type'].iloc[-1]}.")
    if abs(one["rebasing_effect"].iloc[-1]) > 3:
        st.caption(f"The 2021 census changed this county's number of women by {one['rebasing_effect'].iloc[-1]:+.1f} "
                   "points beyond trend in 2020, so values before and after 2020 are on different bases.")
    voiv_sfr = (metrics[metrics["voivodeship"] == one["voivodeship"].iloc[-1]].groupby("year")
                [["births", "expected_births"]].sum().pipe(lambda d: d["births"] / d["expected_births"]))
    fig = go.Figure()
    fig.add_scatter(x=one.index, y=one["sfr"], name=short_name(one["name"].iloc[-1]), mode="lines+markers",
                    line={"color": plots.BLUE})
    fig.add_scatter(x=voiv_sfr.index, y=voiv_sfr.values, name=one["voivodeship"].iloc[-1], mode="lines",
                    line={"color": plots.ORANGE})
    fig.add_hline(y=1.0, line_dash="dot", line_color=plots.NEUTRAL, annotation_text="Poland = 1")
    fig.update_layout(height=360, yaxis_title="Age-standardised fertility (SFR)", xaxis_title="", font={"size": 14},
                      margin={"l": 10, "r": 10, "t": 30, "b": 10}, legend_title_text="",
                      title="Fertility relative to Poland")
    fig.update_xaxes(tickformat="d", dtick=2)
    births_fig = go.Figure(go.Bar(x=one.index, y=one["births"], marker_color=plots.BLUE))
    births_fig.update_layout(height=360, yaxis_title="Live births", title="Births per year", font={"size": 14},
                             margin={"l": 10, "r": 10, "t": 30, "b": 10})
    births_fig.update_xaxes(tickformat="d", dtick=2)
    left, right = st.columns(2)
    left.plotly_chart(fig, width="stretch")
    right.plotly_chart(births_fig, width="stretch")
    with st.expander("All years"):
        cols = {"births": "Births", "gfr": "GFR", "sfr": "SFR", "tfr_std": "TFR (age-std.)",
                "wage_index": "Wage index", "unemployment": "Unemployment %", "dwellings_per_1000": "Dwellings /1000",
                "net_migration": "Net migration /1000", "nursery_places_per_100": "Nursery /100"}
        profile = one[list(cols)].rename(columns=cols)
        profile.index = profile.index.astype(str)
        profile.index.name = "Year"
        text = profile.apply(lambda col: col.map(lambda v: "–" if pd.isna(v) else
                                                  (f"{v:,.0f}" if col.name == "Births" else f"{v:.2f}")))
        st.dataframe(text, width="stretch")
        st.caption("– = not published for that year (unemployment from 2011, nurseries from 2014) or confidential "
                   "(net migration 2015).")

# --- Data quality ---------------------------------------------------------------
with tabs[6]:
    st.subheader("Why the app uses the age-standardised measure")
    rho = (data["validation"].groupby("year").apply(
        lambda g: pd.Series({"Age-standardised (SFR)": g[["sfr", "tfr"]].corr(method="spearman").iloc[0, 1],
                             "Crude (GFR)": g[["gfr", "tfr"]].corr(method="spearman").iloc[0, 1]}),
        include_groups=False))
    rho_fig = go.Figure()
    for name, colour in (("Age-standardised (SFR)", plots.BLUE), ("Crude (GFR)", plots.ORANGE)):
        rho_fig.add_scatter(x=rho.index, y=rho[name], name=name, mode="lines+markers", line={"color": colour})
    rho_fig.add_vline(x=CENSUS_BASE, line_dash="dash", line_color=plots.NEUTRAL, annotation_text="census 2021")
    rho_fig.update_layout(height=340, yaxis_title="Rank correlation with official TFR", font={"size": 14},
                          margin={"l": 10, "r": 10, "t": 10, "b": 10}, legend_title_text="")
    rho_fig.update_xaxes(tickformat="d", dtick=2)
    st.plotly_chart(rho_fig, width="stretch")
    st.caption(f"Ranking the 73 subregions: the crude GFR falls from {rho['Crude (GFR)'].iloc[0]:.2f} to "
               f"{rho['Crude (GFR)'].min():.2f} — mostly in one step in 2020, when the census re-based the "
               "population and changed big-city age structures. The age-standardised SFR stays between "
               f"{rho['Age-standardised (SFR)'].min():.2f} and {rho['Age-standardised (SFR)'].max():.2f}. "
               "This is a consistency check on the same GUS data, not independent validation.")
    st.subheader("Census rebasing 2020: extra change of women 15–49 (points beyond trend)")
    effect = metrics[metrics["year"] == LAST].drop_duplicates("county_id").sort_values("rebasing_effect")
    effect_table = effect[["county", "rebasing_effect"]].rename(columns={"county": "County",
                                                                         "rebasing_effect": "Census effect"})
    left, right = st.columns(2)
    with left:
        st.markdown("**Census found fewer residents (emigration)**")
        table(effect_table.head(6), {"Census effect": "%+.1f"}, hide_index=True)
    with right:
        st.markdown("**Census found more residents (big cities)**")
        table(effect_table.tail(6).iloc[::-1], {"Census effect": "%+.1f"}, hide_index=True)
    st.caption("For these counties, changes in fertility across 2020 compare different population bases; the app "
               "therefore compares changes from 2020 onward.")
    st.subheader("Data availability")
    sources = {"births": "Births", "women_15_49": "Women 15–49", "population": "Population",
               "wage_index": "Average wage", "unemployment": "Unemployment", "nursery_places_per_100": "Nursery places",
               "dwellings_per_1000": "New dwellings", "net_migration": "Net migration", "urban_share": "Urban share"}
    availability = availability_summary(metrics, list(sources))
    flagged = data["missing"].groupby("variable")["n"].sum()
    availability["Flagged confidential by GUS"] = availability["variable"].map(flagged).fillna(0).astype(int)
    availability["variable"] = availability["variable"].map(sources)
    table(availability.rename(columns={"variable": "Variable", "available": "Available", "gaps": "Gaps"}),
          {"Flagged confidential by GUS": "%d"}, hide_index=True)
    st.caption("Series start later where GUS does not publish them earlier at county level. Gaps count the 379 "
               "counties; GUS flags count the 380 units it publishes. Missing values are kept missing, never 0.")
    with st.expander("Territorial changes and unusual jumps"):
        table(data["unit_map"].query("reason != 'unchanged'")[["original_name", "reason"]]
              .rename(columns={"original_name": "Unit as published", "reason": "Treatment"}), hide_index=True)
        known = {int(y) for y in data["unit_map"]["change_year"].dropna()}
        jumps, transfers = [], []
        for label_, part in metrics.groupby("county"):
            by_year = part.set_index("year")
            jumps += [{"County": label_, "Year": str(y)} for y in detect_anomalies(by_year["births"], known)]
            transfers += [{"County": label_, "Year": str(y)} for y in detect_anomalies(
                by_year["women_15_49"], known | set(config.CENSUS_REBASING_YEARS),
                threshold_pct=config.TYPOLOGY["boundary_jump_pct"])]
        st.markdown("**Births jumped by more than 30% in one year** (small counties, kept as published)")
        table(pd.DataFrame(jumps, columns=["County", "Year"]), hide_index=True)
        st.markdown("**Women 15–49 jumped by more than 10%** (part of a county moved to a neighbour, e.g. Zielona "
                    "Góra 2015)")
        table(pd.DataFrame(transfers, columns=["County", "Year"]), hide_index=True)

# --- About ----------------------------------------------------------------------
with tabs[7]:
    st.markdown(f"""
**Question.** Across Poland's 379 counties, where is fertility holding up or collapsing, and which local
conditions are *associated* with it ({years[0]}–{LAST})?

**Short answer.** Fertility fell in every kind of county after {START}. Births hold up best in the metropolitan
areas (regional capitals and their suburban rings), which gain young families, and fall most in the periphery and
smaller cities, which lose women of childbearing age. Higher fertility goes with new housing and in-migration;
lower fertility with unemployment. Wage levels show no simple association.

**Data.** [GUS Bank Danych Lokalnych](https://bdl.stat.gov.pl/bdl/start) (Statistics Poland), API v1. County
borders: [jusuff/PolandGeoJson](https://github.com/jusuff/PolandGeoJson) (public domain).
Code: [github.com/samiribrh/poland-county-fertility](https://github.com/samiribrh/poland-county-fertility).
Individual project, *Python and SQL: intro*, University of Warsaw, 2026/27 — Samir Ibrahimov.
""")
    st.markdown(DEFINITIONS)
    st.markdown("""
**Limitations.**
- County-level (ecological) data: associations between counties say nothing about individual decisions.
- Confounding and reverse causality: urbanisation, age structure, migration and housing are intertwined.
- Census rebasing (2010, 2020) changes population denominators by −9% to +14% in single counties; changes are
  compared from 2020 onward. Between censuses, fast-growing counties' registered population may lag behind arrivals.
- Lower fertility "at each age" includes postponement of births to later ages, not only fewer children overall.
- Territorial changes: Wałbrzych harmonised; smaller municipality transfers only flagged.
- Small counties have noisy year-to-year values.
""")
