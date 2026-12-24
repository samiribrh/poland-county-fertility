"""Dashboard tab: County profile — one county against Poland and the rest of its voivodeship."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.context import Context
from dashboard.helpers import pooled_sfr, short_name
from dashboard.settings import MIN_BIRTHS
from src import config, plots

TABLE_COLUMNS = {  # column → (heading, number format)
    "births": ("Births", "{:,.0f}"), "gfr": ("GFR", "{:.1f}"), "sfr": ("SFR", "{:.2f}"),
    "tfr_gus": ("TFR (age-std.)", "{:.2f}"), "wage_index": ("Average wage (PL = 100)", "{:.0f}"),
    "unemployment": ("Unemployment %", "{:.1f}"), "dwellings_per_1000": ("Dwellings /1000", "{:.1f}"),
    "net_migration": ("Net migration /1000", "{:.1f}"), "nursery_places_per_100": ("Nursery /100", "{:.1f}"),
}


def render(ctx: Context) -> None:
    county = _choose_county(ctx)
    one = ctx.metrics[ctx.metrics["county"] == county].set_index("year").sort_index()
    st.markdown(_summary(ctx, county, one))
    effect = one["rebasing_effect"].iloc[-1]
    if abs(effect) > 3:
        direction = "overstated" if effect > 0 else "understated"
        st.caption(f"The 2021 census changed this county's number of women by {effect:+.1f} points beyond trend in "
                   "2020, so values before and after 2020 are on different bases (before 2020 its fertility is "
                   f"increasingly {direction}).")
    left, right = st.columns(2)
    left.plotly_chart(_fertility_chart(ctx, county, one), width="stretch")
    right.plotly_chart(_births_chart(ctx, one), width="stretch")
    st.caption("Left: blue = this county, orange = the rest of its voivodeship, dotted line = Poland (1.0), dashed "
               "lines = the 2010 and 2020 census rebasings (values drift further from reality the longer after a "
               "rebasing). Right: births are counts, not affected by rebasing.")
    with st.expander("All years"):
        st.dataframe(_all_years(ctx, one), width="stretch")
        st.caption("– = not published for that year (net migration from 2003, unemployment from 2011, nurseries "
                   "from 2014) or confidential (net migration 2015).")


def _choose_county(ctx: Context) -> str:
    """County selector; starts with the top of the pooled ranking (counties with 300+ births a year)."""
    labels = sorted(ctx.filtered["county"].unique(), key=plots.polish_sort_key)
    ranked = ctx.sfr_w1[ctx.sfr_w1.index.isin(ctx.selected_ids)
                        & (ctx.w1_births.reindex(ctx.sfr_w1.index) >= MIN_BIRTHS)]
    top = ctx.names_by_id[ranked.idxmax() if len(ranked) else ctx.filtered["county_id"].iloc[0]]
    key = "profile_county" if not ctx.is_filtered else f"profile_county_{'|'.join(ctx.voivs + ctx.areas)}"
    return st.selectbox("County", labels, index=labels.index(top) if top in labels else 0, key=key,
                        help=f"Starts with the top of the {ctx.w1_label} ranking (highest pooled SFR, "
                             f"{MIN_BIRTHS}+ births a year).")


def _summary(ctx: Context, county: str, one: pd.DataFrame) -> str:
    births_change = (one.loc[ctx.last, "births"] / one.loc[ctx.base, "births"] - 1) * 100
    poland_change = (ctx.nat.loc[ctx.last, "births"] / ctx.nat.loc[ctx.base, "births"] - 1) * 100
    sfr_then, sfr_now = one.loc[ctx.base, "sfr"], one.loc[ctx.last, "sfr"]
    text = (f"**{county}** — {one['area_type'].iloc[-1].lower()}. Births {ctx.base}→{ctx.last}: "
            f"**{births_change:+.0f}%** (Poland {poland_change:+.0f}%). Fertility in {ctx.last}: "
            f"**{(sfr_now - 1) * 100:+.0f}% vs Poland** (age-standardised; {sfr_then:.2f} in {ctx.base} → "
            f"{sfr_now:.2f}), about {sfr_now * ctx.official[ctx.last]:.2f} children per woman at Poland's "
            f"{ctx.last} TFR.")
    if one["type"].iloc[-1] == "Faster decline":
        text += f" Its fertility fell more than 10% faster than Poland's between {ctx.w0_label} and {ctx.w1_label}."
    return text


def _style(fig: go.Figure, ctx: Context, title: str, y_title: str) -> go.Figure:
    fig.update_layout(height=360, title=title, yaxis_title=y_title, xaxis_title="", font={"size": 14},
                      margin={"l": 10, "r": 10, "t": 40, "b": 10}, legend_title_text="",
                      legend={"orientation": "h", "y": -0.15})
    fig.update_xaxes(tickformat="d", dtick=4, range=[ctx.years[0] - 0.5, ctx.last + 0.5])
    return fig


def _fertility_chart(ctx: Context, county: str, one: pd.DataFrame) -> go.Figure:
    voivodeship = one["voivodeship"].iloc[-1]
    rest = ctx.metrics[(ctx.metrics["voivodeship"] == voivodeship) & (ctx.metrics["county"] != county)]
    rest_sfr = pooled_sfr(rest, "year", ctx.years)            # the rest of the voivodeship, without this county
    fig = go.Figure()
    fig.add_scatter(x=one.index, y=one["sfr"], name=short_name(one["name"].iloc[-1]), mode="lines+markers",
                    line={"color": plots.BLUE})
    fig.add_scatter(x=rest_sfr.index, y=rest_sfr.values, name=f"rest of {voivodeship}", mode="lines",
                    line={"color": plots.ORANGE})
    fig.add_hline(y=1.0, line_dash="dot", line_color=plots.NEUTRAL)
    for break_year in config.CENSUS_REBASING_YEARS:
        if ctx.years[0] < break_year <= ctx.last:
            fig.add_vline(x=break_year - 0.5, line_dash="dash", line_color=plots.NEUTRAL)
    title = (f"Since {ctx.base}: {one.loc[ctx.base, 'sfr']:.2f} → {one.loc[ctx.last, 'sfr']:.2f}; rest of "
             f"{voivodeship} {rest_sfr[ctx.base]:.2f} → {rest_sfr[ctx.last]:.2f}")
    return _style(fig, ctx, title, "Age-standardised fertility (SFR)")


def _births_chart(ctx: Context, one: pd.DataFrame) -> go.Figure:
    """Births indexed to the first year (= 100), against Poland."""
    county_index = one["births"] / one["births"].iloc[0] * 100
    poland_index = ctx.nat["births"] / ctx.nat["births"].iloc[0] * 100
    fig = go.Figure()
    fig.add_scatter(x=county_index.index, y=county_index.values, name=short_name(one["name"].iloc[-1]),
                    mode="lines+markers", line={"color": plots.BLUE})
    fig.add_scatter(x=poland_index.index, y=poland_index.values, name="Poland", mode="lines",
                    line={"color": plots.NEUTRAL})
    title = (f"Births since {ctx.years[0]}: {county_index.iloc[-1] - 100:+.0f}% "
             f"(Poland {poland_index.iloc[-1] - 100:+.0f}%)")
    return _style(fig, ctx, title, f"Births ({ctx.years[0]} = 100)")


def _all_years(ctx: Context, one: pd.DataFrame) -> pd.DataFrame:
    """Every variable for every year, formatted; '–' where GUS publishes nothing."""
    one = one.assign(tfr_gus=one["sfr"] * ctx.official.reindex(one.index))      # SFR × Poland's TFR (GUS)
    table = pd.DataFrame({heading: one[column].map(lambda v, f=fmt: "–" if pd.isna(v) else f.format(v))
                          for column, (heading, fmt) in TABLE_COLUMNS.items()})
    table.index = table.index.astype(str)
    table.index.name = "Year"
    return table
