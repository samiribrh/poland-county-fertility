"""Dashboard tab: Data quality — why the age-standardised measure, the 2020 census rebasing, data availability,
territorial changes and unusual jumps."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.context import Context
from dashboard.helpers import listing, table
from dashboard.settings import CENSUS_BASE, SOURCES
from src import config, plots
from src.transform import availability_summary

SFR, GFR = "Age-standardised (SFR)", "Crude (GFR)"


def render(ctx: Context) -> None:
    _consistency_check(ctx)
    _census_rebasing(ctx)
    _availability(ctx)
    with st.expander("Territorial changes and unusual jumps"):
        _changes_and_jumps(ctx)


def rank_agreement(validation: pd.DataFrame) -> pd.DataFrame:
    """Spearman rank correlation of SFR and of GFR with the official TFR of the 73 subregions, per year."""
    return validation.groupby("year").apply(
        lambda g: pd.Series({SFR: g[["sfr", "tfr"]].corr(method="spearman").iloc[0, 1],
                             GFR: g[["gfr", "tfr"]].corr(method="spearman").iloc[0, 1]}), include_groups=False)


def _consistency_check(ctx: Context) -> None:
    rho = rank_agreement(ctx.tables["validation"])
    gfr = rho[GFR]
    before = gfr[gfr.index < CENSUS_BASE]
    if CENSUS_BASE in gfr.index and len(before):
        st.subheader(f"Why the age-standardised measure: the crude GFR's ranking of regions breaks at the 2020 "
                     f"rebasing ({before.iloc[-1]:.2f} → {gfr[CENSUS_BASE]:.2f}); the SFR stays at "
                     f"{rho[SFR].min():.2f} or more")
    else:
        st.subheader("Why the age-standardised measure")
    fig = go.Figure()
    for name, colour in ((SFR, plots.BLUE), (GFR, plots.ORANGE)):
        fig.add_scatter(x=rho.index, y=rho[name], name=name, mode="lines+markers", line={"color": colour})
    for break_year in config.CENSUS_REBASING_YEARS:
        if ctx.years[0] < break_year <= ctx.last:
            fig.add_vline(x=break_year - 0.5, line_dash="dash", line_color=plots.NEUTRAL)
    fig.update_layout(height=340, yaxis_title="Rank correlation with official TFR", font={"size": 14},
                      margin={"l": 10, "r": 10, "t": 10, "b": 10}, legend_title_text="")
    fig.update_xaxes(tickformat="d", dtick=2, range=[ctx.years[0] - 0.5, ctx.last + 0.5])
    st.plotly_chart(fig, width="stretch")
    if len(before) > 1:
        low_year = before.idxmin()
        recovery = before.loc[low_year:]
        path = (f"The crude GFR's agreement erodes from {before.iloc[0]:.2f} ({before.index[0]}) to "
                f"{before.min():.2f} ({low_year}), is back at {recovery.max():.2f} by {recovery.idxmax()}, and then "
                "drops in one step in 2020, when the census ")
    else:
        path = "The crude GFR's agreement drops when the census "
    st.caption("GUS publishes the official TFR only for the 73 subregions (NUTS 3), not for counties, so the check "
               "ranks subregions: our counties are summed into them. Dashed lines = census rebasing (2010, 2020). "
               f"{path}re-based the population and changed big-city age structures. This is a consistency check on "
               "the same GUS data, not independent validation.")


def _census_rebasing(ctx: Context) -> None:
    st.subheader("Census rebasing 2020")
    st.markdown("When GUS re-based the population on the 2021 census, the number of women aged 15–49 jumped in "
                "some counties. *Census effect* = the extra % change in 2020 beyond the county's usual yearly trend.")
    latest = ctx.metrics[ctx.metrics["year"] == ctx.last].drop_duplicates("county_id").sort_values("rebasing_effect")
    effect = latest[["county", "rebasing_effect"]].rename(columns={"county": "County",
                                                                   "rebasing_effect": "Census effect %"})
    left, right = st.columns(2)
    with left:
        st.markdown("**Census found fewer women 15–49 (emigration)** — all of Poland")
        table(effect.head(6), {"Census effect %": "%+.1f"}, hide_index=True)
    with right:
        st.markdown("**Census found more women 15–49 (big cities and their suburbs)** — all of Poland")
        table(effect.tail(6).iloc[::-1], {"Census effect %": "%+.1f"}, hide_index=True)
    st.caption("Changes across 2020 compare different population bases, so county and area comparisons in this app "
               "start in 2020.")


def _availability(ctx: Context) -> None:
    st.subheader("Data availability")
    availability = availability_summary(ctx.metrics, list(SOURCES)).set_index("variable")
    first = str(ctx.years[0])
    complete = [SOURCES[v] for v, row in availability.iterrows()
                if row["available"].startswith(first) and row["gaps"] == "none"]
    later = [f"{SOURCES[v]} from {row['available'][:4]}" for v, row in availability.iterrows()
             if not row["available"].startswith(first)]
    gaps = [f"{SOURCES[v]}: {row['gaps']}" for v, row in availability.iterrows() if row["gaps"] != "none"]
    flagged = ctx.tables["missing"].groupby("variable")["n"].sum()
    lines = [f"**Complete for all {ctx.metrics['county_id'].nunique()} counties and all years:** "
             f"{listing(complete) if complete else 'none'}."]
    if later:
        lines.append(f"**Start later** (not published earlier at county level): {listing(later)}.")
    if gaps:
        lines.append(f"**Gaps:** {'; '.join(gaps)}.")
    if len(flagged):
        values = listing([f"{SOURCES.get(v, v)} {n} values" for v, n in flagged.items()])
        lines.append("**Flagged confidential by GUS** (kept missing, never 0), counted over the 380 units GUS "
                     f"publishes before Wałbrzych is merged: {values}.")
    st.markdown("\n".join(f"- {line}" for line in lines))


def _changes_and_jumps(ctx: Context) -> None:
    st.markdown("Wałbrzych city was a city county until 2002, part of Powiat wałbrzyski in 2003–2012 and a city "
                "county again from 2013. It is counted with Powiat wałbrzyski in all years, so the map has 380 areas "
                "but the analysis 379 counties.")
    changed = ctx.tables["unit_map"].query("reason != 'unchanged'")
    table(changed[["original_name", "reason"]].rename(columns={"original_name": "Unit as published",
                                                               "reason": "Treatment"}), hide_index=True)
    jumps, transfers, breaks = ctx.unusual_jumps()
    st.markdown("**Births jumped by more than 30% in one year** (small counties, kept as published)")
    table(jumps, hide_index=True)
    st.markdown("**Women 15–49 jumped by more than 10% outside census years** — most likely a municipality moved "
                "between counties (e.g. Zielona Góra absorbed its rural municipality in 2015); kept as published")
    table(transfers, hide_index=True)
    transfer_years = set(zip(transfers["County"], transfers["Year"], strict=True))
    breaks = breaks.assign(**{"Women jump too": [(c, y) in transfer_years
                                                 for c, y in zip(breaks["County"], breaks["Year"], strict=True)]})
    st.markdown("**Births broke away from Poland's trend beyond chance** (|z| ≥ 4.5 against the national change, "
                "about a 5% level across all county-years). Where the women jumped in the same year, a municipality "
                "transfer explains it; the others are unexplained, mostly big cities whose births rose faster than "
                "Poland's, or a lasting level shift in births while the number of women stayed flat.")
    table(breaks, hide_index=True)
