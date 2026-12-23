"""Tests for fertility metrics and the validation against the official TFR."""

import math

import numpy as np
import pandas as pd
import pytest

from src.metrics import (
    build_county_metrics,
    gfr,
)

WOMEN = ["women_15_19", "women_20_24", "women_25_29", "women_30_34",
         "women_35_39", "women_40_44", "women_45_49"]


def harmonised(county_id, year, values: dict):
    return [{"county_id": county_id, "variable": k, "year": year, "value": v} for k, v in values.items()]


def test_gfr_basic():
    assert gfr(pd.Series([50.0]), pd.Series([1000.0])).iloc[0] == 50.0


def test_gfr_zero_women_is_nan():
    result = gfr(pd.Series([5.0, 5.0]), pd.Series([0.0, float("nan")]))
    assert result.isna().all()


def test_build_metrics_sums_women_age_groups():
    values = {"births": 70.0, "population": 10_000.0, **{w: 200.0 for w in WOMEN}}
    m = build_county_metrics(pd.DataFrame(harmonised("A", 2024, values)))
    row = m.iloc[0]
    assert row["women_15_49"] == 1400.0
    assert row["gfr"] == pytest.approx(50.0)
    assert row["crude_birth_rate"] == pytest.approx(7.0)


def test_missing_variable_column_is_nan():
    values = {"births": 70.0, **{w: 200.0 for w in WOMEN}}
    m = build_county_metrics(pd.DataFrame(harmonised("A", 2024, values)))
    assert "unemployment" in m.columns
    assert m["unemployment"].isna().all()


def test_missing_age_group_gives_nan_gfr():
    values = {"births": 70.0, **{w: 200.0 for w in WOMEN[:-1]}}  # 45-49 missing
    m = build_county_metrics(pd.DataFrame(harmonised("A", 2024, values)))
    assert math.isnan(m.iloc[0]["gfr"])



def test_nursery_indicator_per_1000_converted_to_per_100():
    values = {"births": 1.0, "nursery_places_per_1000": 250.0}
    m = build_county_metrics(pd.DataFrame(harmonised("A", 2024, values)))
    assert m.iloc[0]["nursery_places_per_100"] == pytest.approx(25.0)


def test_build_metrics_adds_age_standardised_rates():
    asfr = pd.DataFrame({w: [0.01] for w in WOMEN}, index=pd.Index([2024], name="year"))
    values = {"births": 21.0, **{w: 200.0 for w in WOMEN}}       # expected = 7 × 200 × 0.01 = 14
    m = build_county_metrics(pd.DataFrame(harmonised("A", 2024, values)), asfr=asfr)
    row = m.iloc[0]
    assert row["expected_births"] == pytest.approx(14.0)
    assert row["sfr"] == pytest.approx(1.5)
    assert row["tfr_std"] == pytest.approx(1.5 * 5 * 0.07)


def test_build_metrics_without_asfr_has_nan_sfr():
    m = build_county_metrics(pd.DataFrame(harmonised("A", 2024, {"births": 1.0, **{w: 1.0 for w in WOMEN}})))
    assert m["sfr"].isna().all()


def test_partial_corr_removes_a_confounder():
    from src.metrics import partial_corr

    rng = np.random.default_rng(1)
    z = rng.normal(size=500)                         # confounder
    df = pd.DataFrame({"z": z, "x": z + rng.normal(scale=0.3, size=500), "y": z + rng.normal(scale=0.3, size=500)})
    assert df[["x", "y"]].corr().iloc[0, 1] > 0.8    # strongly correlated through z ...
    assert abs(partial_corr(df, "x", "y", ["z"])) < 0.1   # ... but not once z is controlled


def test_association_table_columns():
    from src.metrics import association_table

    rng = np.random.default_rng(2)
    df = pd.DataFrame({"sfr": rng.normal(size=50), "a": rng.normal(size=50), "urban_share": rng.normal(size=50)})
    out = association_table(df, ["a"], ["urban_share"])
    assert list(out.columns) == ["raw", "controlled"] and list(out.index) == ["a"]
