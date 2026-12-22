"""Tests for flattening API JSON and applying the data-flag policy."""

import logging
import math

import pandas as pd

from src.transform import apply_flag_policy, clean_observations, flatten, missing_report

RAW = [
    {
        "id": "011212001000",
        "name": "Powiat bocheński",
        "values": [{"year": "2024", "val": 906, "attrId": 1}],
    }
]


def test_flatten_keeps_leading_zeros():
    df = flatten(RAW, "births")
    row = df.iloc[0]
    assert row["unit_id"] == "011212001000"
    assert row["unit_name"] == "Powiat bocheński"
    assert row["variable"] == "births"
    assert df["year"].dtype.kind == "i" and row["year"] == 2024
    assert row["value"] == 906.0
    assert row["flag"] == 1


def test_flatten_empty_input_has_columns():
    df = flatten([], "births")
    assert list(df.columns) == ["unit_id", "unit_name", "variable", "year", "value", "flag"]
    assert df.empty


def _same(result, expected):
    value, reason = result
    exp_value, exp_reason = expected
    same_value = (math.isnan(value) and math.isnan(exp_value)) or value == exp_value
    return same_value and reason == exp_reason


def test_flag_policy_cases(caplog):
    nan = float("nan")
    assert _same(apply_flag_policy(1, 5.0), (5.0, "ok"))
    assert _same(apply_flag_policy(0, 0.0), (0.0, "ok"))
    assert _same(apply_flag_policy(91, 3.0), (nan, "confidential"))
    assert _same(apply_flag_policy(50, nan), (nan, "not_published"))
    assert _same(apply_flag_policy(9, 2.0), (2.0, "preliminary"))
    assert _same(apply_flag_policy(11, 2.0), (2.0, "method_break"))
    with caplog.at_level(logging.WARNING):
        assert _same(apply_flag_policy(999, 2.0), (nan, "unknown_flag"))
    assert "999" in caplog.text


def test_clean_observations_adds_columns():
    df = pd.DataFrame(
        {
            "unit_id": ["a", "b", "c"],
            "unit_name": ["A", "B", "C"],
            "variable": ["births"] * 3,
            "year": [2010, 2010, 2010],
            "value": [10.0, 5.0, 7.0],
            "flag": [1, 9, 11],
        }
    )
    out = clean_observations(df)
    assert list(out["value_clean"]) == [10.0, 5.0, 7.0]
    assert list(out["is_preliminary"]) == [False, True, False]
    assert list(out["method_break"]) == [False, False, True]


def test_missing_report_counts():
    df = pd.DataFrame(
        {
            "unit_id": ["a", "b", "c"],
            "unit_name": ["A", "B", "C"],
            "variable": ["wage_index"] * 3,
            "year": [2010, 2010, 2010],
            "value": [100.0, 1.0, 2.0],
            "flag": [1, 91, 91],
        }
    )
    report = missing_report(clean_observations(df))
    assert len(report) == 1
    row = report.iloc[0]
    assert (row["variable"], row["year"], row["reason"], row["n"]) == ("wage_index", 2010, "confidential", 2)


def test_territorial_and_aggregate_flags_become_missing():
    assert _same(apply_flag_policy(15, 2.0), (float("nan"), "territorial"))
    assert _same(apply_flag_policy(97, 2.0), (float("nan"), "aggregate_double_count"))


def test_availability_summary_one_row_per_variable():
    from src.transform import availability_summary

    panel = pd.DataFrame({
        "county_id": ["a", "b"] * 4,
        "year": [2010, 2010, 2011, 2011, 2012, 2012, 2013, 2013],
        "births": [1.0] * 8,
        "unemployment": [math.nan, math.nan, 5.0, 6.0, 5.0, 6.0, 5.0, 6.0],     # series starts 2011
        "net_migration": [1.0, 1.0, math.nan, math.nan, 1.0, 1.0, 1.0, math.nan],  # gap in 2011 + one value
    })
    out = availability_summary(panel, ["births", "unemployment", "net_migration"]).set_index("variable")
    assert out.loc["births", "available"] == "2010–2013"
    assert out.loc["births", "gaps"] == "none"
    assert out.loc["unemployment", "available"] == "2011–2013"
    assert out.loc["unemployment", "gaps"] == "none"
    assert out.loc["net_migration", "gaps"] == "2011: missing for 2 of 2 counties; 2013: missing for 1 of 2 counties"
