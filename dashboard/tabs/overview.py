"""Dashboard tab: Overview — key findings for Poland, three KPIs, the county map and the rankings."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard.context import Context
from dashboard.data import load_borders
from dashboard.helpers import listing, pooled_sfr, table
from dashboard.settings import AREAS, CENSUS_BASE, MIN_BIRTHS, PLURAL
from src import config, geo


def render(ctx: Context) -> None:
    st.info("**Poland as a whole (not filtered)**\n\n" + "\n".join(f"- {f}" for f in key_findings(ctx)))
    kpis(ctx)
    county_map(ctx)
    rankings(ctx)


# --- Key findings and KPIs ----------------------------------------------------------------
def key_findings(ctx: Context) -> list[str]:
    """Where, how much and why, for Poland as a whole."""
    findings = [_where(ctx), _how_much(ctx)]
    if ctx.base < ctx.last:
        findings.append(_why(ctx))
    return findings


def _where(ctx: Context) -> str:
    text = (f"**Where.** Fertility relative to Poland (age-standardised, {ctx.last}) is highest in "
            f"{listing([f'{v} ({s:.2f})' for v, s in ctx.voiv_last.head(3).items()])} and lowest in "
            f"{listing([f'{v} ({s:.2f})' for v, s in ctx.voiv_last.tail(3)[::-1].items()])}.")
    if {"Metro core", "Suburban ring"} <= set(ctx.area_last.index):
        text += (f" By area type: {listing([f'{PLURAL[a]} {s:.2f}' for a, s in ctx.area_last.items()])} — the big "
                 "cities themselves are below Poland, their suburbs above.")
    return text


def _how_much(ctx: Context) -> str:
    births = ctx.nat["births"]
    fell = "every county" if ctx.n_fell == ctx.n_total else f"{ctx.n_fell} of {ctx.n_total} counties"
    text = (f"**How much.** Since the {ctx.start} fertility peak (TFR {ctx.official[ctx.start]:.2f}), births fell "
            f"{(1 - births[ctx.last] / births[ctx.start]) * 100:.0f}% ({births[ctx.start]:,.0f} → "
            f"{births[ctx.last]:,.0f}). Between {ctx.w0_label} and {ctx.w1_label} age-adjusted fertility fell in "
            f"{fell} (median {abs(ctx.tfr_change.median()):.0f}%), so \"holding up\" means falling least.")
    if len(ctx.stable_change) >= 6:
        flagged = _counties_with_breaks(ctx)

        def describe(changes: pd.Series) -> str:
            note = " (births broke away from Poland's trend, see Data quality)"
            return listing([f"{ctx.names_by_id[c]}: {v:+.0f}%{note if c in flagged else ''}"
                            for c, v in changes.items()])

        text += (f" Among counties with {MIN_BIRTHS}+ births a year (smaller ones swing by chance) the fall ranged "
                 f"from {abs(ctx.stable_change.max()):.0f}% to {abs(ctx.stable_change.min()):.0f}%: least in "
                 f"{describe(ctx.stable_change.tail(3)[::-1])} and most in {describe(ctx.stable_change.head(3))}.")
    return text


def _counties_with_breaks(ctx: Context) -> set[str]:
    """Counties whose births broke away from Poland's trend inside the last comparison window."""
    breaks = ctx.unusual_jumps()[2]
    in_window = breaks[breaks["Year"].astype(int).isin(ctx.w1)]
    return {c for c, label in ctx.names_by_id.items() if label in set(in_window["County"])}


def _why(ctx: Context) -> str:
    poland = ctx.poland_parts.loc["Poland"]
    points = {k: poland[k] / 100 * abs(poland["births_change_pct"])
              for k in ("share_fertility", "share_women", "share_age_structure")}
    text = (f"**Why ({ctx.base}–{ctx.last}).** Births fell {abs(poland['births_change_pct']):.1f}%: lower fertility "
            f"at each age took {points['share_fertility']:.1f} points, older women "
            f"{points['share_age_structure']:.1f} and fewer women {points['share_women']:.1f}.")
    areas = ctx.poland_parts.loc[[a for a in AREAS if a in ctx.poland_parts.index]]
    if len(areas) > 1:
        least, most = areas["births_change_pct"].idxmax(), areas["births_change_pct"].idxmin()
        women_points = areas["share_women"] / 100 * areas["births_change_pct"]
        gained = list(women_points[women_points > 0].index)
        text += (f" Births fell least in {PLURAL[least]} ({areas.loc[least, 'births_change_pct']:+.0f}%) and "
                 f"most in {PLURAL[most]} ({areas.loc[most, 'births_change_pct']:+.0f}%)")
        if gained:
            which = "were the only area type that" if len(gained) == 1 else "were the area types that"
            text += f"; {listing([PLURAL[g] for g in gained])} {which} gained women aged 15–49."
        else:
            text += "."
    return text


def kpis(ctx: Context) -> None:
    c1, c2, c3 = st.columns(3)
    tfr_delta = round(ctx.official[ctx.last], 2) - round(ctx.official[ctx.start], 2)
    c1.metric(f"TFR {ctx.last} (GUS)", f"{ctx.official[ctx.last]:.2f}",
              f"{tfr_delta:+.2f} children vs {ctx.start}" if ctx.start < ctx.last else None,
              help="Children per woman; 2.1 = replacement level.")
    births_high = int(ctx.nat["births"].idxmax())
    c2.metric(f"Births {ctx.last}", f"{ctx.nat.loc[ctx.last, 'births']:,.0f}",
              help=f"The most births since {ctx.years[0]} were in {births_high} "
                   f"({ctx.nat.loc[births_high, 'births']:,.0f}); the fall since the {ctx.start} fertility peak is "
                   "in the box above.")
    below_delta = ctx.below_poland[ctx.last] - ctx.below_poland[ctx.base]
    c3.metric(f"Counties below Poland, {ctx.last}", f"{ctx.below_poland[ctx.last]:.0f}%",
              f"{below_delta:+.0f} points vs {ctx.base}" if ctx.base < ctx.last else None, delta_color="off",
              help="Share of all 379 counties with SFR < 1. A rising share means Poland's rate rests on fewer, "
                   "larger counties.")


# --- Map -------------------------------------------------------------------------------------
def county_map(ctx: Context) -> None:
    st.subheader(f"Map — {ctx.selection}")
    change_label = f"Change relative to Poland, {ctx.w0_label} → {ctx.w1_label}"
    view = st.radio("Show", ["Fertility relative to Poland in one year", change_label], horizontal=True,
                    key="map_view")
    if view == change_label:
        change = (ctx.sfr_w1 / ctx.sfr_w0 - 1) * 100
        shown = change[change.index.isin(ctx.selected_ids)]
        heading = _change_heading(ctx, shown)
        spread = float(change.abs().quantile(0.98))
        values, label, centre, fmt, value_range = shown.rename("value").reset_index(), "SFR change %", 0.0, ".0f", (
            -spread, spread)
        map_year = None
    else:
        map_year = st.select_slider("Year", options=ctx.years, value=ctx.last, key="map_year")
        in_year = ctx.filtered[ctx.filtered["year"] == map_year]
        heading = _level_heading(ctx, in_year, map_year)
        values = in_year[["county_id", "sfr"]].rename(columns={"sfr": "value"})
        label, centre, fmt, value_range = "SFR (Poland = 1)", 1.0, ".2f", (0.7, 1.3)

    borders = load_borders()
    if borders is None:
        st.warning("County borders could not be downloaded, so the map is unavailable offline.")
        return
    fig = geo.choropleth_figure(_zoomed(ctx, borders), geo.values_by_teryt(values, ctx.tables["unit_map"]), label,
                                value_range=value_range, given_names=_names_by_teryt(ctx), diverging=True,
                                value_format=fmt, centre=centre, outlines=True)
    if fig is None:
        st.info("No county data for this view.")
        return
    st.markdown(f"**{heading.strip()}**")
    st.plotly_chart(fig, width="stretch")
    grey = "Grey = not selected. " if ctx.areas else ""
    if map_year is None:
        fell = "everywhere" if ctx.n_fell == ctx.n_total else f"in {ctx.n_fell} of {ctx.n_total} counties"
        st.caption(f"Blue = fertility rose relative to Poland, red = fell relative to it (in absolute terms it fell "
                   f"{fell}). Each end pools three years, {ctx.w0_label} and {ctx.w1_label}, on one census population "
                   f"base. The colour scale is fixed; the most extreme counties share the end colours. {grey}"
                   "Dark lines = voivodeship borders.")
    else:
        st.caption("Blue = above Poland's age-adjusted fertility, red = below; the scale is fixed at 0.7–1.3, so a "
                   f"few extreme counties share the end colours. {grey}Dark lines = voivodeship borders.")
        if map_year < ctx.base:
            st.caption(_old_base_warning(ctx, map_year))


def _largest_counties(ctx: Context, values: pd.Series, word_high: str, word_low: str, fmt: str,
                      unit: str = "") -> str:
    """'highest X (1.49), lowest Y (0.72)' among counties with 300+ births a year (smaller ones are noise)."""
    stable = values[ctx.w1_births.reindex(values.index) >= MIN_BIRTHS].dropna()
    if len(stable) < 2:
        return ""
    return (f"{word_high} {ctx.county_name(stable.idxmax())}: {stable.max():{fmt}}{unit}; "
            f"{word_low} {ctx.county_name(stable.idxmin())}: {stable.min():{fmt}}{unit}")


def _change_heading(ctx: Context, shown: pd.Series) -> str:
    scope = "selected counties" if ctx.is_filtered else "counties"
    heading = (f"Relative to Poland, fertility rose in {(shown > 0).sum()} of {len(shown)} {scope} (blue) and fell "
               f"in {(shown < 0).sum()} (red).")
    extremes = _largest_counties(ctx, shown, "largest relative rise", "largest fall", "+.0f", unit="%")
    if extremes:
        heading += f" Among counties with {MIN_BIRTHS}+ births a year: {extremes}."
    by_voiv = (pooled_sfr(ctx.filtered, "voivodeship", ctx.w1) / pooled_sfr(ctx.filtered, "voivodeship", ctx.w0)
               - 1) * 100
    if len(by_voiv) > 1 and len(shown) / len(by_voiv) >= 5:      # fewer counties per voivodeship = noise
        voiv_of = ctx.metrics.drop_duplicates("county_id").set_index("county_id")["voivodeship"]
        frame = pd.DataFrame({"change": shown, "voiv": voiv_of.reindex(shown.index)})
        between = frame.groupby("voiv")["change"].transform("mean").var() / frame["change"].var()
        spread = by_voiv.max() - by_voiv.min()
        who = "The selected counties, grouped by voivodeship," if ctx.areas else "Voivodeships as a whole"
        heading += (f" {who} moved {'little' if spread <= 6 else 'apart'} ({by_voiv.min():+.0f}% to "
                    f"{by_voiv.max():+.0f}%; largest fall {by_voiv.idxmin()}, largest rise {by_voiv.idxmax()}); "
                    f"{between * 100:.0f}% of the differences between counties lie between voivodeships, the rest "
                    "within them.")
    return heading


def _level_heading(ctx: Context, in_year: pd.DataFrame, year: int) -> str:
    voiv = pooled_sfr(in_year, "voivodeship", [year]).sort_values(ascending=False)
    counties = in_year.set_index("county_id")["sfr"]
    extremes = _largest_counties(ctx, counties, "highest", "lowest", ".2f")
    if len(voiv) > 1:
        who = "selected counties by voivodeship" if ctx.is_filtered else "voivodeships"
        heading = (f"In {year}, {who}: highest {voiv.index[0]} ({voiv.iloc[0]:.2f}), lowest {voiv.index[-1]} "
                   f"({voiv.iloc[-1]:.2f}).")
    else:
        heading = f"In {year} the selected counties together: {voiv.iloc[0]:.2f}." if len(voiv) else ""
    if extremes:
        heading += f" Counties with {MIN_BIRTHS}+ births a year: {extremes}."
    if year < ctx.last and len(voiv) > 1:
        heading += _since(ctx, in_year, voiv, year)
    return heading


def _since(ctx: Context, in_year: pd.DataFrame, voiv: pd.Series, year: int) -> str:
    """How the voivodeships and the city/land gap moved from ``year`` to the last year."""
    now = ctx.filtered[ctx.filtered["year"] == ctx.last]
    voiv_now = pooled_sfr(now, "voivodeship", [ctx.last])
    moved = (voiv_now - voiv).dropna().sort_values()
    text = (f" By {ctx.last}, largest relative fall {moved.index[0]} ({voiv[moved.index[0]]:.2f} → "
            f"{voiv_now[moved.index[0]]:.2f}), largest rise {moved.index[-1]} ({voiv[moved.index[-1]]:.2f} → "
            f"{voiv_now[moved.index[-1]]:.2f}).")
    then = pooled_sfr(in_year, "county_type", [year])
    later = pooled_sfr(now, "county_type", [ctx.last])
    if {"city", "land"} <= set(then.index) and {"city", "land"} <= set(later.index):
        drift = ("" if year in (ctx.years[0], *config.CENSUS_REBASING_YEARS) else
                 "; city values that year are inflated by registration drift")
        text += (f" Land counties {then['land']:.2f} and city counties {then['city']:.2f} (in {ctx.last}: "
                 f"{later['land']:.2f} and {later['city']:.2f}; the comparison crosses the {CENSUS_BASE} "
                 f"rebasing{drift}).")
    return text


def _old_base_warning(ctx: Context, year: int) -> str:
    census_start = max(y for y in (ctx.years[0], *config.CENSUS_REBASING_YEARS) if y <= year)
    drift = year - census_start
    census_name = {2002: "the 2002 census", 2010: "the 2011 census"}.get(census_start, "an older census")
    detail = ("It starts that base, so its registered population is close to reality; " if drift == 0 else
              f"After {drift} year{'s' if drift > 1 else ''} of registration drift, big-city values are "
              "increasingly too high and emigration areas too low; ")
    return (f"⚠ {year} sits on an older population base: {census_name}, used from {census_start}. {detail}"
            f"comparisons with {ctx.base} onward still cross a rebasing.")


def _zoomed(ctx: Context, borders: dict) -> dict:
    """Only the selected voivodeships' polygons, so the map zooms to them."""
    if not ctx.voivs:
        return borders
    ids = pd.DataFrame({"county_id": list(ctx.selected_ids), "value": 1})
    prefixes = {t[:2] for t in geo.values_by_teryt(ids, ctx.tables["unit_map"])["teryt"]}
    kept = [f for f in borders["features"] if f["properties"][geo.KEY_PROPERTY][:2] in prefixes]
    return {**borders, "features": kept}


def _names_by_teryt(ctx: Context) -> dict[str, str]:
    names = geo.values_by_teryt(ctx.names_by_id.rename("value").reset_index(), ctx.tables["unit_map"])
    return dict(names.values)


# --- Rankings ----------------------------------------------------------------------------------
def rankings(ctx: Context) -> None:
    st.subheader(f"Highest and lowest fertility, {ctx.w1_label} — {ctx.selection}")
    births_per_year = ctx.filtered[ctx.filtered["year"].isin(ctx.w1)].groupby("county_id")["births"].mean()
    eligible = births_per_year[births_per_year >= MIN_BIRTHS].index
    if len(eligible) == 0:
        st.info(f"No selected county has {MIN_BIRTHS}+ births a year.")
        return
    sfr_column = f"SFR {ctx.w1_label}"
    rank = pd.DataFrame({"County": [ctx.county_name(c) for c in eligible],
                         sfr_column: ctx.sfr_w1.reindex(eligible).to_numpy(),
                         "Rel. change %": ((ctx.sfr_w1 / ctx.sfr_w0 - 1) * 100).reindex(eligible).to_numpy(),
                         "Births/yr": births_per_year.reindex(eligible).round().to_numpy()}
                        ).sort_values(sfr_column, ascending=False)
    formats = {sfr_column: "%.2f", "Rel. change %": "%+.0f", "Births/yr": "%d"}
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
    st.caption(f"Pooled over {ctx.w1_label}; only counties with at least {MIN_BIRTHS} births a year "
               f"({len(eligible)} of {ctx.n_counties} selected), because smaller counties jump around by chance. "
               f"The change column is relative to Poland, whose own fertility fell {abs(ctx.poland_tfr_change):.0f}% "
               "in the same period.")
