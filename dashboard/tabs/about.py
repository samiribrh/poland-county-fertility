"""Dashboard tab: About & definitions — the question, a short answer computed from the data, definitions and
limitations."""

from __future__ import annotations

import streamlit as st

from dashboard.context import Context
from dashboard.helpers import listing, pooled_sfr
from dashboard.settings import DEFINITIONS, STRONG_R
from dashboard.tabs.associations import CONTROLS, EXPLANATORY, short_label, with_young_share
from src.metrics import association_table


def render(ctx: Context) -> None:
    st.markdown(f"**Question.** Across Poland's {ctx.metrics['county_id'].nunique()} counties, where is fertility "
                "holding up or collapsing, and which local conditions are *associated* with it "
                f"({ctx.years[0]}–{ctx.last})?")
    st.markdown("**Short answer** (all of Poland, computed from the data). " + " ".join(short_answer(ctx)))
    st.markdown("**Data.** [GUS Bank Danych Lokalnych](https://bdl.stat.gov.pl/bdl/start) (Statistics Poland), "
                "API v1. County borders: [jusuff/PolandGeoJson](https://github.com/jusuff/PolandGeoJson) (public "
                "domain). Code: [github.com/samiribrh/poland-county-fertility]"
                "(https://github.com/samiribrh/poland-county-fertility). Individual project, *Python and SQL: "
                "intro*, University of Warsaw, 2026/27 — Samir Ibrahimov.")
    st.markdown(DEFINITIONS)
    st.markdown(limitations(ctx))


def short_answer(ctx: Context) -> list[str]:
    fell = "every county" if ctx.n_fell == ctx.n_total else f"{ctx.n_fell} of {ctx.n_total} counties"
    sentences = [f"Nowhere is it holding up in absolute terms: between {ctx.w0_label} and {ctx.w1_label} "
                 f"age-adjusted fertility fell in {fell} (median {abs(ctx.tfr_change.median()):.0f}%)."]
    top, bottom = listing(list(ctx.voiv_last.index[:2])), listing(list(ctx.voiv_last.index[-2:][::-1]))
    rings, cores = ctx.area_last.get("Suburban ring"), ctx.area_last.get("Metro core")
    where = f"Relative to Poland it is highest in {top} and lowest in {bottom}"
    if rings is not None and cores is not None:
        where += f"; the suburban rings are at {rings:.2f}, the big cities themselves at {cores:.2f}"
    sentences.append(where + ".")
    change = (pooled_sfr(ctx.metrics, "voivodeship", ctx.w1) / pooled_sfr(ctx.metrics, "voivodeship", ctx.w0)
              - 1).sort_values()
    sentences.append(f"Since {ctx.w0_label} it fell furthest relative to Poland in {listing(list(change.index[:3]))} "
                     f"and held up best in {listing(list(change.index[-3:][::-1]))}.")
    sentences.append(_associations(ctx))
    return sentences


def _associations(ctx: Context) -> str:
    """The strong associations in the last year, after controls, for all counties."""
    in_year = ctx.metrics[ctx.metrics["year"] == ctx.last]
    frame = with_young_share(ctx, in_year, ctx.last)
    assoc = association_table(frame, [v for v in EXPLANATORY if frame[v].notna().any()], CONTROLS)["controlled"]
    positive = [short_label(v) for v, r in assoc.items() if r >= STRONG_R]
    negative = [short_label(v) for v, r in assoc.items() if r <= -STRONG_R]
    weak = [short_label(v) for v, r in assoc.items() if abs(r) < 0.1]
    text = f"In {ctx.last}, after controlling for urbanisation and age structure, "
    parts = ([f"higher fertility goes with {listing(positive)}"] if positive else []) + (
        [f"lower fertility with {listing(negative)}"] if negative else [])
    text += (" and ".join(parts) if parts else "no variable is strongly associated with fertility") + "."
    if weak:
        text += (f" No association with {listing(weak)}; between counties that says nothing about their effect "
                 "(nursery supply, for one, follows demand).")
    return text + (" These correlations built up before the 2020 rebasing and dropped at it, so part of them is "
                   "registration drift (see What goes with fertility).")


def limitations(ctx: Context) -> str:
    effect = ctx.metrics.drop_duplicates("county_id")["rebasing_effect"]
    return "\n".join([
        "**Limitations.**",
        "- County-level (ecological) data: associations between counties say nothing about individual decisions.",
        "- Confounding and reverse causality: urbanisation, age structure, migration and housing are intertwined.",
        "- Each county counts once in the correlations; weighted by births, the housing and unemployment "
        "associations are weaker in 2020–25 (net migration's is not). Before 2020 registration drift inflates the "
        "weighted values.",
        "- Registration drift: between censuses the registered population drifts from reality, which may inflate "
        "the 2020–25 divergence between counties; the next census will tell.",
        f"- The 2020 census rebasing changed women aged 15–49 by {effect.min():+.1f}% to {effect.max():+.1f}% in "
        "single counties (the 2010 one far less); changes are compared from 2020 onward.",
        "- Lower fertility \"at each age\" partly reflects births postponed to later ages, not only fewer children "
        "overall.",
        "- Territorial changes: Wałbrzych harmonised; smaller municipality transfers only flagged.",
        "- Small counties have noisy year-to-year values; rankings use counties with 300+ births a year.",
    ])
