"""Business rules of the project, written as explicit if/else and loops.

- classify_county: puts each county into one of five types
- grade_data_quality: A/B/C grade from the share of missing values
- detect_anomalies: suspicious year-to-year jumps (possible unnoticed border changes)

All thresholds come from config.TYPOLOGY, so the rules can be tuned in one place.
"""

from __future__ import annotations

import math

import pandas as pd

from src.config import TYPOLOGY, YEARS
from src.metrics import change_between, gfr


def classify_county(
    gfr_value: float, gfr_median: float, wage_index: float, wage_median: float,
    pct_change: float, national_pct_change: float,
) -> str:
    """Return the county type. Rules are checked in order; the first match wins.

    "Prosperous" means wages at or above the MEDIAN county (not the national
    average of 100, which a few big cities pull up: only ~28 of 380 counties exceed it).
    """
    inputs = [gfr_value, gfr_median, wage_index, wage_median, pct_change, national_pct_change]
    if any(x is None or math.isnan(x) for x in inputs):
        return "Insufficient data"
    if pct_change < national_pct_change - TYPOLOGY["fast_decline_margin_pp"]:
        return "Fast decline"
    rich = wage_index >= wage_median
    fertile = gfr_value >= gfr_median
    if rich and fertile:
        return "Prosperous & fertile"
    elif rich and not fertile:
        return "Prosperous, low fertility"
    elif not rich and fertile:
        return "Resilient"
    else:
        return "Struggling"


def pooled_window_gfr(metrics: pd.DataFrame, years: range) -> pd.Series:
    """GFR per county over a multi-year window: sum of births / sum of women (smooths small-county noise)."""
    window = metrics[metrics["year"].isin(list(years))]
    sums = window.groupby("county_id")[["births", "women_15_49"]].sum(min_count=len(years))
    return gfr(sums["births"], sums["women_15_49"])


def classify_all(metrics: pd.DataFrame, start: range = range(2013, 2016),
                 end: range = range(2022, 2025)) -> pd.DataFrame:
    """Classify every county comparing two pooled 3-year windows (default 2013–15 vs 2022–24).

    Pooling avoids typing a small county by one noisy year. The national change
    is computed from national totals, not from the average of county changes.
    """
    start_gfr, end_gfr = pooled_window_gfr(metrics, start), pooled_window_gfr(metrics, end)
    totals = {}
    for label, years in (("start", start), ("end", end)):
        window = metrics[metrics["year"].isin(list(years))]
        totals[label] = float(gfr(pd.Series([window["births"].sum()]), pd.Series([window["women_15_49"].sum()]))[0])
    national_change = (totals["end"] - totals["start"]) / totals["start"] * 100

    wages = metrics[metrics["year"] == end[-1]].set_index("county_id")["wage_index"]
    gfr_median, wage_median = end_gfr.median(), wages.median()
    period = f"{start[0]}-{start[-1]} vs {end[0]}-{end[-1]}"

    rows = []
    for county_id in end_gfr.index:
        before, after = start_gfr.get(county_id, math.nan), end_gfr[county_id]
        pct = (after - before) / before * 100 if before and not math.isnan(before) else math.nan
        county_type = classify_county(after, gfr_median, wages.get(county_id, math.nan), wage_median,
                                      pct, national_change)
        rows.append({"county_id": county_id, "period": period, "type": county_type})
    return pd.DataFrame(rows, columns=["county_id", "period", "type"])


def grade_data_quality(obs_clean: pd.DataFrame, county_id: str, key_vars: list[str],
                       mean_births: float | None = None) -> str:
    """Grade A/B/C by the share of (variable, year) values that are missing.

    A value counts as missing if its row is absent or its ``value_clean`` is NaN.
    A small county (fewer than ``small_county_births`` births a year on average)
    gets at most "B": its rates are noisy from year to year.
    """
    rows = obs_clean[obs_clean["county_id"] == county_id]
    present = {(v, y) for v, y, x in zip(rows["variable"], rows["year"], rows["value_clean"]) if pd.notna(x)}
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
