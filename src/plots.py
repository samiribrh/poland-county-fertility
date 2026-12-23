"""The ten static analysis figures (Seaborn/Matplotlib). Each function returns a Figure.

Every figure states its message in the title where the data allow it. Fertility is
shown as the age-standardised ratio (SFR, Poland = 1) unless a figure is about the
crude measure itself. Colours: one blue for a single series; a fixed colour per area
type; a blue–grey–red scale for values above/below a reference. Titles describe
associations, never causes.
"""

from __future__ import annotations

import textwrap
import threading
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.collections import PatchCollection
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Polygon
from matplotlib.ticker import MaxNLocator

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK_2, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#9c9c9c"
DIVERGING = LinearSegmentedColormap.from_list("blue_grey_red", ["#ec4647", "#efefef", "#1b64be"])
AREA_ORDER = ["Metro core", "Suburban ring", "Other city", "Periphery"]
AREA_COLORS = {"Metro core": BLUE, "Suburban ring": ORANGE, "Other city": AQUA, "Periphery": NEUTRAL}
# pyplot and the rcParams set by _style() are global: the dashboard draws for several sessions in
# parallel threads, so it builds and renders each figure while holding this lock.
LOCK = threading.Lock()
PLURAL = {"Metro core": "metro cores", "Suburban ring": "suburban rings", "Other city": "other cities",
          "Periphery": "the periphery"}
BREAK_OFFSET = 0.5        # a census rebasing is a break BETWEEN two years: draw it at year − 0.5

LABELS = {
    "gfr": "GFR (births per 1000 women 15–49)",
    "sfr": "Age-standardised fertility (SFR, Poland = 1)",
    "wage_index": "Average wage (Poland = 100)",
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


def format_r(value: float) -> str:
    """Correlation as text with its sign, never '-0.00' (e.g. '+0.43', '−0.37', '0.00')."""
    if abs(value) < 0.005:
        return "0.00"
    return f"{'+' if value > 0 else '−'}{abs(value):.2f}"


def _minus(text: str) -> str:
    """Typographic minus sign in labels."""
    return text.replace("-", "−")


def _year_ticks(ax, first: int, last: int) -> None:
    """Year ticks every 3 years ending at the last year, none before the first (no empty '2001')."""
    ax.set_xticks([y for y in range(last, first - 1, -3)][::-1])


def _wrap(text: str, width: int = 100) -> str:
    """Wrap a long title line by line, so titles never widen the figure."""
    return "\n".join(textwrap.fill(line, width) for line in text.split("\n"))


def _cv(values: pd.Series) -> float:
    """Coefficient of variation: spread relative to the level."""
    return float(values.std() / values.mean())


# 1 ---------------------------------------------------------------------------
def plot_distribution(metrics: pd.DataFrame, years: tuple[int, int], col: str = "sfr",
                      break_years: tuple[int, ...] = (2010, 2020)) -> Figure:
    """Left: distribution of county fertility in two years. Right: coefficient of variation every year.

    The title states how the spread changed between the two years; census rebasing years are marked.
    """
    _style()
    df = metrics.dropna(subset=[col])
    cv_by_year = df.groupby("year")[col].agg(_cv)
    first, last = years
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.4), gridspec_kw={"width_ratios": [3, 2]})
    both = df[df["year"].isin(years)][col]
    n = df[df["year"] == years[0]]["county_id"].nunique() if "county_id" in df else len(both) // 2
    bins = np.histogram_bin_edges(both, bins=25 if n >= 100 else max(6, n // 3))   # same bins for both years
    for year, color in zip(years, (BLUE, ORANGE), strict=True):
        sns.histplot(df[df["year"] == year][col], ax=ax1, color=color, stat="density", kde=True, alpha=0.35,
                     bins=bins, kde_kws={"cut": 0}, edgecolor="white", label=f"{year}  (CV {cv_by_year[year]:.2f})")
    if col == "sfr":
        ax1.axvline(1.0, color=INK_2, linewidth=0.8)
    ax1.set(xlabel=LABELS.get(col, col), ylabel="Density")
    ax1.legend(title="Year (coefficient of variation)", frameon=True, framealpha=0.9, loc="best")
    ax2.plot(cv_by_year.index, cv_by_year.values, color=BLUE, marker="o", markersize=3)
    for year in [y for y in break_years if cv_by_year.index.min() <= y <= cv_by_year.index.max()]:
        ax2.axvline(year - BREAK_OFFSET, color=NEUTRAL, linestyle="--", linewidth=1)
    ax2.set(ylabel="Coefficient of variation", xlabel="")
    _year_ticks(ax2, int(cv_by_year.index.min()), int(cv_by_year.index.max()))
    ax2.set_title("spread between counties each year (dashed: census rebasing)", fontsize=10,
                  fontweight="normal", color=INK_2)
    step = cv_by_year[last] - cv_by_year[first]
    verb = "unchanged" if abs(step) < 0.01 else "widened" if step > 0 else "narrowed"
    head = f"Spread between counties {verb}"
    fig.suptitle(f"{head} {first}–{last}: CV {cv_by_year[first]:.3f} → {cv_by_year[last]:.3f}"
                 if abs(step) < 0.01 else
                 f"{head} {first}–{last}: CV {cv_by_year[first]:.2f} → {cv_by_year[last]:.2f}", fontweight="bold")
    fig.tight_layout()
    return fig


# 2 ---------------------------------------------------------------------------
def plot_by_voivodeship(metrics_named: pd.DataFrame, year: int, col: str = "sfr") -> Figure:
    """Box plot of counties per voivodeship (boxes = counties) with the voivodeship as a whole (◆, pooled).

    Sorted by the pooled value, which weights counties by their births; Poland = 1 marked;
    the two highest and two lowest counties are named.
    """
    _style()
    df = metrics_named[metrics_named["year"] == year].dropna(subset=[col])
    if col == "sfr" and {"births", "expected_births"} <= set(df.columns):
        sums = df.groupby("voivodeship")[["births", "expected_births"]].sum()
        whole = sums["births"] / sums["expected_births"]
    else:
        whole = df.groupby("voivodeship")[col].median()
    order = list(whole.sort_values(ascending=False).index)
    fig, ax = plt.subplots(figsize=(9.5, 6.8))
    sns.boxplot(data=df, y="voivodeship", x=col, order=order, ax=ax, color=BLUE, width=0.6, fliersize=3,
                boxprops={"alpha": 0.45})
    ax.scatter(whole[order], range(len(order)), marker="D", color=ORANGE, s=40, zorder=5,
               label="voivodeship as a whole")
    if col == "sfr":
        ax.axvline(1.0, color=INK_2, linewidth=1, linestyle="--")
    extremes = pd.concat([df.nlargest(2, col), df.nsmallest(2, col)])
    for _, row in extremes.iterrows():
        births = f" ({row['births']:,.0f} births)" if "births" in row and pd.notna(row["births"]) else ""
        ax.annotate(row["name"].replace("City with powiat status ", "").replace("Powiat ", "") + births,
                    (row[col], order.index(row["voivodeship"])), xytext=(0, 9), textcoords="offset points",
                    fontsize=8, color=INK_2, ha="center")
    ax.set(xlabel=LABELS.get(col, col), ylabel="")
    ax.legend(frameon=False, loc="lower right", fontsize=9)
    ax.set_title(f"Fertility relative to Poland by voivodeship, {year}: highest {order[0]} "
                 f"({whole[order[0]]:.2f}), lowest {order[-1]} ({whole[order[-1]]:.2f})\n"
                 "boxes = counties, ◆ = voivodeship as a whole (sorted)", fontsize=11)
    ax.margins(y=0.04)
    return fig


# 3 ---------------------------------------------------------------------------
def plot_area_type_trends(areas: pd.DataFrame, break_years: list[int] | None = None,
                          total_births: pd.Series | None = None) -> Figure:
    """Two panels: each area type's share of births, and its SFR over time; both titles state a message.

    ``total_births`` (e.g. Poland's births by year) sets the denominator of the shares;
    by default the shares are of the area types shown.
    """
    _style()
    births = areas.pivot(index="year", columns="area_type", values="births")
    denominator = total_births.reindex(births.index) if total_births is not None else births.sum(axis=1)
    share = births.div(denominator, axis=0) * 100
    sfr = areas.pivot(index="year", columns="area_type", values="sfr")
    present = [a for a in AREA_ORDER if a in births.columns]
    first, last = int(share.index.min()), int(share.index.max())
    breaks = [y for y in (break_years or []) if first < y <= last]
    since = min(y for y in sfr.index if y >= breaks[-1]) if breaks else first   # rates on one census base
    # shares of the types shown are a flat 100% for one type and two mirror-image lines for two
    with_shares = total_births is not None or len(present) >= 3
    if with_shares:
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8))
    else:
        fig, ax2 = plt.subplots(figsize=(8, 4.8))
    for area in present:
        ax2.plot(sfr.index, sfr[area], color=AREA_COLORS[area], label=area)
    ax2.set(ylabel=LABELS["sfr"], xlabel="")
    ax2.axhline(1.0, color=INK_2, linewidth=0.8)
    _year_ticks(ax2, first, last)
    for year in breaks:                           # rebasing changes the rate denominators, not birth counts
        ax2.axvline(year - BREAK_OFFSET, color=NEUTRAL, linestyle="--", linewidth=1)
    if breaks and "Metro core" in present:
        ax2.annotate(f"towards {breaks[-1] - 1} big-city women are increasingly\nundercounted, so metro-core "
                     "SFR is too high", (breaks[-1] - 0.9, ax2.get_ylim()[0]), xytext=(0, 6),
                     textcoords="offset points", fontsize=8, color=INK_2, ha="right", va="bottom")
    if len(present) > 1:
        top = sfr.loc[last, present].idxmax()
        panel = (f"{last}: highest in {PLURAL[top]} ({sfr.loc[since, top]:.2f} in {since} → "
                 f"{sfr.loc[last, top]:.2f})")
        bottom = sfr.loc[last, present].idxmin()
        panel += f"; lowest in {PLURAL[bottom]} ({sfr.loc[since, bottom]:.2f} → {sfr.loc[last, bottom]:.2f})"
    else:
        panel = (f"{present[0]}: fertility relative to Poland {sfr.loc[since, present[0]]:.2f} ({since}) → "
                 f"{sfr.loc[last, present[0]]:.2f} ({last})")
    ax2.set_title(_wrap(panel, 62), fontsize=10)
    scope = "of Poland's births" if total_births is not None else "of births shown"
    title = _wrap(panel.replace(f"{last}: highest", f"Fertility relative to Poland, {last}: highest"), 80) \
        if len(present) > 1 else f"Fertility relative to Poland, {since}–{last}"
    if with_shares:
        metro = [a for a in ("Metro core", "Suburban ring") if a in present]
        if len(metro) == 2:
            combined = share[metro].sum(axis=1)
            ax1.plot(combined.index, combined.values, color=INK, linestyle="--", linewidth=1.5,
                     label="Metro core + suburban ring")
            title = (f"Metro cores + suburban rings: share {scope} {combined[first]:.1f}% ({first}) → "
                     f"{combined[last]:.1f}% ({last})")
        else:
            title = f"Births and fertility by area type, {first}–{last}"
        for area in present:
            ax1.plot(share.index, share[area], color=AREA_COLORS[area], label=area)
        ax1.set(ylabel=f"Share {scope} (%)", xlabel="")
        _year_ticks(ax1, first, last)
        ax1.legend(frameon=False, fontsize=9, loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=3)
        fig.suptitle(title, fontweight="bold")
    else:                                   # one panel: its own title carries the message, plus a legend
        ax2.legend(frameon=False, fontsize=9, loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=4)
        if len(present) == 1:
            pass                            # the panel title already states the message
    fig.tight_layout()
    return fig


# 4 ---------------------------------------------------------------------------
def plot_national_trend(national: pd.DataFrame, break_years: list[int] | None = None,
                        break_label: str = "census rebasing", events: dict[int, str] | None = None,
                        rate_col: str = "tfr", rate_label: str = "TFR (children per woman)") -> Figure:
    """Two panels (never a dual axis): national births and the fertility rate; the title states the fall.

    ``break_years`` (census rebasing) are marked on the RATE panel — birth counts are not rebased;
    ``events`` ({year: label}) get a dotted orange line with a label (timing markers only).
    """
    _style()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
    ax1.plot(national["year"], national["births"] / 1000, color=BLUE, marker="o", markersize=4)
    ax1.set(ylabel="Live births (thousands)")
    ax2.plot(national["year"], national[rate_col], color=BLUE, marker="o", markersize=4)
    ax2.set(ylabel=rate_label, xlabel="Year")
    first, last = int(national["year"].min()), int(national["year"].max())
    _year_ticks(ax2, first, last)
    low, high = ax2.get_ylim()
    breaks = [y for y in (break_years or []) if first <= y <= last]
    for year in breaks:
        ax2.axvline(year - BREAK_OFFSET, color=NEUTRAL, linestyle="--", linewidth=1)
    if breaks:                                  # one legend entry instead of labels that collide
        ax2.legend(handles=[Line2D([], [], color=NEUTRAL, linestyle="--", label=break_label)],
                   frameon=False, fontsize=8, loc="upper left")
    rates = national.set_index("year")[rate_col]
    for year, label in (events or {}).items():
        if first <= year <= last:
            ax2.axvline(year, color=ORANGE, linestyle=":", linewidth=1.2)
            at_top = rates.get(year, low) < (low + high) / 2          # put the label away from the line
            on_break = year in breaks                                    # a census line sits just left of it
            ax2.annotate(label, (year, high if at_top else low), fontsize=8, color=INK_2, rotation=90,
                         ha="left" if on_break else "right", va="top" if at_top else "bottom",
                         xytext=(2 if on_break else -2, -3 if at_top else 3), textcoords="offset points")
    by_year = national.set_index("year")
    peak = int(rates.idxmax())
    if peak < last:
        change = (by_year.loc[last, "births"] / by_year.loc[peak, "births"] - 1) * 100
        sign = "−" if change < 0 else "+"
        title = (f"Births {sign}{abs(change):.0f}% and {rate_label.split(' ')[0]} {rates[peak]:.2f} → "
                 f"{rates[last]:.2f} since {peak}")
    else:
        title = f"Poland: births and fertility, {first}–{last}"
    fig.suptitle(title, fontweight="bold")
    fig.tight_layout()
    return fig


# 5 ---------------------------------------------------------------------------
def plot_voiv_small_multiples(voiv_by_year: pd.DataFrame, break_year: int | None = 2020) -> Figure:
    """One small panel per voivodeship: SFR relative to Poland (grey line = 1); the title names the movers."""
    _style()
    df = voiv_by_year.dropna(subset=["sfr"])
    first, last = int(df["year"].min()), int(df["year"].max())
    order = sorted(df["voivodeship"].unique(), key=polish_sort_key)
    columns = min(4, len(order))
    aspect = 1.4 if columns >= 4 else 1.4 * 4 / (columns + 1)          # few panels: wider, still readable
    grid = sns.FacetGrid(df, col="voivodeship", col_order=order, col_wrap=columns, height=2.2,
                         aspect=aspect, sharey=True)
    for ax, name in zip(grid.axes.flat, order, strict=True):
        part = df[df["voivodeship"] == name]
        ax.plot([first, last], [1.0, 1.0], color=NEUTRAL, linewidth=1)
        for year in sorted({2010, break_year} - {None}):          # both census rebasings, as in figs 1 and 4
            if first < year <= last:
                ax.axvline(year - BREAK_OFFSET, color=NEUTRAL, linestyle="--", linewidth=0.8)
        ax.plot(part["year"], part["sfr"], color=BLUE)
        ax.set_title(name, fontsize=9)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=4))
    grid.set_axis_labels("", "SFR")
    wide = df.pivot(index="year", columns="voivodeship", values="sfr")
    if len(order) == 1:
        title = (f"{order[0]}: fertility relative to Poland {wide.loc[first, order[0]]:.2f} ({first}) → "
                 f"{wide.loc[last, order[0]]:.2f} ({last})")
    else:
        change = (wide.loc[last] - wide.loc[first]).sort_values()
        base = min((y for y in wide.index if y >= break_year), default=last) if break_year else last
        with_base = first < base < last

        def path(name: str) -> str:            # 2002 → 2020 → 2025, so each step is on one census base
            steps = [first, base, last] if with_base else [first, last]
            return " → ".join(f"{wide.loc[y, name]:.2f}" for y in steps)

        if change.abs().max() < 0.03:
            title = f"Relative to Poland, the voivodeships barely moved since {first} (all within ±0.03)"
        else:
            low, high = change.index[0], change.index[-1]
            low_word = "largest fall" if change[low] < 0 else "smallest rise"
            high_word = "largest rise" if change[high] > 0 else "smallest fall"
            span = f"{first}→{base}→{last}" if with_base else f"{first}→{last}"
            title = (f"Relative to Poland {span}: {low_word} {low} ({path(low)}), "
                     f"{high_word} {high} ({path(high)})")
            if with_base:
                # since the rebasing: pooled first and last three years (a single year such as 2020 is noisy)
                early = wide.loc[[y for y in wide.index if base <= y < base + 3]].mean()
                late = wide.loc[[y for y in wide.index if y > last - 3]].mean()
                recent = (late - early).abs().max()
                title += (f";\nsince the {base} census base (pooled {base}–{str(base + 2)[-2:]} → "
                          f"{last - 2}–{str(last)[-2:]}) voivodeships moved up to {recent:.2f}")
    grid.figure.suptitle(_wrap(title, 105), fontweight="bold", fontsize=11)
    grid.figure.tight_layout()
    return grid.figure


# 6 ---------------------------------------------------------------------------
def plot_relationship(metrics_named: pd.DataFrame, year: int, x: str = "dwellings_per_1000",
                      y: str = "sfr") -> Figure:
    """Scatter of one explanatory variable vs fertility, coloured by area type, with a linear fit.

    The title gives r overall and the range of r within the area types (does it hold inside each group?).
    """
    _style()
    df = metrics_named[metrics_named["year"] == year].dropna(subset=[x, y])
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    within, sizes = {}, {}
    for area in AREA_ORDER:
        part = df[df["area_type"] == area]
        if not part.empty:
            ax.scatter(part[x], part[y], s=26, color=AREA_COLORS[area], alpha=0.8, edgecolor="white",
                       linewidth=0.6, label=area)
        if len(part) >= 10:            # rank correlation: two extreme counties cannot drive it
            within[area] = part[[x, y]].corr(method="spearman").iloc[0, 1]
            sizes[area] = len(part)
    r = df[[x, y]].corr().iloc[0, 1] if len(df) >= 3 else float("nan")
    if len(df) >= 3:
        slope, intercept = np.polyfit(df[x], df[y], 1)
        xs = np.linspace(df[x].min(), df[x].max(), 50)
        ax.plot(xs, intercept + slope * xs, color=INK, linewidth=1.5, label="linear fit")
        for index, offset in ((df[y].idxmax(), (-12, -10)), (df[y].idxmin(), (10, 4))):   # name the extremes
            row = df.loc[index]
            ax.annotate(row["name"].replace("City with powiat status ", "").replace("Powiat ", ""),
                        (row[x], row[y]), xytext=offset, textcoords="offset points", fontsize=8, color=INK_2,
                        ha="right" if offset[0] < 0 else "left",
                        arrowprops={"arrowstyle": "-", "color": INK_2, "linewidth": 0.6})
    ax.set(xlabel=LABELS.get(x, x), ylabel=LABELS.get(y, y))
    name = LABELS.get(x, x).split(" (")[0]
    inside = ""
    if len(within) > 1:
        low, high = min(within, key=within.get), max(within, key=within.get)
        if within[low] <= -0.3 and within[high] >= 0.3:                # both clearly non-zero
            inside = (f"; inside area types the sign differs ({PLURAL[high]} {format_r(within[high])}, "
                      f"n = {sizes[high]}; {PLURAL[low]} {format_r(within[low])}, n = {sizes[low]})")
        else:
            inside = f"; rank correlation within area types {format_r(within[low])} to {format_r(within[high])}"
    ax.set_title(_wrap(f"{name} and fertility, {year}: r = {format_r(r)} (n = {len(df)}){inside}", 95), fontsize=11)
    ax.legend(frameon=True, framealpha=0.9, fontsize=9, loc="best")
    return fig


# 7 ---------------------------------------------------------------------------
def plot_associations(table: pd.DataFrame, year: int, n: int = 379, strong: float = 0.3) -> Figure:
    """Dot plot: correlation of each variable with SFR, raw and after controls (columns raw, controlled).

    The title names every association with |r| ≥ ``strong`` after controls (the same rule as the
    dashboard text) and the ones near zero; the grey band is the ±1.96/√n zone of "no association".
    """
    _style()
    df = table.sort_values("controlled")
    fig, ax = plt.subplots(figsize=(8.5, 0.55 * len(df) + 1.8))
    positions = np.arange(len(df))
    for i, (low, high) in enumerate(zip(df["raw"], df["controlled"], strict=True)):
        ax.plot([low, high], [i, i], color=GRID, linewidth=3, zorder=1)
    ax.scatter(df["raw"], positions, color=NEUTRAL, s=70, zorder=2, label="raw")
    ax.scatter(df["controlled"], positions, color=BLUE, s=40, zorder=3, label="controlled")
    ax.axvline(0, color=INK_2, linewidth=0.8)
    band = 1.96 / np.sqrt(n)
    ax.axvspan(-band, band, color=GRID, alpha=0.5, zorder=0)
    ax.set_yticks(positions, df.index)
    ax.set(xlabel=f"Correlation with SFR (grey band |r| < {band:.2f}: not distinguishable from 0 with n = {n};\n"
                  "wider in reality, as neighbouring counties are alike)",
           xlim=(-0.8, 0.8))
    short = {v: v.split(" (")[0].split(" per ")[0].split(" /")[0].split(" %")[0] for v in df.index}
    plus = [short[v] for v, r in df["controlled"].sort_values(ascending=False).items() if r >= strong]
    minus = [short[v] for v, r in df["controlled"].sort_values().items() if r <= -strong]
    zero = [short[v].lower() for v, r in df["controlled"].items() if abs(r) < band]
    parts = ([" and ".join(plus) + " (+)"] if plus else []) + ([" and ".join(minus) + " (−)"] if minus else [])
    message = ", ".join(parts) if parts else f"no association reaches |r| {strong}"
    message = message[:1] + message[1:].lower()             # one capital: it is a sentence
    if parts and zero:
        message += f"; {' and '.join(zero)} ≈ 0"
    ax.set_title(_wrap(f"What goes with fertility, {year}: {message}\n(controlled for urbanisation and the share "
                       "of women aged 25–34)", 95), fontsize=11)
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
    _year_ticks(ax2, int(rho.index.min()), int(rho.index.max()))
    ax2.legend(frameon=False)
    ax2.set_title("rank agreement over time", fontsize=11)
    fig.suptitle("Consistency check with GUS's official TFR: the age-standardised measure keeps the ranking",
                 fontweight="bold")
    fig.tight_layout()
    return fig


# 9 ---------------------------------------------------------------------------
def plot_births_decomposition(decomposition: pd.DataFrame, y0: int, y1: int) -> Figure:
    """Stacked bars in percentage points: each bar adds up to the group's change in births.

    Rows in a fixed order (Poland, selection, area types); the title states the share of the
    fall that is lower fertility.
    """
    _style()
    parts = [("share_women", "Change in number of women 15–49", NEUTRAL),
             ("share_age_structure", "Change in their age structure", ORANGE),
             ("share_fertility", "Change in fertility (age-adjusted)", BLUE)]
    order = ["Poland", "Selected counties"] + AREA_ORDER
    df = decomposition.assign(rank=decomposition["group"].map(lambda g: order.index(g) if g in order else 99))
    df = df.sort_values("rank").iloc[::-1].reset_index(drop=True)
    labels = [_minus(f"{g}  ({c:+.0f}% births)") for g, c in zip(df["group"], df["births_change_pct"], strict=True)]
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
    falling = df[df["births_change_pct"] < 0]
    if len(falling):
        low, high = falling["share_fertility"].min(), falling["share_fertility"].max()
        span = f"{low:.0f}%" if round(low) == round(high) else f"{low:.0f}–{high:.0f}%"
        title = f"Births {y0}–{y1}: lower fertility explains {span} of the fall"
        areas_only = df[df["group"].isin(AREA_ORDER)]
        if len(areas_only) > 1:
            def points(col: str) -> pd.Series:                     # share of the change → percentage points
                return areas_only[col] / 100 * areas_only["births_change_pct"]

            women, fertility = points("share_women"), points("share_fertility")
            groups = areas_only["group"].to_numpy()
            least = groups[areas_only["births_change_pct"].to_numpy().argmax()]
            women_by = dict(zip(groups, women, strict=True))
            fert_by = dict(zip(groups, fertility, strict=True))
            reason = ("the most favourable change in women" if women_by[least] == max(women_by.values()) else
                      "the smallest fertility fall" if fert_by[least] == max(fert_by.values()) else
                      "a mix of both")
            title += (f" everywhere;\n{PLURAL[least]} lost fewest births, with {reason} "
                      + _minus(f"(women {women_by[least]:+.0f}, fertility {fert_by[least]:+.0f} points)"))
    else:
        title = f"Why births changed, {y0}–{y1}"
    fig.suptitle(title, fontweight="bold", fontsize=12)
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, fontsize=9)
    fig.tight_layout()
    return fig


# 10 --------------------------------------------------------------------------
def plot_county_map(geojson: dict, values: pd.DataFrame, label: str, title: str,
                    center: float | None = None, limits: tuple[float, float] | None = None,
                    outlines: bool = False, place_labels: dict[str, str] | None = None) -> Figure:
    """Static county map: polygons coloured by ``values`` (teryt, value); counties without a value grey.

    With ``center`` (e.g. 1.0 for SFR) a red–grey–blue scale shows below/above the reference;
    ``limits`` clips the scale so a few extreme counties do not wash out the rest.
    """
    _style()
    lookup = dict(zip(values["teryt"], values["value"], strict=True))
    patches, colours = [], []
    for feature in geojson["features"]:
        geometry = feature["geometry"]
        polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
        value = lookup.get(feature["properties"]["terc"])
        for polygon in polygons:
            patches.append(Polygon(np.array(polygon[0]), closed=True))
            colours.append(np.nan if value is None or pd.isna(value) else value)
    colours = np.array(colours, dtype=float)
    vmin, vmax = limits if limits else (np.nanmin(colours), np.nanmax(colours))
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
    if outlines:                                   # voivodeship borders, so a reader can place the counties
        from matplotlib.collections import LineCollection

        from src.geo import region_outlines
        ax.add_collection(LineCollection(region_outlines(geojson), colors=INK, linewidths=0.7))
    for terc, text in (place_labels or {}).items():     # e.g. a few cities for orientation
        feature = next((f for f in geojson["features"] if f["properties"]["terc"] == terc), None)
        if feature is not None:
            geometry = feature["geometry"]
            ring = np.array((geometry["coordinates"] if geometry["type"] == "Polygon"
                             else geometry["coordinates"][0])[0])
            ax.annotate(text, ring.mean(axis=0), xytext=(6, 0), textcoords="offset points", fontsize=7, color=INK,
                        ha="left", va="center",                 # right of the city, not over its neighbours
                        bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.7})
    ax.autoscale_view()
    ax.set_aspect(1.6)                      # degrees of longitude are shorter than latitude in Poland
    ax.axis("off")
    extend = "both" if limits else "neither"
    fig.colorbar(collection, ax=ax, orientation="horizontal", fraction=0.04, pad=0.02, label=label, extend=extend)
    ax.set_title(title, fontsize=11)
    return fig


def save_all(figs: dict[str, Figure], out_dir: Path) -> None:
    """Save every figure as ``<name>.png`` (150 dpi) and close it."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, fig in figs.items():
        fig.savefig(out_dir / f"{name}.png", dpi=150, bbox_inches="tight")
        plt.close(fig)
