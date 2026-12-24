"""Dashboard tab: What goes with fertility — correlations across counties for a chosen year, a scatter plot,
raw vs controlled associations, and the associations year by year (with the census rebasings)."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.context import Context
from dashboard.helpers import draw, listing, weighted_corr
from dashboard.settings import CENSUS_BASE, MIN_COUNTIES, PLURAL, STRONG_R, VARIABLES
from src import config, plots
from src.metrics import association_table

CONTROLS = ["urban_share", "share_25_34"]
EXPLANATORY = [v for v in VARIABLES if v != "urban_share"]


def short_label(variable: str) -> str:
    """'New dwellings per 1000 people' → 'new dwellings per 1000 people' (no unit in brackets)."""
    return VARIABLES[variable].split(" (")[0].lower()


def render(ctx: Context) -> None:
    year = st.slider("Year", min_value=ctx.years[0], max_value=ctx.last, value=ctx.last, key="assoc_year")
    _drift_warning(year, ctx.years[0])
    in_year = ctx.filtered[ctx.filtered["year"] == year]
    if len(in_year) < MIN_COUNTIES:
        st.warning(f"Only {len(in_year)} counties selected: too few for a meaningful correlation "
                   f"(at least {MIN_COUNTIES}).")
    else:
        _year_view(ctx, year, with_young_share(ctx, in_year, year))
    if ctx.n_counties >= MIN_COUNTIES:
        _by_year(ctx, year)


def _drift_warning(year: int, first_year: int) -> None:
    since_rebasing = year - max(y for y in (first_year, *config.CENSUS_REBASING_YEARS) if y <= year)
    if since_rebasing >= 3:
        st.caption(f"⚠ {year} is {since_rebasing} years after the last census rebasing. By then the registers "
                   "increasingly missed young people living in the big cities and growing counties and kept emigrants "
                   "registered at home, which moves their position in every correlation (see the chart by year "
                   "below); the years right after a rebasing are the cleanest.")


def with_young_share(ctx: Context, in_year: pd.DataFrame, year: int) -> pd.DataFrame:
    """The counties of ``in_year`` plus the share of their women 15–49 aged 25–34 (a control)."""
    women = ctx.tables["women_age"]
    women = women[(women["year"] == year) & women["county_id"].isin(in_year["county_id"])]
    by_age = women.pivot_table(index="county_id", columns="age_group", values="women")
    young = ((by_age["women_25_29"] + by_age["women_30_34"]) / by_age.sum(axis=1)).rename("share_25_34")
    return in_year.merge(young, left_on="county_id", right_index=True)


def _year_view(ctx: Context, year: int, frame: pd.DataFrame) -> None:
    candidates = [v for v in EXPLANATORY if frame[v].notna().sum() >= MIN_COUNTIES]
    if not candidates or frame["urban_share"].notna().sum() < MIN_COUNTIES:
        st.info(f"Not enough data in {year}: urban share is published from 2010, unemployment from 2011.")
        return
    assoc = association_table(frame, candidates, CONTROLS)
    cutoff = max(STRONG_R, 1.96 / len(frame) ** 0.5)          # one rule for the text and the chart
    missing = [short_label(v) for v in EXPLANATORY if v not in candidates]
    st.markdown(_headline(ctx, year, frame, assoc, cutoff, missing))
    _scatter(ctx, year, frame, assoc)
    assoc.index = [VARIABLES[v] for v in assoc.index]
    draw(plots.plot_associations, assoc, year, n=len(frame), strong=cutoff)
    st.caption("Grey dots: plain correlation; blue: after controls. Associations between counties say nothing "
               "about individual decisions, the direction can run both ways (families also create demand for "
               "housing), and neighbouring counties are not independent observations.")


def _headline(ctx: Context, year: int, frame: pd.DataFrame, assoc: pd.DataFrame, cutoff: float,
              missing: list[str]) -> str:
    strong = assoc[assoc["controlled"].abs() >= cutoff].sort_values("controlled", key=abs, ascending=False)
    if strong.empty:
        top = assoc["controlled"].abs().idxmax()
        line = (f"**In {year} no variable has |r| ≥ {cutoff:.2f} with fertility after controls** "
                f"(strongest: {short_label(top)}, r = {assoc.loc[top, 'controlled']:+.2f}).")
    else:
        line = (f"**In {year}, after controlling for urbanisation and the share of women aged 25–34: "
                + "; ".join(f"{short_label(v)} r = {r:+.2f}" for v, r in strong["controlled"].items()) + ".**")
        if {"dwellings_per_1000", "net_migration"} <= set(strong.index):
            linked = frame[["dwellings_per_1000", "net_migration"]].corr().iloc[0, 1]
            line += (f" New housing and in-migration move together (r = {linked:.2f}), so they are largely one "
                     "signal: growing counties.")
    if year < 2014 < ctx.last:
        line += _early_years(ctx, year, frame)
    if missing:
        line += f" Not published for {year}: {listing(missing)}."
    return line


def _early_years(ctx: Context, year: int, frame: pd.DataFrame) -> str:
    """Before the mid-2010s the overall housing link was weak; inside area types it was already there."""
    def housing_r(df: pd.DataFrame) -> float:
        return df[["dwellings_per_1000", "sfr"]].corr().iloc[0, 1]

    r_base = housing_r(ctx.filtered[ctx.filtered["year"] == ctx.base])
    r_last = housing_r(ctx.filtered[ctx.filtered["year"] == ctx.last])
    text = (f" Across all counties housing and fertility r = {housing_r(frame):+.2f} in {year}, {r_base:+.2f} in "
            f"{ctx.base} and {r_last:+.2f} in {ctx.last} (plain correlation; see the chart by year below).")
    inside = {area: group[["dwellings_per_1000", "sfr"]].corr(method="spearman").iloc[0, 1]
              for area, group in frame.groupby("area_type") if len(group) >= 10}
    if inside and max(inside.values()) >= 0.2:
        best = max(inside, key=inside.get)
        text += (f" Inside area types the housing link was already there in {year} (rank correlation up to "
                 f"{inside[best]:+.2f}, {PLURAL[best]}); mixing cities and countryside hid it.")
    return text


def _scatter(ctx: Context, year: int, frame: pd.DataFrame, assoc: pd.DataFrame) -> None:
    available = [v for v in VARIABLES if frame[v].notna().sum() >= MIN_COUNTIES]
    x = st.selectbox("Variable for the scatter plot", available,
                     index=available.index(assoc["controlled"].abs().idxmax()),
                     format_func=VARIABLES.get, key=f"x_var_{year}")
    usable = frame.dropna(subset=[x, "sfr", "births"])
    if len(usable) < MIN_COUNTIES:
        st.info(f"{VARIABLES[x]} is not published for {year}.")
        return
    draw(plots.plot_relationship, ctx.filtered, year, x=x)
    r_plain = usable[[x, "sfr"]].corr().iloc[0, 1]
    r_weighted = weighted_corr(usable[x], usable["sfr"], usable["births"])
    within = ("Within area types the title uses rank correlation, which a few extreme counties cannot drive. "
              if len(ctx.shown_areas) > 1 else "")
    st.caption(f"Each county counts once here (r = {plots.format_r(r_plain)}). Weighted by births, "
               f"r = {plots.format_r(r_weighted)}: {size_note(r_plain, r_weighted)}. {within}"
               "The highest and the lowest county are named.")


def size_note(r_plain: float, r_weighted: float) -> str:
    """What the births-weighted correlation says about large vs small counties."""
    if abs(r_plain) < 0.1 and abs(r_weighted) < 0.2:
        return "no clear association overall either way"
    if abs(r_weighted) < abs(r_plain) - 0.05:
        return "weaker, so the association is weaker among the large counties"
    if abs(r_weighted) > abs(r_plain) + 0.05:
        return ("stronger, so the association is clearer among the large counties" if abs(r_weighted) >= 0.3
                else "somewhat stronger, but still weak")
    return "about the same, so small counties do not drive it"


# --- Associations year by year ----------------------------------------------------------------
def correlations_by_year(filtered: pd.DataFrame) -> pd.DataFrame:
    """Plain correlation of housing, net migration and unemployment with SFR in every year with enough data."""
    columns = {}
    for variable in ("dwellings_per_1000", "net_migration", "unemployment"):
        name = VARIABLES[variable].split(" (")[0].split(" per ")[0]
        columns[name] = pd.Series({year: group[[variable, "sfr"]].corr().iloc[0, 1]
                                   for year, group in filtered.groupby("year")
                                   if group[variable].notna().sum() >= MIN_COUNTIES})
    return pd.DataFrame(columns)


def _by_year(ctx: Context, year: int) -> None:
    r_years = correlations_by_year(ctx.filtered)
    st.markdown(_by_year_headline(ctx, r_years))
    fig = go.Figure()
    for (name, series), colour in zip(r_years.items(), (plots.BLUE, plots.AQUA, plots.ORANGE), strict=True):
        fig.add_scatter(x=series.index, y=series.values, name=name, mode="lines+markers", line={"color": colour})
    for break_year in config.CENSUS_REBASING_YEARS:
        if ctx.years[0] < break_year <= ctx.last:
            fig.add_vline(x=break_year - 0.5, line_dash="dash", line_color=plots.NEUTRAL)
    fig.add_hline(y=0, line_color=plots.NEUTRAL)
    fig.add_vline(x=year, line_color=plots.INK_2, line_width=1, annotation_text=str(year), annotation_position="top")
    fig.update_layout(height=320, yaxis_title="Correlation with SFR", font={"size": 14},
                      margin={"l": 10, "r": 10, "t": 30, "b": 10}, legend_title_text="",
                      legend={"orientation": "h", "y": -0.2})
    fig.update_xaxes(tickformat="d", dtick=3, range=[ctx.years[0] - 0.5, ctx.last + 0.5])
    st.plotly_chart(fig, width="stretch")
    st.caption(f"Dashed lines = census rebasings; the thin line marks {year}. A correlation that grows during a "
               f"census period and drops at the rebasing, as in {CENSUS_BASE} (the "
               f"{config.CENSUS_REBASING_YEARS[0]} rebasing changed little), is what registration drift produces: "
               "newcomers to growing counties often register around the time of a birth, and emigrants stay "
               "registered while their births happen abroad, so measured fertility moves further every year until "
               "the census corrects it. Part of any rise within a census period may therefore be drift; the year "
               "right after a rebasing is the cleanest comparison.")


def _by_year_headline(ctx: Context, r_years: pd.DataFrame) -> str:
    headline = "**The associations by year** (plain correlation with SFR, selected counties)"
    housing = r_years.iloc[:, 0].dropna()
    before, at = CENSUS_BASE - 1, CENSUS_BASE
    if not (before in housing and at in housing and housing[before] - housing[at] >= 0.15):
        return headline + "."
    after = ("then builds up again" if housing.iloc[-1] > housing[at] + 0.05 else "and has not recovered since")
    headline += (f": housing built up before the {at} rebasing and dropped at it ({housing[before]:+.2f} in "
                 f"{before} → {housing[at]:+.2f}), {after} ({housing.iloc[-1]:+.2f} in {ctx.last}).")
    others = [f"{name.lower()} {series[before]:+.2f} → {series[at]:+.2f}"
              for name, series in list(r_years.items())[1:]
              if before in series and at in series and abs(series[before]) - abs(series[at]) >= 0.1]
    if others:
        headline += f" The others weakened at the rebasing too ({listing(others)})."
    return headline
