"""Dashboard tab: Why births fell — the change in births split into fewer women, older women and lower fertility."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard.context import Context
from dashboard.helpers import draw, listing, table
from dashboard.settings import AREAS, MIN_AREA_COUNTIES, MIN_DECOMPOSITION_BIRTHS, PLURAL
from src import plots

PARTS = {"share_women": "Women", "share_age_structure": "Ages", "share_fertility": "Fertility"}


def to_points(parts: pd.DataFrame) -> pd.DataFrame:
    """Shares of the change (%) → percentage points of the change in births, indexed by group."""
    by_group = parts.set_index("group")
    return by_group[list(PARTS)].mul(by_group["births_change_pct"], axis=0) / 100


def render(ctx: Context) -> None:
    periods = {f"{ctx.base}–{ctx.last}: by area type (one census base)": ctx.base}
    if ctx.start < ctx.base:
        periods[f"{ctx.start}–{ctx.last}: since the peak (Poland only)"] = ctx.start
    start = periods[st.radio("Period", list(periods), horizontal=True, key="decomposition_period")]
    if start != ctx.base:
        _since_peak(ctx)
        return
    births_at_base = ctx.filtered.loc[ctx.filtered["year"] == ctx.base, "births"].sum()
    if births_at_base < MIN_DECOMPOSITION_BIRTHS:
        st.warning(f"The selected counties had {births_at_base:,.0f} births in {ctx.base}: too few for a stable "
                   f"decomposition (at least {MIN_DECOMPOSITION_BIRTHS:,}).")
        return
    _since_base(ctx)


def _since_peak(ctx: Context) -> None:
    """Poland only: the period crosses the 2020 census rebasing, so area types are not compared."""
    parts = ctx.decompose(ctx.metrics["county_id"].unique(), ctx.start, ctx.last)
    poland = parts[parts["group"] == "Poland"].iloc[0]
    points = to_points(parts).loc["Poland"]
    st.markdown(f"**Poland {ctx.start}–{ctx.last}: births {poland['births_change_pct']:+.1f}% — lower fertility "
                f"{points['share_fertility']:+.1f} points, older women {points['share_age_structure']:+.1f}, fewer "
                f"women {points['share_women']:+.1f}.** This period crosses the 2020 census rebasing. Nationally it "
                "changed women aged 15–49 by under 1%, so Poland's split holds; area types are not compared here.")
    recent = ctx.poland_parts.loc["Poland"]
    st.markdown(f"Over this longer period lower fertility explains {poland['share_fertility']:.0f}% of the fall, "
                f"against {recent['share_fertility']:.0f}% since {ctx.base}: from {ctx.start} to {ctx.base} the "
                "ageing of the large 1980s generation and fewer women did more of the work; since then falling "
                "fertility dominates.")
    st.caption("Births = women 15–49 × (expected births per woman, given their ages) × (actual ÷ expected); the "
               f"three parts add up to the {poland['births_change_pct']:+.0f}% change. Expected births use the "
               f"national rates of {ctx.start}.")


def _groups_since_base(ctx: Context) -> pd.DataFrame:
    """Rows for Poland, the selection (if filtered) and the area types shown (same rule as the Trends tab)."""
    parts = ctx.decompose(ctx.selected_ids, ctx.base, ctx.last)
    areas = parts[parts["group"].isin(ctx.shown_areas)]
    areas = areas.assign(rank=areas["group"].map(AREAS.index)).sort_values("rank").drop(columns="rank")
    if not ctx.is_filtered:
        return pd.concat([parts[parts["group"] == "Poland"], areas])
    selection = parts[parts["group"] == "Poland"].replace({"group": {"Poland": "Selected counties"}})
    if len(areas) == 1:                                    # a single area type is the selection itself
        areas = areas.iloc[0:0]
    return pd.concat([ctx.poland_parts.loc[["Poland"]].reset_index(), selection, areas])


def _since_base(ctx: Context) -> None:
    parts = _groups_since_base(ctx)
    st.markdown(_headline(ctx, parts))
    draw(plots.plot_births_decomposition, parts, ctx.base, ctx.last)
    if ctx.hidden_areas:
        st.caption(f"Not shown separately (fewer than {MIN_AREA_COUNTIES} counties and under 10% of the births, "
                   f"but included in \"Selected counties\"): {listing(ctx.hidden_areas)}.")
    st.caption("Births = women 15–49 × (expected births per woman, given their ages) × (actual ÷ expected). Each "
               "bar splits the % change in births into these three parts; expected births in both years use the "
               f"national rates of {ctx.base}. A bar to the right of 0 worked against the fall (e.g. more women). "
               "The age-structure part is mainly the large 1980s generation moving into its 40s.")
    with st.expander("Table (percentage points of the change in births)"):
        by_group = parts.set_index("group")
        out = pd.DataFrame({f"Births {ctx.base}": by_group["births_start"].astype(int),
                            f"Births {ctx.last}": by_group["births_end"].astype(int),
                            "Change %": by_group["births_change_pct"]}).join(to_points(parts).rename(columns=PARTS))
        formats = {"Change %": "%+.1f", f"Births {ctx.base}": "%d", f"Births {ctx.last}": "%d"}
        table(out.rename_axis("Group").reset_index(), formats | {name: "%+.1f" for name in PARTS.values()},
              hide_index=True)


def _headline(ctx: Context, parts: pd.DataFrame) -> str:
    points = to_points(parts)
    change = parts.set_index("group")["births_change_pct"]
    line = (f"**Lower fertility took {abs(points.loc['Poland', 'share_fertility']):.0f} of the "
            f"{abs(change['Poland']):.0f} points by which Poland's births fell.**")
    if ctx.is_filtered:
        selected = points.loc["Selected counties"]
        line += (f" Selected counties: births {change['Selected counties']:+.0f}% — fertility "
                 f"{selected['share_fertility']:+.0f} points, number of women {selected['share_women']:+.0f}, ages "
                 f"{selected['share_age_structure']:+.0f}.")
    areas = points.loc[[a for a in AREAS if a in points.index]]
    if len(areas) > 1:
        line += " " + _area_contrast(areas)
    return line


def _area_contrast(areas: pd.DataFrame) -> str:
    """Do area types differ more in fertility or in the number of women? Is ageing similar everywhere?"""
    fertility, ages = areas["share_fertility"], areas["share_age_structure"]
    women = areas["share_women"].sort_values(ascending=False)
    fertility_range, women_range = fertility.max() - fertility.min(), women.max() - women.min()
    more = "more" if fertility_range <= women_range else "less"
    similar = ages.max() - ages.min() < min(fertility_range, women_range)
    return (f"Across area types the fertility part ranges from {fertility.max():+.0f} points "
            f"({PLURAL[fertility.idxmax()]}) to {fertility.min():+.0f} ({PLURAL[fertility.idxmin()]}); the number "
            f"of women differs {more}: " + ", ".join(f"{PLURAL[a]} {v:+.1f}" for a, v in women.items())
            + f" points. The ageing of women takes {'a similar ' if similar else ''}{ages.max():+.0f} to "
            f"{ages.min():+.0f} points{' everywhere' if similar else ''}.")
