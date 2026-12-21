"""The ten static analysis figures (Seaborn/Matplotlib). Each function returns a Figure.

Every figure states its message in the title where the data allow it. Fertility is
shown as the age-standardised ratio (SFR, Poland = 1) unless a figure is about the
crude measure itself. Colours: one blue for a single series; a fixed colour per area
type; a blue–grey–red scale for values above/below a reference. Titles describe
associations, never causes.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.collections import PatchCollection
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.figure import Figure
from matplotlib.patches import Polygon
from matplotlib.ticker import MaxNLocator

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK_2, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#9c9c9c"
DIVERGING = LinearSegmentedColormap.from_list("blue_grey_red", ["#ec4647", "#efefef", "#1b64be"])
AREA_ORDER = ["Metro core", "Suburban ring", "Other city", "Periphery"]
AREA_COLORS = {"Metro core": BLUE, "Suburban ring": ORANGE, "Other city": AQUA, "Periphery": NEUTRAL}

LABELS = {
    "gfr": "GFR (births per 1000 women 15–49)",
    "sfr": "Age-standardised fertility (SFR, Poland = 1)",
    "wage_index": "Wage index (Poland = 100)",
    "unemployment": "Registered unemployment (%)",
    "nursery_places_per_100": "Nursery places per 100 children under 3",
    "dwellings_per_1000": "New dwellings per 1000 people",
    "net_migration": "Net migration per 1000 people",
    "urban_share": "Urban population (%)",
}

# Polish alphabet: each accented letter comes after ALL words of its base letter
# (sztumski < szydłowiecki < świdnicki). "~" sorts after every ASCII letter, so
# "Ś" → "S~" places it between S and T. Ź before Ż: "Z~" < "Z~~".
_POLISH_ORDER = str.maketrans({"Ą": "A~", "Ć": "C~", "Ę": "E~", "Ł": "L~", "Ń": "N~", "Ó": "O~",
                               "Ś": "S~", "Ź": "Z~", "Ż": "Z~~", "ą": "a~", "ć": "c~", "ę": "e~",
                               "ł": "l~", "ń": "n~", "ó": "o~", "ś": "s~", "ź": "z~", "ż": "z~~"})


def polish_sort_key(name: str) -> str:
    """Sort key giving Polish alphabetical order for voivodeship/county names."""
    return name.translate(_POLISH_ORDER).lower()


def _style() -> None:
    """Common look: white grid, grey ink, bold titles."""
    sns.set_theme(style="whitegrid", context="notebook")
    plt.rcParams.update({
        "axes.edgecolor": GRID, "grid.color": GRID, "text.color": INK,
        "axes.labelcolor": INK_2, "xtick.color": INK_2, "ytick.color": INK_2,
        "axes.titleweight": "bold", "axes.titlesize": 12, "lines.linewidth": 2,
    })


def _cv(values: pd.Series) -> float:
    """Coefficient of variation: spread relative to the level."""
    return float(values.std() / values.mean())


# 1 ---------------------------------------------------------------------------
def plot_distribution(metrics: pd.DataFrame, years: tuple[int, int], col: str = "sfr") -> Figure:
    """Distribution of county fertility in two years; the title states how the spread changed."""
    _style()
    df = metrics[metrics["year"].isin(years)].dropna(subset=[col])
    cvs = {year: _cv(df.loc[df["year"] == year, col]) for year in years}
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for year, color in zip(years, (BLUE, ORANGE)):
        sns.histplot(df[df["year"] == year][col], ax=ax, color=color, stat="density", kde=True, alpha=0.35,
                     edgecolor="white", label=f"{year}  (CV {cvs[year]:.2f})")
    if col == "sfr":
        ax.axvline(1.0, color=INK_2, linewidth=0.8)
    verb = "drifted apart" if cvs[years[1]] > cvs[years[0]] else "converged"
    ax.set(xlabel=LABELS.get(col, col), ylabel="Density")
    ax.set_title(f"Counties {verb} after {years[0]}: CV {cvs[years[0]]:.2f} → {cvs[years[1]]:.2f}")
    ax.legend(title="Year (coefficient of variation)", frameon=False)
    return fig


# 2 ---------------------------------------------------------------------------
def plot_by_voivodeship(metrics_named: pd.DataFrame, year: int, col: str = "sfr") -> Figure:
    """Box plot per voivodeship (sorted by median), Poland = 1 marked, two highest and lowest counties named."""
    _style()
    df = metrics_named[metrics_named["year"] == year].dropna(subset=[col])
    order = list(df.groupby("voivodeship")[col].median().sort_values(ascending=False).index)
    fig, ax = plt.subplots(figsize=(9, 6.5))
    sns.boxplot(data=df, y="voivodeship", x=col, order=order, ax=ax, color=BLUE, width=0.6, fliersize=3,
                boxprops={"alpha": 0.6})
    if col == "sfr":
        ax.axvline(1.0, color=INK_2, linewidth=1, linestyle="--")
    extremes = pd.concat([df.nlargest(2, col), df.nsmallest(2, col)])
    for _, row in extremes.iterrows():
        ax.annotate(row["name"].replace("City with powiat status ", ""), (row[col], order.index(row["voivodeship"])),
                    xytext=(4, 6), textcoords="offset points", fontsize=8, color=INK_2)
    top, bottom = ", ".join(order[:3]), ", ".join(order[-3:])
    ax.set(xlabel=LABELS.get(col, col), ylabel="")
    ax.set_title(f"Fertility relative to Poland by voivodeship, {year}\nby median county — highest: {top} · "
                 f"lowest: {bottom}",
                 fontsize=11)
    return fig


# 3 ---------------------------------------------------------------------------
def plot_area_type_trends(areas: pd.DataFrame, break_years: list[int] | None = None,
                          total_births: pd.Series | None = None) -> Figure:
    """Two panels: each area type's share of Poland's births, and its SFR over time.

    ``total_births`` (Poland's births by year) keeps the share relative to Poland when
    ``areas`` covers only a filtered selection of counties.
    """
    _style()
    births = areas.pivot(index="year", columns="area_type", values="births")
    denominator = total_births.reindex(births.index) if total_births is not None else births.sum(axis=1)
    share = births.div(denominator, axis=0) * 100
    sfr = areas.pivot(index="year", columns="area_type", values="sfr")
    present = [a for a in AREA_ORDER if a in births.columns]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.6))
    for area in present:
        ax1.plot(share.index, share[area], color=AREA_COLORS[area], label=area)
        ax2.plot(sfr.index, sfr[area], color=AREA_COLORS[area], label=area)
    ax1.set(ylabel="Share of Poland's births (%)", xlabel="")
    ax2.set(ylabel=LABELS["sfr"], xlabel="")
    ax2.axhline(1.0, color=INK_2, linewidth=0.8)
    for ax in (ax1, ax2):
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        for year in [y for y in (break_years or []) if share.index.min() <= y <= share.index.max()]:
            ax.axvline(year, color=NEUTRAL, linestyle="--", linewidth=1)
    ax2.legend(frameon=False, fontsize=9)
    metro = [a for a in ("Metro core", "Suburban ring") if a in share.columns]
    first, last = share.index.min(), share.index.max()
    if metro:
        start, end = share.loc[first, metro].sum(), share.loc[last, metro].sum()
        title = f"Metro cores + suburban rings: share of births {start:.1f}% ({first}) → {end:.1f}% ({last})"
    else:
        title = f"Births and fertility by area type, {first}–{last}"
    fig.suptitle(title, fontweight="bold")
    ax2.set_title("dashed line = census rebasing 2020", fontsize=9, fontweight="normal", color=INK_2)
    fig.tight_layout()
    return fig


# 4 ---------------------------------------------------------------------------
def plot_national_trend(national: pd.DataFrame, break_years: list[int] | None = None,
                        break_label: str = "census rebasing", events: dict[int, str] | None = None,
                        rate_col: str = "tfr", rate_label: str = "TFR (children per woman)") -> Figure:
    """Two panels (never a dual axis): national births and the fertility rate; the title states the fall.

    ``break_years`` get a dashed grey line with ``break_label``; ``events`` ({year: label})
    get a dotted orange line with a label (timing markers only).
    """
    _style()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
    ax1.plot(national["year"], national["births"] / 1000, color=BLUE, marker="o", markersize=4)
    ax1.set(ylabel="Live births (thousands)")
    ax2.plot(national["year"], national[rate_col], color=BLUE, marker="o", markersize=4)
    ax2.set(ylabel=rate_label, xlabel="Year")
    ax2.xaxis.set_major_locator(MaxNLocator(integer=True))
    first, last = int(national["year"].min()), int(national["year"].max())
    for year in [y for y in (break_years or []) if first <= y <= last]:
        ax1.axvline(year, color=NEUTRAL, linestyle="--", linewidth=1)
        ax1.annotate(break_label, (year, ax1.get_ylim()[1]), fontsize=8, color=INK_2,
                     ha="left", va="top", xytext=(3, -3), textcoords="offset points")
    low, high = ax2.get_ylim()
    rates = national.set_index("year")[rate_col]
    for year, label in (events or {}).items():
        if first <= year <= last:
            ax2.axvline(year, color=ORANGE, linestyle=":", linewidth=1.2)
            at_top = rates.get(year, low) < (low + high) / 2          # put the label away from the line
            ax2.annotate(label, (year, high if at_top else low), fontsize=8, color=INK_2, rotation=90,
                         ha="right", va="top" if at_top else "bottom", xytext=(-2, -3 if at_top else 3),
                         textcoords="offset points")
    by_year = national.set_index("year")
    peak = int(by_year[rate_col].idxmax())
    if peak < last:
        change = (by_year.loc[last, "births"] / by_year.loc[peak, "births"] - 1) * 100
        title = (f"Births {change:+.0f}% and {rate_label.split(' ')[0]} {by_year.loc[peak, rate_col]:.2f} → "
                 f"{by_year.loc[last, rate_col]:.2f} since {peak}")
    else:
        title = f"Poland: births and fertility, {first}–{last}"
    fig.suptitle(title, fontweight="bold")
    fig.tight_layout()
    return fig


# 5 ---------------------------------------------------------------------------
def plot_voiv_small_multiples(voiv_by_year: pd.DataFrame, break_year: int | None = 2020) -> Figure:
    """One small panel per voivodeship: SFR relative to Poland (grey line = 1)."""
    _style()
    df = voiv_by_year.dropna(subset=["sfr"])
    first, last = int(df["year"].min()), int(df["year"].max())
    order = sorted(df["voivodeship"].unique(), key=polish_sort_key)
    grid = sns.FacetGrid(df, col="voivodeship", col_order=order, col_wrap=min(4, len(order)), height=2.2,
                         aspect=1.4, sharey=True)
    for ax, name in zip(grid.axes.flat, order):
        part = df[df["voivodeship"] == name]
        ax.plot([first, last], [1.0, 1.0], color=NEUTRAL, linewidth=1)
        if break_year and first < break_year <= last:
            ax.axvline(break_year, color=NEUTRAL, linestyle="--", linewidth=0.8)
        ax.plot(part["year"], part["sfr"], color=BLUE)
        ax.set_title(name, fontsize=9)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=4))
    grid.set_axis_labels("", "SFR")
    latest = df[df["year"] == last].set_index("voivodeship")["sfr"].sort_values()
    grid.figure.suptitle(f"Fertility relative to Poland (= 1) by voivodeship, {first}–{last}: "
                         f"highest {latest.index[-1]} ({latest.iloc[-1]:.2f}), lowest {latest.index[0]} "
                         f"({latest.iloc[0]:.2f})", fontweight="bold", fontsize=11)
    grid.figure.tight_layout()
    return grid.figure


# 6 ---------------------------------------------------------------------------
def plot_relationship(metrics_named: pd.DataFrame, year: int, x: str = "dwellings_per_1000",
                      y: str = "sfr") -> Figure:
    """Scatter of one explanatory variable vs fertility, coloured by area type, with a linear fit."""
    _style()
    df = metrics_named[metrics_named["year"] == year].dropna(subset=[x, y])
    fig, ax = plt.subplots(figsize=(8, 5))
    for area in AREA_ORDER:
        part = df[df["area_type"] == area]
        if not part.empty:
            ax.scatter(part[x], part[y], s=26, color=AREA_COLORS[area], alpha=0.8, edgecolor="white",
                       linewidth=0.6, label=area)
    r = df[[x, y]].corr().iloc[0, 1] if len(df) >= 3 else float("nan")
    if len(df) >= 3:
        slope, intercept = np.polyfit(df[x], df[y], 1)
        xs = np.linspace(df[x].min(), df[x].max(), 50)
        ax.plot(xs, intercept + slope * xs, color=INK, linewidth=1.5, label="linear fit")
    ax.set(xlabel=LABELS.get(x, x), ylabel=LABELS.get(y, y))
    name = LABELS.get(x, x).split(" (")[0]
    ax.set_title(f"{name} and fertility across counties, {year} (r = {r:.2f}, n = {len(df)})")
    ax.legend(frameon=True, framealpha=0.9, fontsize=9, loc="best")
    return fig


# 7 ---------------------------------------------------------------------------
def plot_associations(table: pd.DataFrame, year: int) -> Figure:
    """Dot plot: correlation of each variable with SFR, raw and after controls (columns raw, controlled)."""
    _style()
    df = table.sort_values("controlled")
    fig, ax = plt.subplots(figsize=(8, 0.55 * len(df) + 1.6))
    positions = np.arange(len(df))
    for i, (low, high) in enumerate(zip(df["raw"], df["controlled"])):
        ax.plot([low, high], [i, i], color=GRID, linewidth=3, zorder=1)
    ax.scatter(df["raw"], positions, color=NEUTRAL, s=60, zorder=2, label="raw")
    ax.scatter(df["controlled"], positions, color=BLUE, s=60, zorder=3, label="controlled")
    ax.axvline(0, color=INK_2, linewidth=0.8)
    ax.axvspan(-0.1, 0.1, color=GRID, alpha=0.5, zorder=0)
    ax.set_yticks(positions, df.index)
    ax.set(xlabel="Correlation with age-standardised fertility (SFR); grey band: |r| < 0.1", xlim=(-0.7, 0.7))
    ax.set_title(f"Associations with fertility, {year}: raw vs controlling for urbanisation and age structure",
                 fontsize=11)
    ax.legend(frameon=False, loc="lower right")
    fig.tight_layout()
    return fig


# 8 ---------------------------------------------------------------------------
def plot_validation(validation: pd.DataFrame) -> Figure:
    """Consistency check with the official GUS TFR (73 subregions): latest-year scatter and ρ over time."""
    _style()
    rho = validation.groupby("year").apply(
        lambda g: pd.Series({"GFR": g[["gfr", "tfr"]].corr(method="spearman").iloc[0, 1],
                             "SFR": g[["sfr", "tfr"]].corr(method="spearman").iloc[0, 1]}), include_groups=False)
    last = int(validation["year"].max())
    latest = validation[validation["year"] == last]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.6))
    ax1.scatter(latest["tfr"], latest["sfr"], s=34, color=BLUE, edgecolor="white", linewidth=0.8)
    ax1.set(xlabel="Official total fertility rate (GUS)", ylabel=LABELS["sfr"])
    ax1.set_title(f"{last}: Spearman ρ = {rho.loc[last, 'SFR']:.2f}", fontsize=11)
    ax2.plot(rho.index, rho["SFR"], color=BLUE, label="age-standardised (SFR)")
    ax2.plot(rho.index, rho["GFR"], color=ORANGE, label="crude (GFR)")
    ax2.set(ylabel="Spearman ρ with official TFR", xlabel="", ylim=(0.6, 1.0))
    ax2.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax2.legend(frameon=False)
    ax2.set_title("rank agreement over time", fontsize=11)
    fig.suptitle("Consistency check with GUS's official TFR: the age-standardised measure keeps the ranking",
                 fontweight="bold")
    fig.tight_layout()
    return fig


# 9 ---------------------------------------------------------------------------
def plot_births_decomposition(decomposition: pd.DataFrame, y0: int, y1: int) -> Figure:
    """Stacked bars in percentage points: each bar adds up to the group's change in births.

    The log decomposition's shares are converted to points of the % change, so the
    size of each part is comparable between groups.
    """
    _style()
    parts = [("share_women", "Change in number of women 15–49", NEUTRAL),
             ("share_age_structure", "Change in their age structure", ORANGE),
             ("share_fertility", "Change in fertility (age-adjusted)", BLUE)]
    df = decomposition.iloc[::-1].reset_index(drop=True)
    labels = [f"{g}  ({c:+.0f}% births)" for g, c in zip(df["group"], df["births_change_pct"])]
    fig, ax = plt.subplots(figsize=(9, 0.6 * len(df) + 2.4))
    left_pos = pd.Series(0.0, index=df.index)
    left_neg = pd.Series(0.0, index=df.index)
    for col, label, color in parts:
        values = df[col] / 100 * df["births_change_pct"]           # points of the % change in births
        left = left_pos.where(values >= 0, left_neg)
        ax.barh(labels, values, left=left, color=color, label=label, edgecolor="white", linewidth=2)
        left_pos = left_pos + values.clip(lower=0)
        left_neg = left_neg + values.clip(upper=0)
    ax.axvline(0, color=INK_2, linewidth=0.8)
    ax.set(xlabel="Contribution to the change in births (percentage points)", ylabel="")
    ax.set_title(f"Why births changed, {y0}–{y1}: number of women, their ages, fertility")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.25), ncol=3, fontsize=9)
    fig.tight_layout()
    return fig


# 10 --------------------------------------------------------------------------
def plot_county_map(geojson: dict, values: pd.DataFrame, label: str, title: str,
                    center: float | None = None) -> Figure:
    """Static county map: polygons coloured by ``values`` (teryt, value); counties without a value grey.

    With ``center`` (e.g. 1.0 for SFR) a red–grey–blue scale shows below/above the reference.
    """
    _style()
    lookup = dict(zip(values["teryt"], values["value"]))
    patches, colours = [], []
    for feature in geojson["features"]:
        geometry = feature["geometry"]
        polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
        value = lookup.get(feature["properties"]["terc"])
        for polygon in polygons:
            patches.append(Polygon(np.array(polygon[0]), closed=True))
            colours.append(np.nan if value is None or pd.isna(value) else value)
    colours = np.array(colours, dtype=float)
    vmin, vmax = np.nanmin(colours), np.nanmax(colours)
    if center is not None:
        spread = max(center - vmin, vmax - center)
        norm, cmap = TwoSlopeNorm(center, center - spread, center + spread), DIVERGING
    else:
        norm, cmap = plt.Normalize(vmin, vmax), plt.get_cmap("Blues")
    cmap = cmap.copy()
    cmap.set_bad("#d9d9d9")
    collection = PatchCollection(patches, cmap=cmap, norm=norm, edgecolor="white", linewidth=0.25)
    collection.set_array(np.ma.masked_invalid(colours))
    fig, ax = plt.subplots(figsize=(7.5, 7))
    ax.add_collection(collection)
    ax.autoscale_view()
    ax.set_aspect(1.6)                      # degrees of longitude are shorter than latitude in Poland
    ax.axis("off")
    fig.colorbar(collection, ax=ax, orientation="horizontal", fraction=0.04, pad=0.02, label=label)
    ax.set_title(title, fontsize=11)
    return fig


def save_all(figs: dict[str, Figure], out_dir: Path) -> None:
    """Save every figure as ``<name>.png`` (150 dpi) and close it."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, fig in figs.items():
        fig.savefig(out_dir / f"{name}.png", dpi=150, bbox_inches="tight")
        plt.close(fig)
