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


def classify_all(metrics: pd.DataFrame, y0: int = 2014, y1: int = 2024) -> pd.DataFrame:
    """Classify every county for the period ``y0``–``y1``.

    The national % change is computed from national totals (sum of births /
    sum of women), not from the average of county changes.
    """
    totals = metrics[metrics["year"].isin([y0, y1])].groupby("year")[["births", "women_15_49"]].sum()
    national_gfr = gfr(totals["births"], totals["women_15_49"])
    national_change = (national_gfr[y1] - national_gfr[y0]) / national_gfr[y0] * 100

    end = metrics[metrics["year"] == y1].set_index("county_id")
    median = end["gfr"].median()
    wage_median = end["wage_index"].median()
    changes = change_between(metrics, "gfr", y0, y1).set_index("county_id")

    rows = []
    for county_id in end.index:
        pct = changes["pct_change"].get(county_id, math.nan)
        county_type = classify_county(
            end.at[county_id, "gfr"], median, end.at[county_id, "wage_index"], wage_median,
            pct, national_change,
        )
        rows.append({"county_id": county_id, "period": f"{y0}-{y1}", "type": county_type})
    return pd.DataFrame(rows, columns=["county_id", "period", "type"])


def grade_data_quality(obs_clean: pd.DataFrame, county_id: str, key_vars: list[str]) -> str:
    """Grade A/B/C by the share of (variable, year) values that are missing.

    A value counts as missing if its row is absent or its ``value_clean`` is NaN.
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
    if share <= TYPOLOGY["grade_a_max_missing"]:
        return "A"
    elif share <= TYPOLOGY["grade_b_max_missing"]:
        return "B"
    else:
        return "C"


def detect_anomalies(series: pd.Series, known_break_years: set[int]) -> list[int]:
    """Years where the value jumps by more than ``anomaly_jump_pct`` vs the previous year.

    ``series`` is indexed by year. Years already explained (e.g. a known
    territorial change) are skipped. NaN values are skipped, not compared.
    """
    flagged = []
    previous = None
    for year, value in series.sort_index().items():
        if pd.isna(value):
            continue
        if previous is not None and previous != 0:
            jump = abs(value - previous) / abs(previous) * 100
            if jump > TYPOLOGY["anomaly_jump_pct"] and year not in known_break_years:
                flagged.append(int(year))
        previous = value
    return flagged
