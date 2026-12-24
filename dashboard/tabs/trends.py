"""Dashboard tab: Trends — Poland over time, area types, voivodeships and the spread between counties."""

from __future__ import annotations

import streamlit as st

from dashboard.context import Context
from dashboard.helpers import area_totals, draw, listing
from dashboard.settings import CENSUS_BASE, MIN_AREA_COUNTIES, MIN_COUNTIES
from src import config, plots


def render(ctx: Context) -> None:
    _poland(ctx)
    _area_types(ctx)
    _voivodeships(ctx)
    _spread(ctx)


def _poland(ctx: Context) -> None:
    st.subheader("Poland (not filtered)")
    national = ctx.national.assign(tfr=ctx.official.reindex(ctx.national["year"]).to_numpy())
    draw(plots.plot_national_trend, national, list(config.CENSUS_REBASING_YEARS), "census rebasing",
         config.POLICY_EVENTS, rate_label="TFR (children per woman, GUS)")
    st.caption("Orange dotted lines are timing markers only (500+ child benefit 2016, extended 2019; COVID-19; "
               "800+ 2024): this chart cannot show whether any of them changed fertility. Census rebasing changes "
               "the population behind the rate, not the count of births.")


def _area_types(ctx: Context) -> None:
    st.subheader(f"Area types — {ctx.selection}")
    if ctx.shown_areas:
        shown = ctx.filtered[ctx.filtered["area_type"].isin(ctx.shown_areas)]
        draw(plots.plot_area_type_trends, area_totals(shown), [CENSUS_BASE],
             total_births=None if ctx.is_filtered else ctx.nat["births"])
    notes = []
    if ctx.hidden_areas:
        notes.append(f"Not drawn (fewer than {MIN_AREA_COUNTIES} counties and under 10% of the births): "
                     f"{listing(ctx.hidden_areas)}.")
    share_panel = not ctx.is_filtered or len(ctx.shown_areas) >= 3
    if ctx.is_filtered and share_panel:
        notes.append("Shares are of the births in the area types shown.")
    if share_panel:
        notes.append("A rising share means births fall less there than elsewhere.")
    notes.append("Towards 2019 the registers increasingly missed young people living in the big cities, so the "
                 "metro-core SFR before 2020 is too high; compare area types from 2020 on."
                 if "Metro core" in ctx.shown_areas else
                 "Compare from 2020 on: earlier years sit on older census bases.")
    st.caption(" ".join(notes))


def _voivodeships(ctx: Context) -> None:
    st.subheader(f"Voivodeships — {ctx.selection}")
    per_voiv = ctx.filtered.drop_duplicates("county_id")["voivodeship"].value_counts()
    small = sorted(per_voiv[per_voiv < MIN_AREA_COUNTIES].index, key=plots.polish_sort_key)
    voiv = (ctx.filtered[~ctx.filtered["voivodeship"].isin(small)]
            .groupby(["voivodeship", "year"])[["births", "expected_births"]].sum().reset_index()
            .assign(sfr=lambda d: d["births"] / d["expected_births"]))
    if small:
        st.caption(f"Not drawn, fewer than {MIN_AREA_COUNTIES} selected counties: {listing(small)}.")
    if voiv["voivodeship"].nunique() <= 1:
        st.info("This comparison needs at least two voivodeships with 3+ selected counties. The counties are on the "
                "Overview map and rankings, their area types in the chart above.")
        return
    draw(plots.plot_voiv_small_multiples, voiv)
    st.caption(("Only the selected counties in each voivodeship. " if ctx.is_filtered else "")
               + "Each line is relative to Poland in the same year (grey line = 1): a falling line means fertility "
               "fell faster there than in Poland. Dashed lines = the 2010 and 2020 census rebasings; 2002 starts a "
               "census base and 2025 is five years into the current one, so the long-run comparison in the title "
               "carries some registration drift.")


def _spread(ctx: Context) -> None:
    st.subheader(f"Is the spread between counties widening? — {ctx.selection}")
    if ctx.n_counties < MIN_COUNTIES or ctx.base == ctx.last:
        st.info(f"Not shown: {ctx.n_counties} counties selected; the spread needs at least {MIN_COUNTIES}.")
        return
    draw(plots.plot_distribution, ctx.filtered, (ctx.base, ctx.last))
    st.caption("Coefficient of variation (CV) = spread relative to the level. Between "
               f"{ctx.w0_label} and {ctx.w1_label}, {_spread_sentence(ctx)} The spread shows the same sawtooth as the "
               f"correlations: it rose in 2014–19, dropped at the {CENSUS_BASE} rebasing and rose again, so part of "
               f"the {ctx.base}–{ctx.last} widening may be registration drift too.")


def _spread_sentence(ctx: Context) -> str:
    """Did low-fertility counties fall further, and does that agree with the change in the spread?"""
    selected = list(ctx.selected_ids)
    start_level = ctx.sfr_w0.reindex(selected)
    relative_change = (ctx.sfr_w1 / ctx.sfr_w0 - 1).reindex(selected)
    r = start_level.corr(relative_change)     # r > 0: low starters fell further
    cv = {year: ctx.filtered.loc[ctx.filtered["year"] == year, "sfr"].pipe(lambda v: v.std() / v.mean())
          for year in (ctx.base, ctx.last)}
    spread = ("widened" if cv[ctx.last] - cv[ctx.base] >= 0.01 else
              "narrowed" if cv[ctx.base] - cv[ctx.last] >= 0.01 else "unchanged")
    text = ("counties that started lower fell further" if r > 0.1 else
            "counties that started higher fell further" if r < -0.1 else
            "the change was unrelated to the starting level")
    text += f" (r = {r:+.2f} between the starting SFR and its change)"
    if (r > 0.1 and spread == "widened") or (r < -0.1 and spread == "narrowed"):
        return text + f", so the gap {spread}."
    verb = "is unchanged" if spread == "unchanged" else f"has {spread}"
    return text + f". The spread itself {verb} (CV {cv[ctx.base]:.3f} → {cv[ctx.last]:.3f})."
