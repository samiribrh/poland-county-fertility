"""Business rules of the project, written as explicit if/else and loops.

- classify_county: puts each county into one of five types
- grade_data_quality: A/B/C grade from the share of missing values
- detect_anomalies: suspicious year-to-year jumps (possible unnoticed border changes)

All thresholds come from config.TYPOLOGY, so the rules can be tuned in one place.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from src.config import TYPOLOGY, YEARS


@dataclass(frozen=True)
class Window:
    """A block of consecutive years whose values are pooled (summed) before dividing."""

    first: int
    last: int

    @property
    def years(self) -> list[int]:
        return list(range(self.first, self.last + 1))

    @property
    def label(self) -> str:
        """'2023–25' for a window, '2024' for a single year."""
        return str(self.first) if self.first == self.last else f"{self.first}–{str(self.last)[-2:]}"


# default comparison: both windows after the 2020 census rebasing (one population base)
START_WINDOW = Window(2020, 2022)
END_WINDOW = Window(2023, 2025)

# denominator column and multiplier for each pooled rate
RATES = {"gfr": ("women_15_49", 1000.0), "sfr": ("expected_births", 1.0)}


def classify_county(
    level: float, level_median: float, wage_index: float, wage_median: float,
    pct_change: float, national_pct_change: float, births_per_year: float | None = None,
) -> str:
    """Return the county type. Rules are checked in order; the first match wins.

    1. any input missing                        → "Insufficient data"
    2. change > margin worse than the country,
       in a county large enough to measure it   → "Faster decline"
       (below ``small_county_births`` births a year a 10% relative fall is within chance
       variation: 14% of such counties cross it, against 1% of larger ones)
    3–6. wage above/below the MEDIAN county × fertility above/below the median county.
    The wage threshold is the median county, not the national average (index 100),
    which a few big cities pull up: only 28 of 379 counties exceed 100 (2025).
    The wage index is workplace-based (wages paid by firms located in the county).
    """
    inputs = [level, level_median, wage_index, wage_median, pct_change, national_pct_change]
    if any(x is None or math.isnan(x) for x in inputs):
        return "Insufficient data"
    large_enough = births_per_year is None or births_per_year >= TYPOLOGY["small_county_births"]
    if large_enough and pct_change < national_pct_change - TYPOLOGY["fast_decline_margin_pp"]:
        return "Faster decline"
    wage_part = "Higher wage" if wage_index >= wage_median else "Lower wage"
    fertility_part = "higher fertility" if level >= level_median else "lower fertility"
    return f"{wage_part}, {fertility_part}"


def pooled_rate(metrics: pd.DataFrame, window: Window, rate: str = "sfr") -> pd.Series:
    """Rate per county over a window: Σ births / Σ denominator (smooths small-county noise).

    rate="gfr": births per 1000 women 15–49; rate="sfr": observed / expected births.
    A county-year counts only if both numerator and denominator are known.
    """
    denominator, scale = RATES[rate]
    data = metrics[metrics["year"].isin(window.years)].dropna(subset=["births", denominator])
    sums = data.groupby("county_id")[["births", denominator]].sum()
    complete = data.groupby("county_id").size() == len(window.years)
    rates = sums["births"] / sums[denominator].where(sums[denominator] > 0) * scale
    return rates.where(complete)


def national_pooled_rate(metrics: pd.DataFrame, window: Window, rate: str = "sfr") -> float:
    """The same pooled rate for the whole country (total births / total denominator)."""
    denominator, scale = RATES[rate]
    data = metrics[metrics["year"].isin(window.years)].dropna(subset=["births", denominator])
    return float(data["births"].sum() / data[denominator].sum() * scale)


def classify_all(metrics: pd.DataFrame, start: Window = START_WINDOW, end: Window = END_WINDOW,
                 rate: str = "sfr") -> pd.DataFrame:
    """Classify every county by comparing two pooled windows.

    Defaults: the age-standardised fertility ratio (SFR), 2020–22 vs 2023–25. Both
    windows lie after the 2020 census rebasing, so the change is on one population base.
    """
    start_rate, end_rate = pooled_rate(metrics, start, rate), pooled_rate(metrics, end, rate)
    national_start = national_pooled_rate(metrics, start, rate)
    national_change = (national_pooled_rate(metrics, end, rate) - national_start) / national_start * 100

    wages = metrics[metrics["year"] == end.last].set_index("county_id")["wage_index"]
    births_per_year = metrics[metrics["year"].isin(end.years)].groupby("county_id")["births"].mean()
    level_median, wage_median = end_rate.median(), wages.median()

    rows = []
    for county_id in end_rate.index:
        before, after = start_rate.get(county_id, math.nan), end_rate[county_id]
        pct = (after - before) / before * 100 if before and not math.isnan(before) else math.nan
        county_type = classify_county(after, level_median, wages.get(county_id, math.nan), wage_median,
                                      pct, national_change, births_per_year.get(county_id))
        rows.append({"county_id": county_id, "period": f"{start.label} vs {end.label}", "type": county_type})
    return pd.DataFrame(rows, columns=["county_id", "period", "type"])


def change_z(births_start: float, expected_start: float, births_end: float, expected_end: float) -> float:
    """How unusual is a county's change in relative fertility between two windows?

    Expected end births if relative fertility stayed the same: Ê = expected_end × births_start / expected_start.
    Both windows' births are random (Poisson), so Var(births_end − Ê) = Ê + (expected_end / expected_start)² ×
    births_start; treating the start window as exact would overstate how unusual changes are.
    """
    if not expected_start or expected_start <= 0 or math.isnan(expected_start) or births_start <= 0:
        return math.nan
    ratio = expected_end / expected_start
    predicted = ratio * births_start
    return (births_end - predicted) / math.sqrt(predicted + ratio ** 2 * births_start)


def relative_jumps(births: pd.Series, national: pd.Series, z_threshold: float = 4.5) -> list[int]:
    """Years in which a county's births broke away from Poland's trend beyond chance.

    Expected births in year t = births in t−1 × Poland's change; both years' counts are Poisson,
    so z = change_z(births t−1, Poland t−1, births t, Poland t). With ~379 counties × 23 years of
    tests, |z| ≥ 4.5 (about a Bonferroni 5% level) keeps only real breaks, e.g. births +11% in a
    year when Poland's fell 8%, that the plain 30% jump check misses.
    """
    years = [y for y in births.index if y - 1 in births.index and y in national.index and y - 1 in national.index]
    return [int(y) for y in years
            if abs(change_z(births[y - 1], national[y - 1], births[y], national[y])) >= z_threshold]


def grade_data_quality(obs_clean: pd.DataFrame, county_id: str, key_vars: list[str],
                       mean_births: float | None = None) -> str:
    """Grade A/B/C by the share of (variable, year) values that are missing.

    A value counts as missing if its row is absent or its ``value_clean`` is NaN.
    A small county (fewer than ``small_county_births`` births a year on average)
    gets at most "B": its rates are noisy from year to year.
    """
    rows = obs_clean[obs_clean["county_id"] == county_id]
    present = {(v, y) for v, y, x in zip(rows["variable"], rows["year"], rows["value_clean"], strict=True)
               if pd.notna(x)}
    expected = 0
    missing = 0
    for variable in key_vars:
        for year in YEARS:
            expected += 1
            if (variable, year) not in present:
                missing += 1
    share = missing / expected if expected else 1.0
    small = mean_births is not None and mean_births < TYPOLOGY["small_county_births"]
    if share <= TYPOLOGY["grade_a_max_missing"] and not small:
        return "A"
    elif share <= TYPOLOGY["grade_b_max_missing"]:
        return "B"
    else:
        return "C"


def detect_anomalies(series: pd.Series, known_break_years: set[int],
                     threshold_pct: float | None = None) -> list[int]:
    """Years where the value jumps by more than ``threshold_pct`` (default: anomaly_jump_pct) vs the previous year.

    ``series`` is indexed by year. Years already explained (e.g. a known
    territorial change) are skipped. NaN values are skipped, not compared.
    """
    limit = TYPOLOGY["anomaly_jump_pct"] if threshold_pct is None else threshold_pct
    flagged = []
    previous = None
    for year, value in series.sort_index().items():
        if pd.isna(value):
            continue
        if previous is not None and previous != 0:
            jump = abs(value - previous) / abs(previous) * 100
            if jump > limit and year not in known_break_years:
                flagged.append(int(year))
        previous = value
    return flagged
