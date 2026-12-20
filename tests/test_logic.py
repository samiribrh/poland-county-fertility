"""Tests for the business rules: county typology, data-quality grade, anomaly detection."""

import math

import pandas as pd
import pytest

from src.config import YEARS
from src.logic import classify_all, classify_county, detect_anomalies, grade_data_quality

NAN = math.nan
MEDIAN = 40.0
NATIONAL = -20.0  # national GFR % change 2014→2024
WAGE_MEDIAN = 100.0


@pytest.mark.parametrize(
    "gfr_value, wage, pct, expected",
    [
        (NAN, 100.0, -10.0, "Insufficient data"),
        (45.0, 120.0, -40.0, "Fast decline"),          # decline rule wins over everything
        (45.0, 110.0, -15.0, "Prosperous & fertile"),
        (35.0, 110.0, -15.0, "Prosperous, low fertility"),
        (45.0, 90.0, -15.0, "Resilient"),
        (35.0, 90.0, -15.0, "Struggling"),
    ],
)
def test_classify_county_branches(gfr_value, wage, pct, expected):
    assert classify_county(gfr_value, MEDIAN, wage, WAGE_MEDIAN, pct, NATIONAL) == expected


def test_fast_decline_boundary_is_strict():
    # exactly national - margin (−30) is NOT fast decline
    assert classify_county(45.0, MEDIAN, 110.0, WAGE_MEDIAN, -30.0, NATIONAL) == "Prosperous & fertile"


def test_classify_all_uses_national_change():
    metrics = pd.DataFrame(
        {
            "county_id": ["A", "A", "B", "B"],
            "year": [2014, 2024, 2014, 2024],
            "gfr": [50.0, 25.0, 40.0, 38.0],      # A: −50%, B: −5%
            "wage_index": [100.0, 110.0, 90.0, 90.0],
            "births": [50.0, 25.0, 40.0, 38.0],
            "women_15_49": [1000.0, 1000.0, 1000.0, 1000.0],
        }
    )
    out = classify_all(metrics).set_index("county_id")
    # national GFR: 90/2000 → 63/2000 = −30%; A is −50% < −40% → fast decline
    assert out.loc["A", "type"] == "Fast decline"
    assert out.loc["A", "period"] == "2014-2024"
    assert out.loc["B", "type"] == "Resilient"


def test_wage_threshold_is_county_median_not_100():
    # every county below the national index 100, but split by the county median (85)
    assert classify_county(45.0, MEDIAN, 88.0, 85.0, -15.0, NATIONAL) == "Prosperous & fertile"
    assert classify_county(45.0, MEDIAN, 80.0, 85.0, -15.0, NATIONAL) == "Resilient"


def _obs(missing_share: float) -> pd.DataFrame:
    n = len(YEARS)
    n_missing = round(missing_share * n * 2)
    values = [NAN] * n_missing + [1.0] * (2 * n - n_missing)
    return pd.DataFrame(
        {
            "county_id": ["A"] * 2 * n,
            "variable": ["births"] * n + ["wage_index"] * n,
            "year": YEARS * 2,
            "value_clean": values,
        }
    )


def test_grade_boundaries():
    key = ["births", "wage_index"]
    assert grade_data_quality(_obs(0.0), "A", key) == "A"
    # 46 values: 2 missing = 4.3% → A, 3 missing = 6.5% → B, 10 missing = 21.7% → C
    df = _obs(0.0)
    df.loc[:1, "value_clean"] = NAN
    assert grade_data_quality(df, "A", key) == "A"
    df.loc[:2, "value_clean"] = NAN
    assert grade_data_quality(df, "A", key) == "B"
    df.loc[:9, "value_clean"] = NAN
    assert grade_data_quality(df, "A", key) == "C"


def test_grade_counts_absent_years_as_missing():
    df = _obs(0.0)
    df = df[df["year"] != 2002]            # rows not even present
    assert grade_data_quality(df, "A", ["births", "wage_index"]) == "A"  # 2/46 = 4.3%
    df = df[~df["year"].isin([2003, 2004])]  # 6/46 = 13% → B
    assert grade_data_quality(df, "A", ["births", "wage_index"]) == "B"


def test_detect_anomalies():
    series = pd.Series([100.0, 100.0, 40.0, 40.0], index=[2002, 2003, 2004, 2005])
    assert detect_anomalies(series, set()) == [2004]
    assert detect_anomalies(series, {2004}) == []


def test_detect_anomalies_skips_nan():
    series = pd.Series([100.0, NAN, 100.0], index=[2002, 2003, 2004])
    assert detect_anomalies(series, set()) == []
