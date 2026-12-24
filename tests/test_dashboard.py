"""Tests for the dashboard's pure helpers (no Streamlit session needed)."""

import math

import pandas as pd
import pytest

from dashboard.context import comparison_windows
from dashboard.data import county_label
from dashboard.helpers import area_totals, listing, pooled_sfr, short_name, weighted_corr, window_label
from dashboard.tabs.associations import correlations_by_year, size_note
from dashboard.tabs.births import to_points


def test_short_name_and_county_label():
    assert short_name("City with powiat status Capital City Warszawa") == "Warszawa (city)"
    assert short_name("Powiat kartuski") == "kartuski"
    assert county_label("Powiat kartuski", "Pomorskie") == "kartuski (Pomorskie)"
    assert county_label("City with powiat status Siedlce", "Mazowieckie") == "Siedlce (city, Mazowieckie)"


def test_pooled_sfr_is_a_ratio_of_sums_not_a_mean_of_ratios():
    df = pd.DataFrame({"county_id": ["a", "a", "b"], "year": [2024, 2025, 2025], "births": [10.0, 30.0, 100.0],
                       "expected_births": [20.0, 20.0, 50.0], "area_type": ["Periphery"] * 3})
    sfr = pooled_sfr(df, "county_id", [2024, 2025])
    assert sfr["a"] == pytest.approx(40 / 40) and sfr["b"] == pytest.approx(2.0)
    totals = area_totals(df).set_index("year")
    assert totals.loc[2025, "sfr"] == pytest.approx(130 / 70)


def test_weighted_corr_matches_plain_corr_with_equal_weights():
    x, y = pd.Series([1.0, 2.0, 3.0, 4.0]), pd.Series([2.0, 1.0, 4.0, 3.0])
    assert weighted_corr(x, y, pd.Series([1.0] * 4)) == pytest.approx(x.corr(y))
    assert weighted_corr(x, y, pd.Series([1.0, 1.0, 100.0, 100.0])) != pytest.approx(x.corr(y))


def test_window_label_and_listing():
    assert window_label([2020, 2021, 2022]) == "2020–22"
    assert window_label([2024]) == "2024"
    assert listing(["a"]) == "a" and listing(["a", "b"]) == "a and b" and listing(["a", "b", "c"]) == "a, b and c"


def test_comparison_windows_never_overlap():
    years = list(range(2002, 2026))
    assert comparison_windows(years, 2020, 2025) == ([2020, 2021, 2022], [2023, 2024, 2025])
    assert comparison_windows([2014, 2024], 2014, 2024) == ([2014], [2024])
    assert comparison_windows(list(range(2020, 2024)), 2020, 2023) == ([2020], [2023])


def test_size_note_needs_a_real_association_before_calling_it_clearer():
    assert size_note(0.0, 0.15) == "no clear association overall either way"
    assert size_note(0.45, 0.28).startswith("weaker")
    assert size_note(0.20, 0.40).startswith("stronger")
    assert size_note(0.10, 0.25) == "somewhat stronger, but still weak"
    assert size_note(0.40, 0.42).startswith("about the same")


def test_to_points_turns_shares_into_points_of_the_change():
    parts = pd.DataFrame({"group": ["Poland"], "births_change_pct": [-30.0], "share_women": [10.0],
                          "share_age_structure": [30.0], "share_fertility": [60.0]})
    points = to_points(parts).loc["Poland"]
    assert points.sum() == pytest.approx(-30.0) and points["share_fertility"] == pytest.approx(-18.0)


def test_correlations_by_year_skip_years_with_too_few_counties():
    rows = [{"year": y, "county_id": f"c{i}", "sfr": 1 + i / 100, "dwellings_per_1000": i * (1 if y == 2025 else -1),
             "net_migration": i, "unemployment": math.nan if y == 2024 else -i}
            for y in (2024, 2025) for i in range(20)]
    r = correlations_by_year(pd.DataFrame(rows))
    assert r.loc[2025, "New dwellings"] == pytest.approx(1.0) and r.loc[2024, "New dwellings"] == pytest.approx(-1.0)
    assert math.isnan(r.loc[2024, "Registered unemployment"])
