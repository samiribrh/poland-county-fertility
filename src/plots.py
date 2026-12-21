"""The nine static analysis plots (Seaborn/Matplotlib). Each function returns a Figure.

Colour rules: one blue for a single series; blue/orange for two groups
(categorical slots 1-2, always in that order); a blue–grey–red diverging map for
correlations. Titles describe associations, never causes.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK_2, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#9c9c9c"
DIVERGING = LinearSegmentedColormap.from_list("blue_grey_red", ["#1b64be", "#efefef", "#ec4647"])
TYPE_COLORS = {"city": BLUE, "land": ORANGE}

LABELS = {
    "gfr": "GFR (births per 1000 women 15–49)",
    "wage_index": "Wage index (Poland = 100)",
    "unemployment": "Unemployment rate (%)",
    "nursery_places_per_100": "Nursery places per 100 children",
    "dwellings_per_1000": "New dwellings per 1000 people",
    "net_migration": "Net migration per 1000",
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
    sns.set_theme(style="whitegrid", context="notebook")
    plt.rcParams.update({
        "axes.edgecolor": GRID, "grid.color": GRID, "text.color": INK,
        "axes.labelcolor": INK_2, "xtick.color": INK_2, "ytick.color": INK_2,
        "axes.titleweight": "bold", "axes.titlesize": 12, "lines.linewidth": 2,
    })


def plot_gfr_distribution(metrics: pd.DataFrame, years: tuple[int, int] = (2014, 2024)) -> Figure:
    """Distribution of county GFR in two years, overlaid."""
    _style()
    df = metrics[metrics["year"].isin(years)].dropna(subset=["gfr"])
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for year, color in zip(years, (BLUE, ORANGE)):
        sns.histplot(df[df["year"] == year]["gfr"], ax=ax, color=color, stat="density",
                     kde=True, alpha=0.35, edgecolor="white", label=str(year))
    ax.set(xlabel=LABELS["gfr"], ylabel="Density")
    ax.set_title(f"County fertility distribution, {years[0]} vs {years[1]}")
    ax.legend(title="Year", frameon=False)
    return fig


def plot_gfr_by_voivodeship(metrics_named: pd.DataFrame, year: int) -> Figure:
    """Box plot of county GFR per voivodeship, sorted by median."""
    _style()
    df = metrics_named[metrics_named["year"] == year].dropna(subset=["gfr"])
    order = df.groupby("voivodeship")["gfr"].median().sort_values(ascending=False).index
    fig, ax = plt.subplots(figsize=(8, 6))
    sns.boxplot(data=df, y="voivodeship", x="gfr", order=order, ax=ax, color=BLUE,
                width=0.6, fliersize=3, boxprops={"alpha": 0.6})
    ax.set(xlabel=LABELS["gfr"], ylabel="")
    ax.set_title(f"County fertility by voivodeship, {year} (sorted by median)")
    return fig


def plot_city_vs_land(metrics_named: pd.DataFrame, year: int) -> Figure:
    """Violin plot: GFR in city counties vs land counties."""
    _style()
    df = metrics_named[metrics_named["year"] == year].dropna(subset=["gfr"])
    fig, ax = plt.subplots(figsize=(6, 4.5))
    sns.violinplot(data=df, x="county_type", y="gfr", hue="county_type", order=["city", "land"],
                   palette=TYPE_COLORS, inner="quartile", ax=ax, legend=False, cut=0)
    counts = df["county_type"].value_counts()
    ax.set_xticks([0, 1], [f"City counties (n={counts.get('city', 0)})",
                           f"Land counties (n={counts.get('land', 0)})"])
    ax.set(xlabel="", ylabel=LABELS["gfr"])
    ax.set_title(f"Fertility in city vs land counties, {year}")
    return fig


def plot_national_trend(national: pd.DataFrame, break_years: list[int] | None = None,
                        break_label: str = "method change", events: dict[int, str] | None = None,
                        rate_col: str = "gfr", rate_label: str = "GFR") -> Figure:
    """Two panels (never a dual axis): national births and a national fertility rate over time.

    ``break_years`` get a dashed grey line and ``break_label`` (e.g. census rebasing);
    ``events`` ({year: label}) get a dotted line with a label (timing markers only).
    """
    _style()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
    ax1.plot(national["year"], national["births"] / 1000, color=BLUE, marker="o", markersize=4)
    ax1.set(ylabel="Live births (thousands)")
    ax2.plot(national["year"], national[rate_col], color=BLUE, marker="o", markersize=4)
    ax2.set(ylabel=rate_label, xlabel="Year")
    ax2.xaxis.set_major_locator(MaxNLocator(integer=True))
    first, last = national["year"].min(), national["year"].max()
    for year in [y for y in (break_years or []) if first <= y <= last]:
        for ax in (ax1, ax2):
            ax.axvline(year, color=NEUTRAL, linestyle="--", linewidth=1)
        ax1.annotate(break_label, (year, ax1.get_ylim()[1]), fontsize=8, color=INK_2,
                     ha="left", va="top", xytext=(3, -3), textcoords="offset points")
    for year, label in (events or {}).items():
        if not first <= year <= last:
            continue
        ax2.axvline(year, color=ORANGE, linestyle=":", linewidth=1.2)
        ax2.annotate(label, (year, ax2.get_ylim()[0]), fontsize=8, color=INK_2, rotation=90,
                     ha="right", va="bottom", xytext=(-2, 3), textcoords="offset points")
    first, last = int(national["year"].min()), int(national["year"].max())
    fig.suptitle(f"Poland: births and fertility, {first}–{last}", fontweight="bold")
    fig.tight_layout()
    return fig


def plot_voiv_small_multiples(voiv_by_year: pd.DataFrame, national: pd.DataFrame | None = None) -> Figure:
    """One small panel per voivodeship; the grey line is Poland's GFR (total births / total women).

    Without ``national`` the grey line is computed from the voivodeships shown, if they
    carry births and women, else it is their mean.
    """
    _style()
    df = voiv_by_year.dropna(subset=["gfr"])
    first, last = int(df["year"].min()), int(df["year"].max())
    if national is not None:
        average = national.set_index("year")["gfr"].loc[first:last]
        reference = "grey = Poland"
    elif {"births", "women_15_49"} <= set(df.columns):
        sums = df.groupby("year")[["births", "women_15_49"]].sum()
        average = sums["births"] / sums["women_15_49"] * 1000
        reference = "grey = all shown"
    else:
        average = df.groupby("year")["gfr"].mean()
        reference = "grey = mean"
    order = sorted(df["voivodeship"].unique(), key=polish_sort_key)
    grid = sns.FacetGrid(df, col="voivodeship", col_order=order, col_wrap=4, height=2, aspect=1.4, sharey=True)
    for ax, name in zip(grid.axes.flat, order):
        part = df[df["voivodeship"] == name]
        ax.plot(average.index, average.values, color=NEUTRAL, linewidth=1)
        ax.plot(part["year"], part["gfr"], color=BLUE)
        ax.set_title(name, fontsize=9)
    grid.set_axis_labels("", "GFR")
    for ax in grid.axes.flat:
        ax.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=4))
    grid.figure.suptitle(f"Fertility trend by voivodeship, {first}–{last} ({reference})",
                         fontweight="bold")
    grid.figure.tight_layout()
    return grid.figure


def plot_wage_vs_gfr(metrics_typed: pd.DataFrame, year: int, x: str = "wage_index") -> Figure:
    """Scatter of an explanatory variable vs GFR with a least-squares line (association only)."""
    _style()
    df = metrics_typed[metrics_typed["year"] == year].dropna(subset=[x, "gfr"])
    fig, ax = plt.subplots(figsize=(8, 5))
    for county_type, color in TYPE_COLORS.items():
        part = df[df["county_type"] == county_type]
        if part.empty:
            continue
        ax.scatter(part[x], part["gfr"], s=28, color=color, alpha=0.75,
                   edgecolor="white", linewidth=0.8, label=f"{county_type} counties")
    if len(df) >= 2:
        slope, intercept = np.polyfit(df[x], df["gfr"], 1)
        xs = np.linspace(df[x].min(), df[x].max(), 50)
        ax.plot(xs, intercept + slope * xs, color=INK, linewidth=1.5, label="linear fit")
        r = df[[x, "gfr"]].corr().iloc[0, 1]
        ax.text(0.99, 0.02, f"Pearson r = {r:.2f}, n = {len(df)}", transform=ax.transAxes,
                ha="right", va="bottom", color=INK_2, fontsize=9)
    ax.set(xlabel=LABELS.get(x, x), ylabel=LABELS["gfr"])
    ax.set_title(f"{LABELS.get(x, x).split(' (')[0]} and fertility: association across counties, {year}")
    ax.legend(frameon=False)
    return fig


def plot_correlation_heatmap(metrics: pd.DataFrame, year: int) -> Figure:
    """Pearson correlations between GFR and the explanatory variables in one year."""
    _style()
    cols = [c for c in LABELS if c in metrics.columns]
    df = metrics.loc[metrics["year"] == year, cols].dropna(axis=1, how="all")
    corr = df.corr()
    names = [LABELS[c].split(" (")[0] for c in corr.columns]
    # lower triangle only: drop the first row/last column (they would be empty) and the 1.00 diagonal
    corr = corr.iloc[1:, :-1]
    upper = np.triu(np.ones_like(corr, dtype=bool), k=1)
    fig, ax = plt.subplots(figsize=(8, 6.5))
    sns.heatmap(corr, mask=upper, ax=ax, cmap=DIVERGING, vmin=-1, vmax=1, center=0, annot=True, fmt=".2f",
                linewidths=2, linecolor="white", xticklabels=names[:-1], yticklabels=names[1:],
                cbar_kws={"label": "Pearson correlation"})
    ax.set(xlabel="", ylabel="")
    ax.grid(False)
    ax.set_title(f"Correlation between county indicators, {year}")
    plt.setp(ax.get_xticklabels(), rotation=35, ha="right")
    fig.tight_layout()
    return fig


def plot_tfr_validation(validation_df: pd.DataFrame, rho: float, y: str = "gfr") -> Figure:
    """Our subregion measure vs the official GUS TFR: does it rank regions the same way?

    ``y`` = "gfr" (crude) or "sfr" (age-standardised ratio).
    """
    _style()
    names = {"gfr": ("our GFR", "Our GFR (births per 1000 women 15–49)"),
             "sfr": ("our age-standardised ratio", "Our age-standardised fertility ratio (Poland = 1)")}
    short, label = names[y]
    year = int(validation_df["year"].max()) if "year" in validation_df else None
    fig, ax = plt.subplots(figsize=(6.5, 5))
    ax.scatter(validation_df["tfr"], validation_df[y], s=36, color=BLUE, edgecolor="white", linewidth=0.8)
    ax.set(xlabel="Official total fertility rate (GUS)", ylabel=label)
    when = f", {year}" if year else ""
    ax.set_title(f"Validation{when}: {short} vs official TFR\n(73 subregions, Spearman ρ = {rho:.2f})")
    return fig


def plot_births_decomposition(decomposition: pd.DataFrame, y0: int, y1: int) -> Figure:
    """Stacked bars: how much of each group's change in births comes from fewer women,
    an older age structure, or lower fertility (shares of the log change, sum = 100%)."""
    _style()
    parts = [("share_women", "Fewer women 15–49", NEUTRAL),
             ("share_age_structure", "Older age structure", ORANGE),
             ("share_fertility", "Lower fertility", BLUE)]
    df = decomposition.iloc[::-1]
    labels = [f"{g}  ({c:+.0f}% births)" for g, c in zip(df["group"], df["births_change_pct"])]
    fig, ax = plt.subplots(figsize=(8.5, 0.6 * len(df) + 2.2))
    left_pos = pd.Series(0.0, index=df.index)
    left_neg = pd.Series(0.0, index=df.index)
    for col, label, color in parts:
        values = df[col]
        left = left_pos.where(values >= 0, left_neg)
        ax.barh(labels, values, left=left, color=color, label=label, edgecolor="white", linewidth=2)
        left_pos = left_pos + values.clip(lower=0)
        left_neg = left_neg + values.clip(upper=0)
    ax.axvline(0, color=INK_2, linewidth=0.8)
    ax.set(xlabel="Share of the change in births (%)", ylabel="")
    ax.set_title(f"Why births changed, {y0}–{y1}: women, age structure, fertility")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=3)
    fig.tight_layout()
    return fig


def save_all(figs: dict[str, Figure], out_dir: Path) -> None:
    """Save every figure as ``<name>.png`` (150 dpi) and close it."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, fig in figs.items():
        fig.savefig(out_dir / f"{name}.png", dpi=150, bbox_inches="tight")
        plt.close(fig)
