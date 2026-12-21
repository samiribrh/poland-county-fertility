"""Tests for the spatial area types: metro core / suburban ring / other city / periphery."""

import pandas as pd

from src.areas import adjacency, area_types, rebasing_effect


def square(code, x0, y0):
    ring = [[x0, y0], [x0 + 1, y0], [x0 + 1, y0 + 1], [x0, y0 + 1], [x0, y0]]
    return {"type": "Feature", "properties": {"terc": code}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


GEO = {"type": "FeatureCollection", "features": [
    square("1261", 0, 0),      # metro core (city)
    square("1206", 1, 0),      # land county touching the core → suburban ring
    square("1201", 5, 5),      # land county far away → periphery
    square("1262", 1, 1),      # another city county touching the core (corner) → other city
]}


def test_adjacency_from_shared_vertices():
    adj = adjacency(GEO)
    assert "1206" in adj["1261"] and "1261" in adj["1206"]
    assert adj["1201"] == set()


def test_area_types():
    counties = pd.DataFrame({"teryt": ["1261", "1206", "1201", "1262"],
                             "county_type": ["city", "land", "land", "city"]})
    out = area_types(counties, adjacency(GEO), metro_cores={"1261"})
    assert list(out) == ["Metro core", "Suburban ring", "Periphery", "Other city"]


def test_rebasing_effect_is_excess_over_trend():
    # women fall 1% a year, except an extra -4% jump in 2020 (census rebasing)
    values, w = {}, 1000.0
    for year in range(2015, 2025):
        w *= 0.95 if year == 2020 else 0.99
        values[year] = w
    effect = rebasing_effect(pd.Series(values), year=2020)
    assert round(effect, 1) == -4.0
