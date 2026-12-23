"""Tests for the business rules: county typology, data-quality grade, anomaly detection."""

import math

import pandas as pd
import pytest

from src.config import YEARS
from src.logic import (
    Window,
    classify_all,
    classify_county,
    detect_anomalies,
    grade_data_quality,
)

NAN = math.nan
MEDIAN = 40.0
NATIONAL = -20.0  # national GFR % change 2014→2024
WAGE_MEDIAN = 100.0


@pytest.mark.parametrize(
    "gfr_value, wage, pct, expected",
    [
        (NAN, 100.0, -10.0, "Insufficient data"),
        (45.0, 120.0, -40.0, "Faster decline"),          # decline rule wins over everything
        (45.0, 110.0, -15.0, "Higher wage, higher fertility"),
        (35.0, 110.0, -15.0, "Higher wage, lower fertility"),
        (45.0, 90.0, -15.0, "Lower wage, higher fertility"),
        (35.0, 90.0, -15.0, "Lower wage, lower fertility"),
    ],
)
def test_classify_county_branches(gfr_value, wage, pct, expected):
    assert classify_county(gfr_value, MEDIAN, wage, WAGE_MEDIAN, pct, NATIONAL) == expected


def test_fast_decline_boundary_is_strict():
    # exactly national - margin (−30) is NOT fast decline
    assert classify_county(45.0, MEDIAN, 110.0, WAGE_MEDIAN, -30.0, NATIONAL) == "Higher wage, higher fertility"


def test_classify_all_uses_national_change():
    metrics = pd.DataFrame(
        {
            "county_id": ["A", "A", "B", "B"],
            "year": [2014, 2024, 2014, 2024],
            "gfr": [50.0, 25.0, 40.0, 38.0],      # A: −50%, B: −5%
            "wage_index": [100.0, 110.0, 90.0, 90.0],
            "births": [5000.0, 2500.0, 4000.0, 3800.0],          # large enough to classify (300+ a year)
            "women_15_49": [100000.0, 100000.0, 100000.0, 100000.0],
        }
    )
    out = classify_all(metrics, start=Window(2014, 2014), end=Window(2024, 2024), rate="gfr").set_index("county_id")
    # national GFR: 90/2000 → 63/2000 = −30%; A is −50% < −40% → fast decline
    assert out.loc["A", "type"] == "Faster decline"
    assert out.loc["A", "period"] == "2014 vs 2024"
    assert out.loc["B", "type"] == "Lower wage, higher fertility"


def test_wage_threshold_is_county_median_not_100():
    # every county below the national index 100, but split by the county median (85)
    assert classify_county(45.0, MEDIAN, 88.0, 85.0, -15.0, NATIONAL) == "Higher wage, higher fertility"
    assert classify_county(45.0, MEDIAN, 80.0, 85.0, -15.0, NATIONAL) == "Lower wage, higher fertility"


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


def test_classify_all_uses_pooled_three_year_windows():
    # county A: one bad final year only; pooled 2022-24 is close to pooled 2013-15 → not "Faster decline"
    rows = []
    for cid, series in {"A": {2013: 40, 2014: 40, 2015: 40, 2022: 40, 2023: 40, 2024: 16},
                        "B": {2013: 40, 2014: 40, 2015: 40, 2022: 32, 2023: 32, 2024: 32}}.items():
        for year, births in series.items():
            rows.append({"county_id": cid, "year": year, "births": float(births), "women_15_49": 1000.0,
                         "gfr": births, "wage_index": 100.0})
    out = classify_all(pd.DataFrame(rows), start=Window(2013, 2015), end=Window(2022, 2024),
                       rate="gfr").set_index("county_id")
    assert out.loc["A", "period"] == "2013–15 vs 2022–24"
    assert out.loc["A", "type"] != "Faster decline"


def test_grade_small_county_capped_at_b():
    df = _obs(0.0)
    assert grade_data_quality(df, "A", ["births", "wage_index"], mean_births=150.0) == "B"
    assert grade_data_quality(df, "A", ["births", "wage_index"], mean_births=900.0) == "A"


def test_detect_anomalies_custom_threshold():
    series = pd.Series([100.0, 115.0, 116.0], index=[2002, 2003, 2004])
    assert detect_anomalies(series, set()) == []
    assert detect_anomalies(series, set(), threshold_pct=10.0) == [2003]



def test_window_years_and_label():
    w = Window(2023, 2025)
    assert w.years == [2023, 2024, 2025]
    assert w.label == "2023–25"
    assert Window(2024, 2024).label == "2024"


def test_classify_all_age_standardised_uses_expected_births():
    # same births and women, but B has an older age structure (fewer expected births) → higher SFR
    rows = []
    for cid, expected, wage in (("A", 50.0, 95.0), ("B", 25.0, 80.0)):
        for year in (2020, 2021, 2022, 2023, 2024, 2025):
            rows.append({"county_id": cid, "year": year, "births": 40.0, "women_15_49": 1000.0,
                         "expected_births": expected, "gfr": 40.0, "wage_index": wage})
    out = classify_all(pd.DataFrame(rows), start=Window(2020, 2022), end=Window(2023, 2025)).set_index("county_id")
    assert out.loc["B", "type"] == "Lower wage, higher fertility"
    assert out.loc["A", "type"] == "Higher wage, lower fertility"



def test_small_county_fall_is_not_called_faster_decline():
    # a 10%+ relative fall in a county with 150 births a year is within its chance variation
    small = classify_county(45.0, MEDIAN, 110.0, WAGE_MEDIAN, -40.0, NATIONAL, births_per_year=150)
    large = classify_county(45.0, MEDIAN, 110.0, WAGE_MEDIAN, -40.0, NATIONAL, births_per_year=900)
    assert small == "Higher wage, higher fertility" and large == "Faster decline"


def test_classify_all_passes_births_per_year():
    rows = []
    for cid, births in (("big", 1000.0), ("small", 100.0)):
        for year, factor in ((2014, 1.0), (2024, 0.5)):
            rows.append({"county_id": cid, "year": year, "births": births * factor, "expected_births": births,
                         "wage_index": 90.0})
    rows += [{"county_id": "flat", "year": y, "births": 800.0, "expected_births": 800.0, "wage_index": 90.0}
             for y in (2014, 2024)]
    out = classify_all(pd.DataFrame(rows), start=Window(2014, 2014), end=Window(2024, 2024)).set_index("county_id")
    assert out.loc["big", "type"] == "Faster decline" and out.loc["small", "type"] != "Faster decline"


def test_change_z_counts_the_noise_of_the_start_window_too():
    from src.logic import change_z

    # unchanged relative fertility → z = 0
    assert change_z(100, 100.0, 100, 100.0) == pytest.approx(0.0)
    # 81 vs expected 100 from a start window of 100 births: var = 100 + (100/100)² × 100 = 200
    assert change_z(100, 100.0, 81, 100.0) == pytest.approx(-19 / math.sqrt(200))
    # with a perfectly known start (huge start window) it approaches the one-window Poisson z
    assert change_z(10**8, 10.0**8, 81, 100.0) == pytest.approx(-1.9, abs=1e-3)
    assert math.isnan(change_z(0, 0.0, 10, 5.0))


def test_relative_jumps_flag_a_county_that_breaks_away_from_poland():
    from src.logic import relative_jumps

    years = list(range(2020, 2026))
    national = pd.Series([100.0, 95, 90, 85, 78, 72], index=years)          # Poland falling
    steady = pd.Series([1000.0, 950, 900, 850, 780, 720], index=years)      # moves with Poland
    breaks = pd.Series([1000.0, 950, 900, 850, 1000, 990], index=years)     # +18% in 2024 while Poland −8%
    small = pd.Series([100.0, 95, 90, 85, 95, 94], index=years)             # same shape, too few births
    assert relative_jumps(steady, national) == []
    assert relative_jumps(breaks, national) == [2024]
    assert relative_jumps(small, national) == []
