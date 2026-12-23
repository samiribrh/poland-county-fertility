"""Streamlit dashboard: "Where are Polish babies still born?"

Run:  streamlit run app.py
Reads only data/project.db (built by scripts/run_pipeline.py). If the file is
missing, it is downloaded from the project's GitHub repository, so the app works
straight from the code-only submission zip. No BDL API calls are made here.

Design rules: the sidebar only chooses counties; a year or a measure is chosen in the
tab that uses it. Every headline is computed from the data the tab shows, and
county or area comparisons start in 2020 (one census population base).
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import importlib
import os
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st


def reload_changed_modules() -> None:
    """Reload any ``src`` module whose file changed since it was imported.

    After a git pull, Streamlit Community Cloud runs the new app.py but keeps the ``src`` modules it
    imported earlier, so app.py can ask for a function the cached module does not have yet
    (ImportError) until the app is rebooted by hand. config is reloaded first: other modules import
    values from it.
    """
    loaded = sorted((name for name in sys.modules if name.startswith("src.")), key=lambda n: n != "src.config")
    for name in loaded:
        module = sys.modules[name]
        path = getattr(module, "__file__", None)
        if not path or not os.path.exists(path):
            continue
        stamp = os.path.getmtime(path)
        if getattr(module, "_file_mtime", stamp) != stamp:
            module = importlib.reload(module)
        module._file_mtime = stamp


reload_changed_modules()

from src import config, geo, plots  # noqa: E402 - after the reload above
from src.db import connect, ensure_database, load_metrics_named, load_national, run_query
from src.logic import detect_anomalies, relative_jumps
from src.metrics import association_table
from src.standardise import decompose_from_tables
from src.transform import availability_summary

reload_changed_modules()                          # stamp the file times of the modules just imported

st.set_page_config(page_title="Where are Polish babies still born?", page_icon="📉", layout="wide")

PEAK = 2017                                       # peak of fertility (TFR) before the decline
CENSUS_BASE = 2020                                # first year on the 2021-census population base
MIN_COUNTIES = 15                                 # below this, statistics are noise
MIN_AREA_COUNTIES = 3                             # an area-type group needs at least this many counties
MIN_BIRTHS = 300                                  # rankings: counties with fewer births a year are noise
MIN_DECOMPOSITION_BIRTHS = 2000                   # a births decomposition is stable from about this size
STRONG_R = 0.3                                    # |r| worth a sentence
VARIABLES = {  # explanatory variables -> full name
    "dwellings_per_1000": "New dwellings per 1000 people",
    "net_migration": "Net migration per 1000 people",
    "unemployment": "Registered unemployment (%)",
    "wage_index": "Average wage (Poland = 100)",
    "nursery_places_per_100": "Nursery places per 100 children under 3",
    "urban_share": "Urban population (%)",
}
SOURCES = {"births": "Births", "women_15_49": "Women 15–49", "population": "Population",
           "wage_index": "Average wage", "unemployment": "Unemployment", "nursery_places_per_100": "Nursery places",
           "dwellings_per_1000": "New dwellings", "net_migration": "Net migration", "urban_share": "Urban share"}
AREAS = plots.AREA_ORDER
PLURAL = plots.PLURAL
# Spatial pattern read off the map of the last year (checked by eye; the code cannot describe geography).
MAP_PATTERN = {2025: "High: Kashubia, around Poznań, east of Warsaw towards Siedlce and Podlasie, southern "
                     "Małopolska. Low: the western border and the Sudetes, the north (Pomerania to Warmia), the "
                     "Bieszczady in the far south-east."}
CHANGE_PATTERN = ("Fertility fell further than Poland's in Upper Silesia, Warmia, Kujawy and Lower Silesia (and in "
                  "the Bieszczady counties), and held up best in Małopolska, Mazowsze, the Łódź region, Podlasie and "
                  "Opole.")      # read off the change map and the voivodeship changes, 2020–22 → 2023–25
DEFINITIONS = """
| Term | Meaning |
|---|---|
| **SFR** (age-standardised fertility) | Births ÷ births *expected* if the county's women, by 5-year age group, had Poland's birth rates that year. 1.10 = 10% more births than Poland's rates would give, whatever the age structure. |
| **TFR** | Total fertility rate: children per woman at the year's rates (2.1 = replacement level, keeps a population stable in the long run without migration). Official values from GUS. A county's *age-standardised TFR* = SFR × Poland's TFR. |
| **GFR** | General fertility rate: births per 1000 women aged 15–49. Simple, but depends on the women's ages within 15–49 (see Data quality). |
| **Area type** | *Metro core*: city county of one of the 18 regional capitals (plus Gdynia and Sopot). *Suburban ring*: land county bordering a metro core. *Other city*. *Periphery*: other land counties. (Katowice's neighbours are mostly city counties, so they count as *Other city*.) |
| **Faster decline** | The county's pooled SFR (fertility relative to Poland) fell by more than 10% between 2020–22 and 2023–25, in a county with at least 300 births a year (in smaller ones such a fall is within chance). Three counties qualify. |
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
    except Exception:  # noqa: BLE001 - no network: the map shows a warning instead of failing
        return None


@st.cache_data(show_spinner="Decomposing births…")
def decomposition_for(county_ids: tuple[str, ...], start: int, end: int, db_modified: float) -> pd.DataFrame:
    """Births decomposition for a selection of counties (cached per selection and period)."""
    selected = set(county_ids)
    women = data["women_age"][data["women_age"]["county_id"].isin(selected)]
    births = metrics.loc[metrics["county_id"].isin(selected), ["county_id", "year", "births"]]
    groups = metrics.drop_duplicates("county_id").set_index("county_id")["area_type"]
    return decompose_from_tables(women, data["asfr"], births, groups, start, end)


@st.cache_data(show_spinner=False)
def unusual_jumps(db_modified: float) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Per county (cached): births jumps >30%, women 15–49 jumps >10% outside census years, and years in
    which births broke away from Poland's trend beyond chance (|z| ≥ 4.5, see logic.relative_jumps)."""
    known = {int(y) for y in data["unit_map"]["change_year"].dropna()}
    national_births = data["national"].set_index("year")["births"]
    jumps, transfers, breaks = [], [], []
    for label_, part in metrics.groupby("county"):
        by_year = part.set_index("year")
        jumps += [{"County": label_, "Year": str(y)} for y in detect_anomalies(by_year["births"], known)]
        transfers += [{"County": label_, "Year": str(y)} for y in detect_anomalies(
            by_year["women_15_49"], known | set(config.CENSUS_REBASING_YEARS),
            threshold_pct=config.TYPOLOGY["boundary_jump_pct"])]
        breaks += [{"County": label_, "Year": str(y),
                    "Births": f"{by_year.loc[y - 1, 'births']:,.0f} → {by_year.loc[y, 'births']:,.0f}",
                    "Poland": f"{(national_births[y] / national_births[y - 1] - 1) * 100:+.0f}%"}
                   for y in relative_jumps(by_year["births"], national_births)]
    return (pd.DataFrame(jumps, columns=["County", "Year"]), pd.DataFrame(transfers, columns=["County", "Year"]),
            pd.DataFrame(breaks, columns=["County", "Year", "Births", "Poland"]))


def short_name(name: str) -> str:
    """'City with powiat status Capital City Warszawa' → 'Warszawa (city)'; 'Powiat kartuski' → 'kartuski'."""
    if name.startswith("City with powiat status "):
        return name.removeprefix("City with powiat status ").removeprefix("Capital City ") + " (city)"
    return name.removeprefix("Powiat ")


def pooled_sfr(df: pd.DataFrame, by: str, window: list[int]) -> pd.Series:
    """SFR of each group over a window of years: total births / total expected births (never a mean of rates)."""
    sums = df[df["year"].isin(window)].groupby(by)[["births", "expected_births"]].sum()
    return sums["births"] / sums["expected_births"]


def area_totals(df: pd.DataFrame) -> pd.DataFrame:
    """Births and pooled SFR by area type and year for the given counties."""
    sums = df.groupby(["area_type", "year"])[["births", "expected_births"]].sum().reset_index()
    sums["sfr"] = sums["births"] / sums["expected_births"]
    return sums


def weighted_corr(x: pd.Series, y: pd.Series, w: pd.Series) -> float:
    """Pearson correlation with weights (here: births, so large counties count more)."""
    mx, my = np.average(x, weights=w), np.average(y, weights=w)
    cov = np.average((x - mx) * (y - my), weights=w)
    return float(cov / np.sqrt(np.average((x - mx) ** 2, weights=w) * np.average((y - my) ** 2, weights=w)))


def window_label(window: list[int]) -> str:
    return f"{window[0]}–{str(window[-1])[-2:]}" if len(window) > 1 else str(window[0])


def listing(items: list[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def draw(plot_function, *args, **kwargs) -> None:
    """Build and render a Matplotlib figure while holding the shared plotting lock.

    pyplot keeps global state; Streamlit serves sessions in parallel threads, so without the lock two
    reruns can mix their figure settings (wrong sizes, giant fonts).
    """
    with plots.LOCK:
        fig = plot_function(*args, **kwargs)
        # 100 px per figure inch: every chart keeps the same font size instead of being stretched to the column
        st.pyplot(fig, clear_figure=True, width=int(fig.get_figwidth() * 100))
        plt.close(fig)


def table(df: pd.DataFrame, formats: dict[str, str] | None = None, **kwargs) -> None:
    """Dataframe with given number formats; long text columns get room."""
    formats = formats or {}
    columns = {}
    for c in df.columns:
        if c in formats:
            columns[c] = st.column_config.NumberColumn(c, format=formats[c])
        elif not pd.api.types.is_numeric_dtype(df[c]):
            columns[c] = st.column_config.TextColumn(c, width="medium")
    st.dataframe(df, column_config=columns, width="stretch", **kwargs)


try:
    db_path = ensure_database(config.DB_PATH, config.DB_DOWNLOAD_URL)
    db_modified = db_path.stat().st_mtime
    data = load_data(str(db_path), db_modified)
except Exception as exc:  # noqa: BLE001 - shown to the user instead of a traceback
    st.error(f"Database not available: {exc}")
    st.stop()

metrics, national = data["metrics"], data["national"]
years = sorted(int(y) for y in national["year"].unique())   # only years where every county has data
metrics = metrics[metrics["year"].isin(years)].copy()
metrics["county"] = [f"{short_name(n)[:-1]}, {v})" if short_name(n).endswith(" (city)") else f"{short_name(n)} ({v})"
                      for n, v in zip(metrics["name"], metrics["voivodeship"])]
nat = national.set_index("year")
LAST = years[-1]
START = PEAK if PEAK in years else years[0]
BASE = CENSUS_BASE if CENSUS_BASE in years else START
official = nat["official_tfr"].fillna(nat["tfr"]) if "official_tfr" in nat else nat["tfr"]
W0 = [y for y in range(BASE, BASE + 3) if y in years]           # e.g. 2020–22
W1 = [y for y in range(LAST - 2, LAST + 1) if y in years]       # e.g. 2023–25
if set(W0) & set(W1):                                           # short data: single years
    W0, W1 = [BASE], [LAST]
W0_LABEL, W1_LABEL = window_label(W0), window_label(W1)

# --- Sidebar: which counties ------------------------------------------------------
st.sidebar.header("Which counties")
voivs = st.sidebar.multiselect("Voivodeships (empty = all)",
                               sorted(metrics["voivodeship"].unique(), key=plots.polish_sort_key), key="voivodeships")
areas = st.sidebar.multiselect("Area type (empty = all)", AREAS, key="area_type",
                               help="Metro core = regional capital city; Suburban ring = land county bordering one; "
                                    "Other city; Periphery = other land counties. (City counties = metro cores + "
                                    "other cities; land counties = rings + periphery.)")
st.sidebar.caption("The filters apply to the map, rankings, trends by area and voivodeship, the births "
                   "decomposition, the associations and the county list. National figures are always all of "
                   "Poland and say so. Data: GUS Bank Danych Lokalnych (Statistics Poland). On a phone, open the "
                   "filters with ›› at the top left.")

filtered = metrics
if voivs:
    filtered = filtered[filtered["voivodeship"].isin(voivs)]
if areas:
    filtered = filtered[filtered["area_type"].isin(areas)]
is_filtered = bool(voivs or areas)
selection = (" · ".join(x for x in [", ".join(voivs), ", ".join(areas)] if x)
             if is_filtered else f"all {metrics['county_id'].nunique()} counties")

st.title("Where are Polish babies still born?")
st.caption(f"Fertility across Poland's counties, {years[0]}–{LAST}. Selected: {selection}. "
           "All relationships are associations, not causal effects.")

if filtered.empty:
    st.info("No counties match the filters. Remove a filter in the sidebar.")
    st.stop()

n_counties = filtered["county_id"].nunique()
counties_in_area = filtered.drop_duplicates("county_id")["area_type"].value_counts()

# Poland-wide facts used in several tabs (all counties, never filtered)
sfr_w0, sfr_w1 = pooled_sfr(metrics, "county_id", W0), pooled_sfr(metrics, "county_id", W1)
tfr_change = (sfr_w1 * official[W1].mean()) / (sfr_w0 * official[W0].mean()) * 100 - 100   # age-std TFR, %
n_fell, n_total = int((tfr_change < 0).sum()), int(tfr_change.notna().sum())
names_by_id = metrics.drop_duplicates("county_id").set_index("county_id")["county"]
w1_births = metrics[metrics["year"].isin(W1)].groupby("county_id")["births"].mean()
stable_change = tfr_change[w1_births.reindex(tfr_change.index) >= MIN_BIRTHS].sort_values()   # rankings: 300+ births
below_poland = {y: float((metrics.loc[metrics["year"] == y, "sfr"] < 1).mean() * 100) for y in (BASE, LAST)}
voiv_last = pooled_sfr(metrics[metrics["year"] == LAST], "voivodeship", [LAST]).sort_values(ascending=False)
area_last = area_totals(metrics).query("year == @LAST").set_index("area_type")["sfr"].sort_values(ascending=False)
poland_parts = decomposition_for(tuple(sorted(metrics["county_id"].unique())), BASE, LAST, db_modified)
poland_parts = poland_parts.set_index("group")

tabs = st.tabs(["Overview", "Trends", "Why births fell", "What goes with fertility", "County profile",
                "Data quality", "About & definitions"])

# --- Overview -----------------------------------------------------------------------
with tabs[0]:
    fall_pct = (1 - nat.loc[LAST, "births"] / nat.loc[START, "births"]) * 100
    where = (f"**Where.** Fertility relative to Poland (age-standardised, {LAST}) is highest in "
             f"{listing([f'{v} ({s:.2f})' for v, s in voiv_last.head(3).items()])} and lowest in "
             f"{listing([f'{v} ({s:.2f})' for v, s in voiv_last.tail(3)[::-1].items()])}.")
    if {"Metro core", "Suburban ring"} <= set(area_last.index):
        where += (f" By area type: {listing([f'{PLURAL[a]} {s:.2f}' for a, s in area_last.items()])} — the big "
                  "cities themselves are below Poland, their suburbs above.")
    how_much = (f"**How much.** Since the {START} fertility peak (TFR {official[START]:.2f}), births fell "
                f"{fall_pct:.0f}% ({nat.loc[START, 'births']:,.0f} → {nat.loc[LAST, 'births']:,.0f}). Between {W0_LABEL} "
                f"and {W1_LABEL} age-adjusted fertility fell in "
                f"{'every county' if n_fell == n_total else f'{n_fell} of {n_total} counties'} (median "
                f"{abs(tfr_change.median()):.0f}%), so \"holding up\" means falling least.")
    breaks_table = unusual_jumps(db_modified)[2]
    broken = {c for c, row in names_by_id.items()
              if ((breaks_table["County"] == row) & breaks_table["Year"].astype(int).isin(W1)).any()}
    mark = lambda c: " (births broke away from Poland's trend, see Data quality)" if c in broken else ""
    if len(stable_change) >= 6:
        how_much += (f" Among counties with {MIN_BIRTHS}+ births a year (smaller ones swing by chance) the fall ranged "
                     f"from {abs(stable_change.max()):.0f}% to {abs(stable_change.min()):.0f}%: least in "
                     f"{listing([f'{names_by_id[c]}: {v:+.0f}%{mark(c)}' for c, v in stable_change.tail(3)[::-1].items()])}"
                     f" and most in "
                     f"{listing([f'{names_by_id[c]}: {v:+.0f}%{mark(c)}' for c, v in stable_change.head(3).items()])}.")
    findings = [where, how_much]
    if BASE < LAST:
        pl = poland_parts.loc["Poland"]
        area_rows = poland_parts.loc[[a for a in AREAS if a in poland_parts.index]]
        women_pts = area_rows["share_women"] / 100 * area_rows["births_change_pct"]
        gained = list(women_pts[women_pts > 0].index)
        pts = {k: pl[k] / 100 * abs(pl["births_change_pct"]) for k in ("share_fertility", "share_women",
                                                                        "share_age_structure")}
        why = (f"**Why ({BASE}–{LAST}).** Births fell {abs(pl['births_change_pct']):.1f}%: lower fertility at each "
               f"age took {pts['share_fertility']:.1f} points, older women {pts['share_age_structure']:.1f} and fewer "
               f"women {pts['share_women']:.1f}.")
        if len(area_rows) > 1:
            least, most = area_rows["births_change_pct"].idxmax(), area_rows["births_change_pct"].idxmin()
            why += (f" Births fell least in {PLURAL[least]} ({area_rows.loc[least, 'births_change_pct']:+.0f}%) and "
                    f"most in {PLURAL[most]} ({area_rows.loc[most, 'births_change_pct']:+.0f}%)")
            why += (f"; {listing([PLURAL[g] for g in gained])} "
                    f"{'were the only area type that' if len(gained) == 1 else 'were the area types that'} gained "
                    "women aged 15–49." if gained else ".")
        findings.append(why)
    st.info("**Poland as a whole (not filtered)**\n\n" + "\n".join(f"- {f}" for f in findings))

    c1, c2, c3 = st.columns(3)
    c1.metric(f"TFR {LAST} (GUS)", f"{official[LAST]:.2f}",
              f"{round(official[LAST], 2) - round(official[START], 2):+.2f} children vs {START}" if START < LAST else None,
              help="Children per woman; 2.1 = replacement level.")
    births_high = int(nat["births"].idxmax())
    c2.metric(f"Births {LAST}", f"{nat.loc[LAST, 'births']:,.0f}",
              help=f"The most births since {years[0]} were in {births_high} ({nat.loc[births_high, 'births']:,.0f}); "
                   f"the fall since the {START} fertility peak is in the box above.")
    c3.metric(f"Counties below Poland, {LAST}", f"{below_poland[LAST]:.0f}%",
              f"{below_poland[LAST] - below_poland[BASE]:+.0f} points vs {BASE}" if BASE < LAST else None,
              delta_color="off",
              help="Share of all 379 counties with SFR < 1. A rising share means Poland's rate rests on fewer, "
                   "larger counties.")

    st.subheader(f"Map — {selection}")
    change_label = f"Change relative to Poland, {W0_LABEL} → {W1_LABEL}"
    view = st.radio("Show", ["Fertility relative to Poland in one year", change_label], horizontal=True,
                    key="map_view")
    borders = load_borders()
    selected_ids = set(filtered["county_id"])
    if view == change_label:
        change = (sfr_w1 / sfr_w0 - 1) * 100
        shown = change[change.index.isin(selected_ids)]
        voiv_change = (pooled_sfr(filtered, "voivodeship", W1) / pooled_sfr(filtered, "voivodeship", W0) - 1) * 100
        scope_text = "counties" if not is_filtered else "selected counties"
        heading = (f"Relative to Poland, fertility rose in {(shown > 0).sum()} of {len(shown)} {scope_text} (blue) "
                   f"and fell in {(shown < 0).sum()} (red). ")
        if not is_filtered:
            heading += CHANGE_PATTERN
        else:
            stable = shown[w1_births.reindex(shown.index) >= MIN_BIRTHS]
            if len(stable) >= 2:
                label = (lambda c: names_by_id[c].replace(f", {voivs[0]})", ")").replace(f" ({voivs[0]})", "")) \
                    if len(voivs) == 1 else names_by_id.get
                heading += (f"Among selected counties with {MIN_BIRTHS}+ births a year: largest relative rise "
                            f"{label(stable.idxmax())} ({stable.max():+.0f}%), largest fall "
                            f"{label(stable.idxmin())} ({stable.min():+.0f}%).")
        if len(voiv_change) > 1 and len(shown) / len(voiv_change) >= 5:     # fewer per voivodeship = noise
            by_voiv = pd.DataFrame({"change": shown, "voiv": metrics.drop_duplicates("county_id")
                                    .set_index("county_id")["voivodeship"].reindex(shown.index)})
            between = by_voiv.groupby("voiv")["change"].transform("mean").var() / by_voiv["change"].var()
            spread = voiv_change.max() - voiv_change.min()
            who = "Voivodeships as a whole" if not areas else "The selected counties, grouped by voivodeship,"
            heading += (f" {who} moved {'little' if spread <= 6 else 'apart'} "
                        f"({voiv_change.min():+.0f}% to {voiv_change.max():+.0f}%); {between * 100:.0f}% of the "
                        "differences between counties lie between voivodeships, the rest within them.")
        spread = float(change.abs().quantile(0.98))
        values, label, centre, fmt, value_range = shown.rename("value").reset_index(), "SFR change %", 0.0, ".0f", \
            (-spread, spread)
    else:
        map_year = st.select_slider("Year", options=years, value=LAST, key="map_year")
        in_map_year = filtered[filtered["year"] == map_year]
        voiv_year = pooled_sfr(in_map_year, "voivodeship", [map_year]).sort_values(ascending=False)
        heading = MAP_PATTERN.get(map_year, "") if not is_filtered else ""
        if heading:
            pass                                       # the pattern already names the regions
        elif map_year < LAST and len(voiv_year) > 1:   # what changed since then (relative to Poland)
            voiv_last_sel = pooled_sfr(filtered[filtered["year"] == LAST], "voivodeship", [LAST])
            moved = (voiv_last_sel - voiv_year).dropna().sort_values()
            by_type = in_map_year.groupby("county_type")[["births", "expected_births"]].sum()
            last_type = filtered[filtered["year"] == LAST].groupby("county_type")[["births", "expected_births"]].sum()
            if {"city", "land"} <= set(by_type.index):
                type_then = by_type["births"] / by_type["expected_births"]
                type_now = last_type["births"] / last_type["expected_births"]
                drift_note = ("" if map_year in (years[0],) + tuple(config.CENSUS_REBASING_YEARS) else
                              "; city values that year are inflated by registration drift")
                heading += (f" In {map_year} land counties were at {type_then['land']:.2f} and city counties at "
                            f"{type_then['city']:.2f} (in {LAST}: {type_now['land']:.2f} and {type_now['city']:.2f}; "
                            f"the comparison crosses the {CENSUS_BASE} rebasing{drift_note}).")
            heading += (f" In {map_year}: highest {voiv_year.index[0]} ({voiv_year.iloc[0]:.2f}), lowest "
                        f"{voiv_year.index[-1]} ({voiv_year.iloc[-1]:.2f}). By {LAST}, largest relative fall "
                        f"{moved.index[0]} ({voiv_year[moved.index[0]]:.2f} → {voiv_last_sel[moved.index[0]]:.2f}), "
                        f"largest rise {moved.index[-1]} ({voiv_year[moved.index[-1]]:.2f} → "
                        f"{voiv_last_sel[moved.index[-1]]:.2f}).")
        elif len(voiv_year) > 1:
            heading += (f" {'Voivodeships' if not is_filtered else 'Selected counties by voivodeship'}: highest "
                        f"{voiv_year.index[0]} ({voiv_year.iloc[0]:.2f}), lowest "
                        f"{voiv_year.index[-1]} ({voiv_year.iloc[-1]:.2f}).")
        else:
            big_enough = in_map_year[in_map_year["births"] >= MIN_BIRTHS].set_index("county_id")["sfr"]
            if len(big_enough) >= 2:
                strip = (lambda c: names_by_id[c].replace(f", {voivs[0]})", ")").replace(f" ({voivs[0]})", "")) \
                    if len(voivs) == 1 else names_by_id.get
                heading += (f" Selected counties together: {voiv_year.iloc[0]:.2f}. Among those with {MIN_BIRTHS}+ "
                            f"births: highest {strip(big_enough.idxmax())} ({big_enough.max():.2f}), lowest "
                            f"{strip(big_enough.idxmin())} ({big_enough.min():.2f}).")
            elif len(voiv_year):
                heading += f" Selected counties together: {voiv_year.iloc[0]:.2f}."
        values = in_map_year[["county_id", "sfr"]].rename(columns={"sfr": "value"})
        label, centre, fmt, value_range = "SFR (Poland = 1)", 1.0, ".2f", (0.7, 1.3)
    if borders is None:
        st.warning("County borders could not be downloaded, so the map is unavailable offline.")
    else:
        teryt_values = geo.values_by_teryt(values, data["unit_map"])
        names = dict(geo.values_by_teryt(names_by_id.rename("value").reset_index(), data["unit_map"]).values)
        if voivs:                                       # zoom to the selected voivodeships
            selected_teryt = geo.values_by_teryt(pd.DataFrame({"county_id": list(selected_ids), "value": 1}),
                                                 data["unit_map"])["teryt"]
            prefixes = {t[:2] for t in selected_teryt}
            borders = {**borders, "features": [f for f in borders["features"]
                                               if f["properties"][geo.KEY_PROPERTY][:2] in prefixes]}
        fig = geo.choropleth_figure(borders, teryt_values, label, value_range=value_range, given_names=names,
                                    diverging=True, value_format=fmt, centre=centre, outlines=True)
        if fig is None:
            st.info("No county data for this view.")
        else:
            st.markdown(f"**{heading.strip()}**")
            st.plotly_chart(fig, width="stretch")
            if view == change_label:
                st.caption(f"Blue = fertility rose relative to Poland, red = fell relative to it (in absolute terms it "
                           f"fell {'everywhere' if n_fell == n_total else f'in {n_fell} of {n_total} counties'}). "
                           f"Each end pools three years, {W0_LABEL} and {W1_LABEL}, on one census population base. "
                           "The colour scale is fixed; the most extreme counties share the end colours. "
                           + ("Grey = not selected. " if areas else "") + "Dark lines = voivodeship borders.")
            else:
                st.caption("Blue = above Poland's age-adjusted fertility, red = below; the scale is fixed at "
                           "0.7–1.3, so a few extreme counties share the end colours. "
                           + ("Grey = not selected. " if areas else "") + "Dark lines = voivodeship borders.")
                if map_year < BASE:
                    census_start = max(y for y in (years[0],) + tuple(config.CENSUS_REBASING_YEARS) if y <= map_year)
                    drift = map_year - census_start
                    census_name = {2002: "the 2002 census", 2010: "the 2011 census"}.get(census_start, "an older census")
                    st.caption(f"⚠ {map_year} sits on an older population base: {census_name}, used from {census_start}. "
                               + ("It starts that base, so its registered population is close to reality; "
                                  if drift == 0 else
                                  f"After {drift} year{'s' if drift > 1 else ''} of registration drift, big-city values "
                                  "are increasingly too high and emigration areas too low; ")
                               + f"comparisons with {BASE} onward still cross a rebasing.")

    st.subheader(f"Highest and lowest fertility, {W1_LABEL} — {selection}")
    births_per_year = filtered[filtered["year"].isin(W1)].groupby("county_id")["births"].mean()
    eligible = births_per_year[births_per_year >= MIN_BIRTHS].index
    if len(eligible) == 0:
        st.info(f"No selected county has {MIN_BIRTHS}+ births a year.")
    else:
        county_names = names_by_id.reindex(eligible)
        if len(voivs) == 1:                             # the voivodeship would repeat on every row
            county_names = county_names.str.replace(f", {voivs[0]})", ")").str.replace(f" ({voivs[0]})", "")
        rank = pd.DataFrame({"County": county_names, f"SFR {W1_LABEL}": sfr_w1.reindex(eligible),
                             "Rel. change %": ((sfr_w1 / sfr_w0 - 1) * 100).reindex(eligible),
                             "Births/yr": births_per_year.reindex(eligible).round()})
        rank = rank.sort_values(f"SFR {W1_LABEL}", ascending=False)
        formats = {f"SFR {W1_LABEL}": "%.2f", "Rel. change %": "%+.0f", "Births/yr": "%d"}
        if len(rank) > 10:
            left, right = st.columns(2)
            with left:
                st.markdown("**Highest**")
                table(rank.head(5), formats, hide_index=True)
            with right:
                st.markdown("**Lowest**")
                table(rank.tail(5).iloc[::-1], formats, hide_index=True)
        else:
            table(rank, formats, hide_index=True)
        st.caption(f"Pooled over {W1_LABEL}; only counties with at least {MIN_BIRTHS} births a year "
                   f"({len(eligible)} of {n_counties} selected), because smaller counties jump around by chance. "
                   "The change column is relative to Poland, whose own fertility fell 16–17% in the same period.")

# --- Trends -------------------------------------------------------------------------
with tabs[1]:
    st.subheader("Poland (not filtered)")
    draw(plots.plot_national_trend, national.assign(tfr=official.reindex(national["year"]).to_numpy()),
                                   list(config.CENSUS_REBASING_YEARS), "census rebasing", config.POLICY_EVENTS,
                                   rate_label="TFR (children per woman, GUS)")
    st.caption("Orange dotted lines are timing markers only (500+ child benefit 2016, extended 2019; COVID-19; "
               "800+ 2024): this chart cannot show whether any of them changed fertility. Census rebasing changes "
               "the population behind the rate, not the count of births.")

    st.subheader(f"Area types — {selection}")
    births_in_area = filtered[filtered["year"] == LAST].groupby("area_type")["births"].sum()
    births_share = births_in_area / births_in_area.sum()
    # an area type is drawn if it has enough counties OR a large part of the selection's births (e.g. Wrocław)
    shown_areas = [a for a in AREAS if counties_in_area.get(a, 0) >= MIN_AREA_COUNTIES
                   or births_share.get(a, 0) >= 0.10]
    hidden_areas = [f"{a.lower()} ({counties_in_area[a]})" for a in AREAS
                    if counties_in_area.get(a, 0) > 0 and a not in shown_areas]
    if shown_areas:
        draw(plots.plot_area_type_trends, area_totals(filtered[filtered["area_type"].isin(shown_areas)]), [CENSUS_BASE],
             total_births=None if is_filtered else nat["births"])
    st.caption((f"Not drawn (fewer than {MIN_AREA_COUNTIES} counties and under 10% of the births): "
                f"{listing(hidden_areas)}. " if hidden_areas else "") +
               ("Shares are of the births in the area types shown. " if is_filtered and len(shown_areas) >= 3 else "") +
               ("A rising share means births fall less there than elsewhere. "
                if not is_filtered or len(shown_areas) >= 3 else "") +
               ("Towards 2019 the registers increasingly missed young people living in the big cities, so the "
                "metro-core SFR before 2020 is too high; compare area types from 2020 on." if "Metro core" in shown_areas
                else "Compare from 2020 on: earlier years sit on older census bases."))

    st.subheader(f"Voivodeships — {selection}")
    per_voiv = filtered.drop_duplicates("county_id")["voivodeship"].value_counts()
    small_voivs = sorted(per_voiv[per_voiv < MIN_AREA_COUNTIES].index, key=plots.polish_sort_key)
    voiv = (filtered[~filtered["voivodeship"].isin(small_voivs)]
            .groupby(["voivodeship", "year"])[["births", "expected_births"]].sum().reset_index()
            .assign(sfr=lambda d: d["births"] / d["expected_births"]))
    if small_voivs:
        st.caption(f"Not drawn, fewer than {MIN_AREA_COUNTIES} selected counties: {listing(small_voivs)}.")
    if voiv["voivodeship"].nunique() <= 1:
        st.info("This comparison needs at least two voivodeships with 3+ selected counties. The counties are on the "
                "Overview map and rankings, their area types in the chart above.")
    else:
        draw(plots.plot_voiv_small_multiples, voiv)
        st.caption(("Only the selected counties in each voivodeship. " if is_filtered else "") +
                   "Each line is relative to Poland in the same year (grey line = 1): a falling line means fertility "
                   "fell faster there than in Poland. Dashed lines = the 2010 and 2020 census rebasings; 2002 starts "
                   "a census base and 2025 is five years into the current one, so the long-run comparison in the "
                   "title carries some registration drift.")

    st.subheader(f"Is the spread between counties widening? — {selection}")
    if n_counties < MIN_COUNTIES or BASE == LAST:
        st.info(f"Not shown: {n_counties} counties selected; the spread needs at least {MIN_COUNTIES}.")
    else:
        draw(plots.plot_distribution, filtered, (BASE, LAST))
        sel = list(selected_ids)
        start_level, relative_change = sfr_w0.reindex(sel), (sfr_w1 / sfr_w0 - 1).reindex(sel)
        r = start_level.corr(relative_change)
        # r > 0: the higher the starting SFR, the higher (less negative) its change → low counties fell further
        cv = {y: filtered.loc[filtered["year"] == y, "sfr"].pipe(lambda v: v.std() / v.mean()) for y in (BASE, LAST)}
        spread = "widened" if cv[LAST] - cv[BASE] >= 0.01 else "narrowed" if cv[BASE] - cv[LAST] >= 0.01 else "unchanged"
        tail = ("counties that started lower fell further" if r > 0.1 else
                "counties that started higher fell further" if r < -0.1 else
                "the change was unrelated to the starting level")
        consistent = (r > 0.1 and spread == "widened") or (r < -0.1 and spread == "narrowed")
        tail += f" (r = {r:+.2f} between the starting SFR and its change)"
        tail += (f", so the gap {spread}." if consistent else
                 f". The spread itself {'is unchanged' if spread == 'unchanged' else 'has ' + spread} "
                 f"(CV {cv[BASE]:.3f} → {cv[LAST]:.3f}).")
        st.caption(f"Coefficient of variation (CV) = spread relative to the level. Between {W0_LABEL} and "
                   f"{W1_LABEL}, {tail} The spread shows the same sawtooth as the correlations: it rose in 2014–19, "
                   f"dropped at the {CENSUS_BASE} rebasing and rose again, so part of the {BASE}–{LAST} widening may be "
                   "registration drift too.")

# --- Why births fell ----------------------------------------------------------------
with tabs[2]:
    periods = {f"{BASE}–{LAST}: by area type (one census base)": BASE}
    if START < BASE:
        periods[f"{START}–{LAST}: since the peak (Poland only)"] = START
    period_start = periods[st.radio("Period", list(periods), horizontal=True, key="decomposition_period")]
    if period_start != BASE:
        parts = decomposition_for(tuple(sorted(metrics["county_id"].unique())), START, LAST, db_modified)
        parts = parts[parts["group"] == "Poland"]
        p = parts.iloc[0]
        pts = {k: p[k] / 100 * p["births_change_pct"] for k in ("share_fertility", "share_women", "share_age_structure")}
        st.markdown(f"**Poland {START}–{LAST}: births {p['births_change_pct']:+.1f}% — lower fertility "
                    f"{pts['share_fertility']:+.1f} points, older women {pts['share_age_structure']:+.1f}, fewer "
                    f"women {pts['share_women']:+.1f}.** This period crosses the 2020 census rebasing. Nationally it "
                    "changed women aged 15–49 by under 1%, so Poland's split holds; area types are not compared here.")
        recent = poland_parts.loc["Poland"]
        st.markdown(f"Over this longer period lower fertility explains {p['share_fertility']:.0f}% of the fall, against "
                    f"{recent['share_fertility']:.0f}% since {BASE}: from {START} to {BASE} the ageing of the large 1980s "
                    "generation and fewer women did more of the work; since then falling fertility dominates.")
        st.caption("Births = women 15–49 × (expected births per woman, given their ages) × (actual ÷ expected); the "
                   f"three parts add up to the {p['births_change_pct']:+.0f}% change. Expected births use the "
                   f"national rates of {START}.")
    elif filtered.loc[filtered["year"] == BASE, "births"].sum() < MIN_DECOMPOSITION_BIRTHS:
        st.warning(f"The selected counties had {filtered.loc[filtered['year'] == BASE, 'births'].sum():,.0f} births in "
                   f"{BASE}: too few for a stable decomposition (at least {MIN_DECOMPOSITION_BIRTHS:,}).")
        parts = None
    else:
        parts = decomposition_for(tuple(sorted(selected_ids)), BASE, LAST, db_modified)
        keep_areas = shown_areas                       # same rule as the Trends tab: 3+ counties or 10%+ of births
        area_parts = parts[parts["group"].isin(keep_areas)]
        area_parts = area_parts.assign(rank=area_parts["group"].map(AREAS.index)).sort_values("rank").drop(columns="rank")
        if is_filtered:
            selected_row = parts[parts["group"] == "Poland"].replace({"group": {"Poland": "Selected counties"}})
            if len(area_parts) == 1:                       # one area type = the selection itself
                area_parts = area_parts.iloc[0:0]
            parts = pd.concat([poland_parts.loc[["Poland"]].reset_index(), selected_row, area_parts])
        else:
            parts = pd.concat([parts[parts["group"] == "Poland"], area_parts])
        points = (parts.set_index("group")[["share_women", "share_age_structure", "share_fertility"]]
                  .mul(parts.set_index("group")["births_change_pct"], axis=0) / 100)
        pl = parts.set_index("group").loc["Poland"]
        line = (f"**Lower fertility took {abs(points.loc['Poland', 'share_fertility']):.0f} of the "
                f"{abs(pl['births_change_pct']):.0f} points by which Poland's births fell.**")
        if is_filtered:
            s = points.loc["Selected counties"]
            change = parts.set_index("group").loc["Selected counties", "births_change_pct"]
            line += (f" Selected counties: births {change:+.0f}% — fertility {s['share_fertility']:+.0f} points, "
                     f"number of women {s['share_women']:+.0f}, ages {s['share_age_structure']:+.0f}.")
        area_points = points.loc[[g for g in AREAS if g in points.index]]
        if len(area_points) > 1:
            fert, wom = area_points["share_fertility"], area_points["share_women"].sort_values(ascending=False)
            fert_text = (f"the fertility part ranges from {fert.max():+.0f} points ({PLURAL[fert.idxmax()]}) to "
                         f"{fert.min():+.0f} ({PLURAL[fert.idxmin()]})")
            women_text = "the number of women: " + ", ".join(f"{PLURAL[a]} {v:+.1f}" for a, v in wom.items())
            more = "more" if fert.max() - fert.min() <= wom.max() - wom.min() else "less"
            ages = area_points["share_age_structure"]
            similar = ages.max() - ages.min() < min(fert.max() - fert.min(), wom.max() - wom.min())
            line += (f" Across area types {fert_text}; {women_text.replace(': ', f' differs {more}: ', 1)} points. "
                     f"The ageing of women takes {'a similar ' if similar else ''}{ages.max():+.0f} to "
                     f"{ages.min():+.0f} points{' everywhere' if similar else ''}.")
        st.markdown(line)
        draw(plots.plot_births_decomposition, parts, BASE, LAST)
        if hidden_areas:
            st.caption(f"Not shown separately (fewer than {MIN_AREA_COUNTIES} counties and under 10% of the births, "
                       f"but included in \"Selected counties\"): {listing(hidden_areas)}.")
    if parts is not None and period_start == BASE:
        st.caption("Births = women 15–49 × (expected births per woman, given their ages) × (actual ÷ expected). "
                   "Each bar splits the % change in births into these three parts; expected births in both years use "
                   f"the national rates of {period_start}. A bar to the right of 0 worked against the fall (e.g. more "
                   "women). The age-structure part is mainly the large 1980s generation moving into its 40s.")
        with st.expander("Table (percentage points of the change in births)"):
            shown_parts = parts.set_index("group")
            out = pd.DataFrame({
                f"Births {period_start}": shown_parts["births_start"].astype(int),
                f"Births {LAST}": shown_parts["births_end"].astype(int),
                "Change %": shown_parts["births_change_pct"],
                **{name: shown_parts[col] / 100 * shown_parts["births_change_pct"] for col, name in
                   (("share_women", "Women"), ("share_age_structure", "Ages"), ("share_fertility", "Fertility"))}})
            table(out.rename_axis("Group").reset_index(),
                  {"Change %": "%+.1f", "Women": "%+.1f", "Ages": "%+.1f", "Fertility": "%+.1f",
                   f"Births {period_start}": "%d", f"Births {LAST}": "%d"}, hide_index=True)

# --- What goes with fertility ---------------------------------------------------------
with tabs[3]:
    assoc_year = st.slider("Year", min_value=years[0], max_value=LAST, value=LAST, key="assoc_year")
    since_rebasing = assoc_year - max(y for y in (years[0],) + tuple(config.CENSUS_REBASING_YEARS) if y <= assoc_year)
    if since_rebasing >= 3:
        st.caption(f"⚠ {assoc_year} is {since_rebasing} years after the last census rebasing. By then the registers "
                   "increasingly missed young people living in the big cities and growing counties and kept emigrants "
                   "registered at home, which moves their position in every correlation (see the chart by year "
                   "below); the years right after a rebasing are the cleanest.")
    in_year = filtered[filtered["year"] == assoc_year]
    if len(in_year) < MIN_COUNTIES:
        st.warning(f"Only {len(in_year)} counties selected: too few for a meaningful correlation "
                   f"(at least {MIN_COUNTIES}).")
    else:
        women = data["women_age"]
        women = women[(women["year"] == assoc_year) & women["county_id"].isin(selected_ids)]
        by_age = women.pivot_table(index="county_id", columns="age_group", values="women")
        young = ((by_age["women_25_29"] + by_age["women_30_34"]) / by_age.sum(axis=1)).rename("share_25_34")
        frame = in_year.merge(young, left_on="county_id", right_index=True)
        candidates = [v for v in VARIABLES if v != "urban_share" and frame[v].notna().sum() >= MIN_COUNTIES]
        missing = [VARIABLES[v].split(" (")[0].lower() for v in VARIABLES if v != "urban_share" and v not in candidates]
        if not candidates or frame["urban_share"].notna().sum() < MIN_COUNTIES:
            st.info(f"Not enough data in {assoc_year}: urban share is published from 2010, unemployment from 2011.")
        else:
            assoc = association_table(frame, candidates, ["urban_share", "share_25_34"])
            cutoff = max(STRONG_R, 1.96 / len(frame) ** 0.5)        # one rule for the text and the chart
            strong = assoc[assoc["controlled"].abs() >= cutoff].sort_values("controlled", key=abs, ascending=False)
            if strong.empty:
                line = (f"**In {assoc_year} no variable has |r| ≥ {cutoff:.2f} with fertility after controls** "
                        f"(strongest: {VARIABLES[assoc['controlled'].abs().idxmax()].split(' (')[0].lower()}, "
                        f"r = {assoc.loc[assoc['controlled'].abs().idxmax(), 'controlled']:+.2f}).")
            else:
                line = (f"**In {assoc_year}, after controlling for urbanisation and the share of women aged 25–34: "
                        + "; ".join(f"{VARIABLES[v].split(' (')[0].lower()} r = {r_:+.2f}"
                                    for v, r_ in strong["controlled"].items()) + ".**")
                if {"dwellings_per_1000", "net_migration"} <= set(strong.index):
                    linked = frame[["dwellings_per_1000", "net_migration"]].corr().iloc[0, 1]
                    line += (f" New housing and in-migration move together (r = {linked:.2f}), so they are largely "
                             "one signal: growing counties.")
            if assoc_year < 2014 and LAST > 2014:
                r_last = filtered[filtered["year"] == LAST][["dwellings_per_1000", "sfr"]].corr().iloc[0, 1]
                inside = {a: g[["dwellings_per_1000", "sfr"]].corr(method="spearman").iloc[0, 1]
                          for a, g in frame.groupby("area_type") if len(g) >= 10}
                r_base = filtered[filtered["year"] == BASE][["dwellings_per_1000", "sfr"]].corr().iloc[0, 1]
                line += (f" Across all counties housing and fertility r = "
                         f"{frame[['dwellings_per_1000', 'sfr']].corr().iloc[0, 1]:+.2f} in {assoc_year}, "
                         f"{r_base:+.2f} in {BASE} and {r_last:+.2f} in {LAST} (plain correlation; see the chart by "
                         "year below).")
                if inside and max(inside.values()) >= 0.2:
                    line += (f" Inside area types the housing link was already there in {assoc_year} (rank "
                             f"correlation up to {max(inside.values()):+.2f}, {PLURAL[max(inside, key=inside.get)]}); "
                             "mixing cities and countryside hid it.")
            if missing:
                line += f" Not published for {assoc_year}: {listing(missing)}."
            st.markdown(line)
            available = [v for v in VARIABLES if frame[v].notna().sum() >= MIN_COUNTIES]
            default = available.index(assoc["controlled"].abs().idxmax())
            x = st.selectbox("Variable for the scatter plot", available, index=default,
                             format_func=VARIABLES.get, key=f"x_var_{assoc_year}")
            usable = frame.dropna(subset=[x, "sfr", "births"])
            if len(usable) < MIN_COUNTIES:
                st.info(f"{VARIABLES[x]} is not published for {assoc_year}.")
            else:
                draw(plots.plot_relationship, filtered, assoc_year, x=x)
                r_plain = usable[[x, "sfr"]].corr().iloc[0, 1]
                r_weighted = weighted_corr(usable[x], usable["sfr"], usable["births"])
                if abs(r_plain) < 0.1 and abs(r_weighted) < 0.2:
                    size_note = "no clear association overall either way"
                elif abs(r_weighted) < abs(r_plain) - 0.05:
                    size_note = "weaker, so the association is weaker among the large counties"
                elif abs(r_weighted) > abs(r_plain) + 0.05 and abs(r_weighted) >= 0.3:
                    size_note = "stronger, so the association is clearer among the large counties"
                elif abs(r_weighted) > abs(r_plain) + 0.05:
                    size_note = "somewhat stronger, but still weak"
                else:
                    size_note = "about the same, so small counties do not drive it"
                st.caption(f"Each county counts once here (r = {plots.format_r(r_plain)}). Weighted by births, "
                           f"r = {plots.format_r(r_weighted)}: {size_note}. "
                           + ("Within area types the title uses rank correlation, which a few extreme counties "
                              "cannot drive. " if len(shown_areas) > 1 else "")
                           + "The highest and the lowest county are named.")
            assoc.index = [VARIABLES[v] for v in assoc.index]
            draw(plots.plot_associations, assoc, assoc_year, n=len(frame), strong=cutoff)
            st.caption("Grey dots: plain correlation; blue: after controls. Associations between counties say "
                       "nothing about individual decisions, the direction can run both ways (families also create "
                       "demand for housing), and neighbouring counties are not independent observations.")
    if n_counties >= MIN_COUNTIES:
        by_year = {}
        for v in ("dwellings_per_1000", "net_migration", "unemployment"):
            by_year[VARIABLES[v].split(" (")[0].split(" per ")[0]] = pd.Series({
                y: g[[v, "sfr"]].corr().iloc[0, 1] for y, g in filtered.groupby("year")
                if g[v].notna().sum() >= MIN_COUNTIES})
        r_years = pd.DataFrame(by_year)
        housing = r_years.iloc[:, 0].dropna()
        dropped = (CENSUS_BASE - 1 in housing and CENSUS_BASE in housing
                   and housing[CENSUS_BASE - 1] - housing[CENSUS_BASE] >= 0.15)
        headline = "**The associations by year** (plain correlation with SFR, selected counties)"
        if dropped:
            after = ("then builds up again" if housing.iloc[-1] > housing[CENSUS_BASE] + 0.05 else
                     "and has not recovered since")
            headline += (f": housing built up before the {CENSUS_BASE} rebasing and dropped at it "
                         f"({housing[CENSUS_BASE - 1]:+.2f} in {CENSUS_BASE - 1} → {housing[CENSUS_BASE]:+.2f}), {after} "
                         f"({housing.iloc[-1]:+.2f} in {LAST}).")
            others = [f"{name.lower()} {series[CENSUS_BASE - 1]:+.2f} → {series[CENSUS_BASE]:+.2f}"
                      for name, series in list(r_years.items())[1:]
                      if CENSUS_BASE - 1 in series and CENSUS_BASE in series
                      and abs(series[CENSUS_BASE - 1]) - abs(series[CENSUS_BASE]) >= 0.1]
            if others:
                headline += f" The others weakened at the rebasing too ({listing(others)})."
        st.markdown(headline if dropped else headline + ".")
        trend_fig = go.Figure()
        for (name, series), colour in zip(r_years.items(), (plots.BLUE, plots.AQUA, plots.ORANGE)):
            trend_fig.add_scatter(x=series.index, y=series.values, name=name, mode="lines+markers",
                                  line={"color": colour})
        for break_year in config.CENSUS_REBASING_YEARS:
            if years[0] < break_year <= LAST:
                trend_fig.add_vline(x=break_year - 0.5, line_dash="dash", line_color=plots.NEUTRAL)
        trend_fig.add_hline(y=0, line_color=plots.NEUTRAL)
        trend_fig.add_vline(x=assoc_year, line_color=plots.INK_2, line_width=1, annotation_text=str(assoc_year),
                            annotation_position="top")
        trend_fig.update_layout(height=320, yaxis_title="Correlation with SFR", font={"size": 14},
                                margin={"l": 10, "r": 10, "t": 30, "b": 10}, legend_title_text="",
                                legend={"orientation": "h", "y": -0.2})
        trend_fig.update_xaxes(tickformat="d", dtick=3, range=[years[0] - 0.5, LAST + 0.5])
        st.plotly_chart(trend_fig, width="stretch")
        st.caption(f"Dashed lines = census rebasings; the thin line marks {assoc_year}. A correlation that grows "
                   f"during a census period and drops at the rebasing, as in {CENSUS_BASE} (the {config.CENSUS_REBASING_YEARS[0]} "
                   "rebasing changed little), is what registration drift produces: newcomers to growing counties often "
                   "register around the time of a birth, and emigrants stay registered while their births happen "
                   "abroad, so measured fertility moves further every year until the census corrects it. Part of any "
                   "rise within a census period may therefore be drift; the year right after a rebasing is the "
                   "cleanest comparison.")

# --- County profile -------------------------------------------------------------------
with tabs[4]:
    labels = sorted(filtered["county"].unique(), key=plots.polish_sort_key)
    pooled_rank = sfr_w1[sfr_w1.index.isin(selected_ids) & (w1_births.reindex(sfr_w1.index) >= MIN_BIRTHS)]
    top_id = pooled_rank.idxmax() if len(pooled_rank) else filtered["county_id"].iloc[0]
    default = labels.index(names_by_id[top_id]) if names_by_id[top_id] in labels else 0
    profile_key = "profile_county" if not is_filtered else f"profile_county_{'|'.join(voivs + areas)}"
    county = st.selectbox("County", labels, index=default, key=profile_key,
                          help=f"Starts with the top of the {W1_LABEL} ranking (highest pooled SFR, {MIN_BIRTHS}+ births a year).")
    one = metrics[metrics["county"] == county].set_index("year").sort_index()
    births_change = (one.loc[LAST, "births"] / one.loc[BASE, "births"] - 1) * 100
    poland_change = (nat.loc[LAST, "births"] / nat.loc[BASE, "births"] - 1) * 100
    sentence = (f"**{county}** — {one['area_type'].iloc[-1].lower()}. Births {BASE}→{LAST}: **{births_change:+.0f}%** "
                f"(Poland {poland_change:+.0f}%). Fertility in {LAST}: **{(one.loc[LAST, 'sfr'] - 1) * 100:+.0f}% vs "
                f"Poland** (age-standardised; {one.loc[BASE, 'sfr']:.2f} in {BASE} → {one.loc[LAST, 'sfr']:.2f}), about "
                f"{one.loc[LAST, 'sfr'] * official[LAST]:.2f} children per woman at Poland's {LAST} TFR.")
    if one["type"].iloc[-1] == "Faster decline":
        sentence += f" Its fertility fell more than 10% faster than Poland's between {W0_LABEL} and {W1_LABEL}."
    st.markdown(sentence)
    if abs(one["rebasing_effect"].iloc[-1]) > 3:
        st.caption(f"The 2021 census changed this county's number of women by {one['rebasing_effect'].iloc[-1]:+.1f} "
                   "points beyond trend in 2020, so values before and after 2020 are on different bases"
                   + (" (before 2020 its fertility is increasingly overstated)." if one["rebasing_effect"].iloc[-1] > 0
                      else " (before 2020 its fertility is increasingly understated)."))
    rest = metrics[(metrics["voivodeship"] == one["voivodeship"].iloc[-1]) & (metrics["county"] != county)]
    voiv_sfr = pooled_sfr(rest, "year", years)               # the rest of the voivodeship, without this county
    fig = go.Figure()
    fig.add_scatter(x=one.index, y=one["sfr"], name=short_name(one["name"].iloc[-1]), mode="lines+markers",
                    line={"color": plots.BLUE})
    fig.add_scatter(x=voiv_sfr.index, y=voiv_sfr.values, name=f"rest of {one['voivodeship'].iloc[-1]}", mode="lines",
                    line={"color": plots.ORANGE})
    fig.add_hline(y=1.0, line_dash="dot", line_color=plots.NEUTRAL)
    for break_year in config.CENSUS_REBASING_YEARS:
        if years[0] < break_year <= LAST:
            fig.add_vline(x=break_year - 0.5, line_dash="dash", line_color=plots.NEUTRAL)
    voiv_name = one["voivodeship"].iloc[-1]
    profile_title = (f"Since {BASE}: {one.loc[BASE, 'sfr']:.2f} → {one.loc[LAST, 'sfr']:.2f}; "
                     f"rest of {voiv_name} {voiv_sfr[BASE]:.2f} → {voiv_sfr[LAST]:.2f}")
    births_since = (one.loc[LAST, "births"] / one["births"].iloc[0] - 1) * 100
    poland_since = (nat.loc[LAST, "births"] / nat["births"].iloc[0] - 1) * 100
    births_index = one["births"] / one["births"].iloc[0] * 100              # indexed to the first year,
    poland_index = nat["births"] / nat["births"].iloc[0] * 100             # like the title
    births_fig = go.Figure()
    births_fig.add_scatter(x=births_index.index, y=births_index.values, name=short_name(one["name"].iloc[-1]),
                           mode="lines+markers", line={"color": plots.BLUE})
    births_fig.add_scatter(x=poland_index.index, y=poland_index.values, name="Poland", mode="lines",
                           line={"color": plots.NEUTRAL})
    for f, title, y_title in ((fig, profile_title, "Age-standardised fertility (SFR)"),
                              (births_fig, f"Births since {years[0]}: {births_since:+.0f}% (Poland {poland_since:+.0f}%)",
                               f"Births ({years[0]} = 100)")):
        f.update_layout(height=360, title=title, yaxis_title=y_title, xaxis_title="", font={"size": 14},
                        margin={"l": 10, "r": 10, "t": 40, "b": 10}, legend_title_text="",
                        legend={"orientation": "h", "y": -0.15})
        f.update_xaxes(tickformat="d", dtick=4, range=[years[0] - 0.5, LAST + 0.5])
    left, right = st.columns(2)
    left.plotly_chart(fig, width="stretch")
    right.plotly_chart(births_fig, width="stretch")
    st.caption("Left: blue = this county, orange = the rest of its voivodeship, dotted line = Poland (1.0), dashed "
               "lines = the 2010 and 2020 census rebasings (values drift further from reality the longer after a "
               "rebasing). Right: births are counts, "
               "not affected by rebasing.")
    with st.expander("All years"):
        cols = {"births": ("Births", "{:,.0f}"), "gfr": ("GFR", "{:.1f}"), "sfr": ("SFR", "{:.2f}"),
                "tfr_gus": ("TFR (age-std.)", "{:.2f}"), "wage_index": ("Average wage (PL = 100)", "{:.0f}"),
                "unemployment": ("Unemployment %", "{:.1f}"), "dwellings_per_1000": ("Dwellings /1000", "{:.1f}"),
                "net_migration": ("Net migration /1000", "{:.1f}"),
                "nursery_places_per_100": ("Nursery /100", "{:.1f}")}
        one = one.assign(tfr_gus=one["sfr"] * official.reindex(one.index))     # SFR × Poland's TFR (GUS)
        profile = pd.DataFrame({name: one[col].map(lambda v, f=fmt: "–" if pd.isna(v) else f.format(v))
                                for col, (name, fmt) in cols.items()})
        profile.index = profile.index.astype(str)
        profile.index.name = "Year"
        st.dataframe(profile, width="stretch")
        st.caption("– = not published for that year (net migration from 2003, unemployment from 2011, nurseries "
                   "from 2014) or confidential (net migration 2015).")

# --- Data quality ---------------------------------------------------------------------
with tabs[5]:
    rho = (data["validation"].groupby("year").apply(
        lambda g: pd.Series({"Age-standardised (SFR)": g[["sfr", "tfr"]].corr(method="spearman").iloc[0, 1],
                             "Crude (GFR)": g[["gfr", "tfr"]].corr(method="spearman").iloc[0, 1]}),
        include_groups=False))
    gfr_rho = rho["Crude (GFR)"]
    before = gfr_rho[gfr_rho.index < CENSUS_BASE]
    st.subheader(f"Why the age-standardised measure: the crude GFR's ranking of regions breaks at the 2020 rebasing "
                 f"({before.iloc[-1]:.2f} → {gfr_rho.loc[CENSUS_BASE]:.2f}); the SFR stays at "
                 f"{rho['Age-standardised (SFR)'].min():.2f} or more"
                 if CENSUS_BASE in gfr_rho.index and len(before) else
                 "Why the age-standardised measure")
    rho_fig = go.Figure()
    for name, colour in (("Age-standardised (SFR)", plots.BLUE), ("Crude (GFR)", plots.ORANGE)):
        rho_fig.add_scatter(x=rho.index, y=rho[name], name=name, mode="lines+markers", line={"color": colour})
    for break_year in config.CENSUS_REBASING_YEARS:
        if years[0] < break_year <= LAST:
            rho_fig.add_vline(x=break_year - 0.5, line_dash="dash", line_color=plots.NEUTRAL)
    rho_fig.update_layout(height=340, yaxis_title="Rank correlation with official TFR", font={"size": 14},
                          margin={"l": 10, "r": 10, "t": 10, "b": 10}, legend_title_text="")
    rho_fig.update_xaxes(tickformat="d", dtick=2, range=[years[0] - 0.5, LAST + 0.5])
    st.plotly_chart(rho_fig, width="stretch")
    st.caption("GUS publishes the official TFR only for the 73 subregions (NUTS 3), not for counties, so the check "
               "ranks subregions: our counties are summed into them. Dashed lines = census rebasing (2010, 2020). "
               + (f"The crude GFR's agreement erodes steadily from {gfr_rho.iloc[0]:.2f} ({gfr_rho.index[0]}) to "
                  f"{before.min():.2f} ({before.idxmin()}), is back at {gfr_rho.loc[2018]:.2f} by 2018, and then drops in one step in 2020, when the "
                  "census " if len(before) > 1 else "The crude GFR's agreement drops when the census ") +
               "re-based the population and changed big-city age structures. This is a "
               "consistency check on the same GUS data, not independent validation.")

    st.subheader("Census rebasing 2020")
    st.markdown("When GUS re-based the population on the 2021 census, the number of women aged 15–49 jumped in "
                "some counties. *Census effect* = the extra % change in 2020 beyond the county's usual yearly trend.")
    effect = metrics[metrics["year"] == LAST].drop_duplicates("county_id").sort_values("rebasing_effect")
    effect_table = effect[["county", "rebasing_effect"]].rename(columns={"county": "County",
                                                                         "rebasing_effect": "Census effect %"})
    left, right = st.columns(2)
    with left:
        st.markdown("**Census found fewer women 15–49 (emigration)** — all of Poland")
        table(effect_table.head(6), {"Census effect %": "%+.1f"}, hide_index=True)
    with right:
        st.markdown("**Census found more women 15–49 (big cities and their suburbs)** — all of Poland")
        table(effect_table.tail(6).iloc[::-1], {"Census effect %": "%+.1f"}, hide_index=True)
    st.caption("Changes across 2020 compare different population bases, so county and area comparisons in this app "
               "start in 2020.")

    st.subheader("Data availability")
    availability = availability_summary(metrics, list(SOURCES)).set_index("variable")
    flagged = data["missing"].groupby("variable")["n"].sum()
    complete = [SOURCES[v] for v, row in availability.iterrows()
                if row["available"].startswith(str(years[0])) and row["gaps"] == "none"]
    later = [f"{SOURCES[v]} from {row['available'][:4]}" for v, row in availability.iterrows()
             if not row["available"].startswith(str(years[0]))]
    gaps = [f"{SOURCES[v]}: {row['gaps']}" for v, row in availability.iterrows() if row["gaps"] != "none"]
    st.markdown(f"- **Complete for all {metrics['county_id'].nunique()} counties and all years:** "
                f"{listing(complete) if complete else 'none'}.\n"
                + (f"- **Start later** (not published earlier at county level): {listing(later)}.\n" if later else "")
                + (f"- **Gaps:** {'; '.join(gaps)}.\n" if gaps else "")
                + (f"- **Flagged confidential by GUS** (kept missing, never 0), counted over the 380 units GUS "
                   f"publishes before Wałbrzych is merged: "
                   f"{listing([f'{SOURCES.get(v, v)} {n} values' for v, n in flagged.items()])}.\n"
                   if len(flagged) else ""))
    with st.expander("Territorial changes and unusual jumps"):
        st.markdown("Wałbrzych city was a city county until 2002, part of Powiat wałbrzyski in 2003–2012 and a "
                    "city county again from 2013. It is counted with Powiat wałbrzyski in all years, so the map has "
                    "380 areas but the analysis 379 counties.")
        table(data["unit_map"].query("reason != 'unchanged'")[["original_name", "reason"]]
              .rename(columns={"original_name": "Unit as published", "reason": "Treatment"}), hide_index=True)
        jumps, transfers, relative = unusual_jumps(db_modified)
        st.markdown("**Births jumped by more than 30% in one year** (small counties, kept as published)")
        table(jumps, hide_index=True)
        st.markdown("**Women 15–49 jumped by more than 10% outside census years** — most likely a municipality "
                    "moved between counties (e.g. Zielona Góra absorbed its rural municipality in 2015); kept as "
                    "published")
        table(transfers, hide_index=True)
        st.markdown("**Births broke away from Poland's trend beyond chance** (|z| ≥ 4.5 against the national change, "
                    "about a 5% level across all county-years). Zielona Góra 2015 is the municipality transfer above; "
                    "Rzeszów 2024 (+11% while Poland fell 8%, its women flat) stays unexplained and lifts its SFR from "
                    "1.01 to 1.22; several big cities show births rising faster than Poland's in growth years.")
        table(relative, hide_index=True)

# --- About ----------------------------------------------------------------------------
with tabs[6]:
    top_voivs = listing(list(voiv_last.index[:2]))
    bottom_voivs = listing(list(voiv_last.index[-2:][::-1]))
    st.markdown(f"""
**Question.** Across Poland's {metrics['county_id'].nunique()} counties, where is fertility holding up or collapsing,
and which local conditions are *associated* with it ({years[0]}–{LAST})?

**Short answer.** Nowhere is it holding up in absolute terms: between {W0_LABEL} and {W1_LABEL} age-adjusted
fertility fell in {'every county' if n_fell == n_total else f'{n_fell} of {n_total} counties'} (median
{abs(tfr_change.median()):.0f}%).
Relative to Poland it is highest in {top_voivs} and in the suburban rings of the big cities, and lowest in
{bottom_voivs} and in the big cities themselves. It is falling further in Upper Silesia, Warmia, Kujawy and Lower
Silesia, and holding up best in Małopolska, Mazowsze, the Łódź region, Podlasie and Opole. Births fall least in the suburban rings, the only area type
gaining women of childbearing age. In {LAST} higher fertility goes with new housing and in-migration and lower
fertility with unemployment (the housing and unemployment links mainly among small and medium counties); these
correlations built up before the 2020 rebasing and dropped at it, so part of them is registration drift. Wage levels show no association overall; inside the
metro cores higher wages go with lower fertility in every year since {BASE}, and inside the suburban rings with
higher fertility in {LAST - 1}–{LAST}.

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
- Each county counts once in the correlations; weighted by births, the housing and unemployment associations are
  weaker in 2020–25 (net migration's is not). Before 2020 registration drift inflates the weighted values.
- Registration drift: between censuses the registered population drifts from reality, which may inflate the
  2020–25 divergence between counties; the next census will tell.
- The 2020 census rebasing changed women aged 15–49 by −9% to +13.5% in single counties (the 2010 one far less); changes are
  compared from 2020 onward. Between censuses, the registered population lags behind real moves.
- Lower fertility "at each age" partly reflects births postponed to later ages, not only fewer children overall.
- Territorial changes: Wałbrzych harmonised; smaller municipality transfers only flagged.
- Small counties have noisy year-to-year values; rankings use counties with 300+ births a year.
""")
