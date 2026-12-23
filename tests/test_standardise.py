"""Tests for age standardisation (expected births, SFR) and the births decomposition."""

import math

import pandas as pd
import pytest

from src.standardise import (
    age_group,
    decompose_births,
    expected_births,
    national_asfr,
    standardised_rates,
)

GROUPS = ["women_15_19", "women_20_24", "women_25_29", "women_30_34",
          "women_35_39", "women_40_44", "women_45_49"]


@pytest.mark.parametrize("label, group", [
    ("12 and less", "women_15_19"), ("13", "women_15_19"), ("19", "women_15_19"),
    ("20", "women_20_24"), ("34", "women_30_34"), ("49", "women_45_49"), ("50 and more", "women_45_49"),
])
def test_age_group_mapping(label, group):
    assert age_group(label) == group


def test_age_group_rejects_total():
    with pytest.raises(ValueError):
        age_group("total")


def test_national_asfr_is_births_per_woman():
    births = pd.DataFrame({"year": [2024, 2024], "age": ["20", "21"], "births": [60.0, 40.0]})
    women = pd.DataFrame({"year": [2024], "women_20_24": [1000.0]})
    asfr = national_asfr(births, women)
    assert asfr.loc[2024, "women_20_24"] == pytest.approx(0.1)
    assert asfr.loc[2024, "women_30_34"] == 0.0          # no births in that group → rate 0


def test_expected_births_applies_rates_to_women():
    asfr = pd.DataFrame({g: [0.0] for g in GROUPS}, index=pd.Index([2024], name="year"))
    asfr.loc[2024, "women_20_24"] = 0.1
    asfr.loc[2024, "women_30_34"] = 0.05
    wide = pd.DataFrame({"county_id": ["A"], "year": [2024], **{g: [100.0] for g in GROUPS}})
    wide.loc[0, "women_20_24"], wide.loc[0, "women_30_34"] = 500.0, 200.0
    assert expected_births(wide, asfr).iloc[0] == pytest.approx(500 * 0.1 + 200 * 0.05)


def test_county_with_national_rates_has_sfr_one():
    asfr = pd.DataFrame({g: [0.02] for g in GROUPS}, index=pd.Index([2024], name="year"))
    wide = pd.DataFrame({"county_id": ["A"], "year": [2024], "births": [14.0], **{g: [100.0] for g in GROUPS}})
    out = standardised_rates(wide, asfr)
    assert out.loc[0, "expected_births"] == pytest.approx(14.0)
    assert out.loc[0, "sfr"] == pytest.approx(1.0)
    assert out.loc[0, "tfr_std"] == pytest.approx(5 * 0.02 * 7)   # national TFR × SFR


def test_missing_year_in_asfr_gives_nan():
    asfr = pd.DataFrame({g: [0.02] for g in GROUPS}, index=pd.Index([2024], name="year"))
    wide = pd.DataFrame({"county_id": ["A"], "year": [2025], "births": [14.0], **{g: [100.0] for g in GROUPS}})
    assert math.isnan(standardised_rates(wide, asfr).loc[0, "sfr"])


def test_decomposition_only_fewer_women():
    # women halve, same age structure and same age-specific rates → births halve, all from women
    parts = decompose_births(births0=100, women0=1000, expected0=100, births1=50, women1=500, expected1=50)
    assert parts["births_change_pct"] == pytest.approx(-50.0)
    assert parts["share_women"] == pytest.approx(100.0)
    assert parts["share_age_structure"] == pytest.approx(0.0)
    assert parts["share_fertility"] == pytest.approx(0.0)


def test_decomposition_shares_sum_to_100():
    parts = decompose_births(births0=400_000, women0=9.0e6, expected0=400_000,
                             births1=250_000, women1=8.5e6, expected1=330_000)
    total = parts["share_women"] + parts["share_age_structure"] + parts["share_fertility"]
    assert total == pytest.approx(100.0)
    assert parts["share_fertility"] > parts["share_women"]


def test_decompose_from_tables_by_group():
    from src.standardise import decompose_from_tables

    groups_rates = {g: 0.02 for g in GROUPS}
    asfr_long = pd.DataFrame([{"year": 2017, "age_group": g, "asfr": r} for g, r in groups_rates.items()])
    women = pd.DataFrame([{"county_id": c, "year": y, "age_group": g, "women": w}
                          for c, w0, w1 in (("A", 100.0, 50.0), ("B", 100.0, 100.0))
                          for y, w in ((2017, w0), (2025, w1)) for g in GROUPS])
    births = pd.DataFrame({"county_id": ["A", "A", "B", "B"], "year": [2017, 2025, 2017, 2025],
                           "births": [14.0, 7.0, 14.0, 7.0]})
    out = decompose_from_tables(women, asfr_long, births, pd.Series({"A": "ring", "B": "periphery"}), 2017, 2025)
    out = out.set_index("group")
    assert out.loc["ring", "share_women"] == pytest.approx(100.0)      # A: only fewer women
    assert out.loc["periphery", "share_fertility"] == pytest.approx(100.0)  # B: only lower fertility
    assert out.loc["Poland", "births_change_pct"] == pytest.approx(-50.0)
