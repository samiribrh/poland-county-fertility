"""Tests for the unit hierarchy and territorial harmonisation (the Wałbrzych case)."""

import pandas as pd
import pytest

from src.harmonise import (
    build_unit_tables,
    county_type,
    detect_splits,
    harmonise,
    teryt_from_unit_id,
)

LAND = "030210321000"   # Powiat wałbrzyski
CITY = "030210365000"   # City with powiat status Wałbrzych since 2013
OTHER = "030210302000"  # an unrelated county in the same voivodeship
YEARS = [2011, 2012, 2013, 2014]


def obs_rows(unit_id, name, variable, values: dict):
    return [
        {"unit_id": unit_id, "unit_name": name, "variable": variable, "year": y,
         "value": v, "flag": 1, "value_clean": v, "reason": "ok"}
        for y, v in values.items()
    ]


@pytest.fixture
def walbrzych_obs():
    rows = (
        obs_rows(LAND, "Powiat wałbrzyski", "births", {2011: 1600, 2012: 1433, 2013: 415, 2014: 455})
        + obs_rows(CITY, "City with powiat status Wałbrzych since 2013", "births", {2013: 870, 2014: 919})
        + obs_rows(OTHER, "Powiat dzierżoniowski", "births", {2011: 900, 2012: 880, 2013: 870, 2014: 860})
    )
    return pd.DataFrame(rows)


def test_teryt_from_unit_id():
    assert teryt_from_unit_id("011212001000") == "1201"
    assert teryt_from_unit_id("030210365000") == "0265"


def test_county_type():
    assert county_type("City with powiat status Wałbrzych since 2013") == "city"
    assert county_type("Powiat m. Kraków") == "city"
    assert county_type("Powiat bocheński") == "land"


def test_detect_walbrzych_split(walbrzych_obs):
    unit_map = detect_splits(walbrzych_obs, YEARS).set_index("original_unit_id")
    assert unit_map.loc[CITY, "county_id"] == LAND
    assert unit_map.loc[CITY, "reason"] == "split off in 2013; counted with Powiat wałbrzyski in all years"
    assert unit_map.loc[CITY, "change_year"] == 2013
    assert pd.isna(unit_map.loc[OTHER, "change_year"])
    assert unit_map.loc[LAND, "county_id"] == LAND
    assert unit_map.loc[OTHER, "county_id"] == OTHER
    assert unit_map.loc[OTHER, "reason"] == "unchanged"


def test_harmonise_sums_counts(walbrzych_obs):
    unit_map = detect_splits(walbrzych_obs, YEARS)
    out = harmonise(walbrzych_obs, unit_map, population=None)
    births = out[(out["county_id"] == LAND) & (out["variable"] == "births")].set_index("year")["value"]
    assert births[2012] == 1433
    assert births[2013] == 415 + 870
    assert CITY not in set(out["county_id"])


def test_harmonise_weights_rates():
    obs = pd.DataFrame(
        obs_rows(LAND, "Powiat wałbrzyski", "wage_index", {2013: 90.0})
        + obs_rows(CITY, "City with powiat status Wałbrzych since 2013", "wage_index", {2013: 110.0})
    )
    unit_map = pd.DataFrame(
        {"original_unit_id": [LAND, CITY], "county_id": [LAND, LAND], "reason": ["unchanged", "split 2013"]}
    )
    population = pd.DataFrame({"unit_id": [LAND, CITY], "year": [2013, 2013], "population": [100_000, 300_000]})
    out = harmonise(obs, unit_map, population)
    assert out.loc[0, "value"] == pytest.approx(105.0)


def test_harmonise_all_missing_stays_missing():
    obs = pd.DataFrame(obs_rows(OTHER, "Powiat dzierżoniowski", "births", {2013: float("nan")}))
    unit_map = pd.DataFrame({"original_unit_id": [OTHER], "county_id": [OTHER], "reason": ["unchanged"]})
    out = harmonise(obs, unit_map, population=None)
    assert out["value"].isna().all()   # never turned into 0 by summing


def test_build_unit_tables():
    units_2 = [{"id": "030200000000", "name": "DOLNOŚLĄSKIE", "parentId": "030000000000", "level": 2}]
    units_4 = [{"id": "030210300000", "name": "Podregion wałbrzyski", "parentId": "030210000000", "level": 4}]
    units_5 = [
        {"id": LAND, "name": "Powiat wałbrzyski", "parentId": "030210300000", "level": 5},
        {"id": CITY, "name": "City with powiat status Wałbrzych since 2013", "parentId": "030210300000", "level": 5},
    ]
    voivs, subregions, counties = build_unit_tables(units_2, units_4, units_5)
    assert voivs.iloc[0]["voiv_id"] == "030200000000"
    assert subregions.iloc[0]["voiv_id"] == "030200000000"
    row = counties.set_index("unit_id").loc[CITY]
    assert row["subregion_id"] == "030210300000"
    assert row["voiv_id"] == "030200000000"
    assert row["county_type"] == "city"
    assert row["teryt"] == "0265"


def test_detect_unit_that_ends_merges_into_absorbing_county():
    # Wałbrzych was a city county until 2002, then part of the land county 2003-2012.
    old_city = "030210265000"
    rows = (
        obs_rows(old_city, "City with powiat status Wałbrzych to 2002", "births", {2002: 1000})
        + obs_rows(LAND, "Powiat wałbrzyski", "births", {2002: 500, 2003: 1450, 2004: 1480})
        + obs_rows(OTHER, "Powiat dzierżoniowski", "births", {2002: 900, 2003: 880, 2004: 870})
    )
    unit_map = detect_splits(pd.DataFrame(rows), [2002, 2003, 2004]).set_index("original_unit_id")
    assert unit_map.loc[old_city, "county_id"] == LAND
    assert unit_map.loc[old_city, "reason"] == "merged into Powiat wałbrzyski in 2003; counted with it in all years"
    assert unit_map.loc[old_city, "change_year"] == 2003
    assert unit_map.loc[OTHER, "reason"] == "unchanged"


def test_harmonise_partial_gap_is_missing_not_too_small():
    rows = (obs_rows(LAND, "Powiat wałbrzyski", "births", {2013: 415.0})
            + obs_rows(CITY, "City with powiat status Wałbrzych since 2013", "births", {2013: float("nan")}))
    unit_map = pd.DataFrame({"original_unit_id": [LAND, CITY], "county_id": [LAND, LAND],
                             "reason": ["unchanged", "split 2013"]})
    out = harmonise(pd.DataFrame(rows), unit_map, population=None)
    assert out["value"].isna().all()
