"""Spatial classification of counties and the census-rebasing effect.

Area types (a county's place in the settlement system):
    Metro core     – the city county of a regional capital (config.METRO_CORES)
    Suburban ring  – a land county that shares a border with a metro core
    Other city     – any other city county
    Periphery      – any other land county

Neighbours are found from the county borders file: two counties are neighbours
if their polygons share at least two boundary points.
"""

from __future__ import annotations

from collections import defaultdict

import pandas as pd

KEY = "terc"


def _rings(geometry: dict) -> list[list[list[float]]]:
    """All outer and inner rings of a Polygon or MultiPolygon."""
    if geometry["type"] == "Polygon":
        return geometry["coordinates"]
    return [ring for polygon in geometry["coordinates"] for ring in polygon]


def adjacency(geojson: dict, decimals: int = 4) -> dict[str, set[str]]:
    """TERYT code → set of neighbouring TERYT codes (shared boundary points)."""
    owners: dict[tuple[float, float], set[str]] = defaultdict(set)
    for feature in geojson["features"]:
        code = feature["properties"][KEY]
        for ring in _rings(feature["geometry"]):
            for x, y in ring:
                owners[(round(x, decimals), round(y, decimals))].add(code)

    shared: dict[tuple[str, str], int] = defaultdict(int)
    for codes in owners.values():
        for a in codes:
            for b in codes:
                if a < b:
                    shared[(a, b)] += 1

    neighbours: dict[str, set[str]] = {f["properties"][KEY]: set() for f in geojson["features"]}
    for (a, b), n_points in shared.items():
        if n_points >= 2:                      # one common point = only touching at a corner
            neighbours[a].add(b)
            neighbours[b].add(a)
    return neighbours


def area_types(counties: pd.DataFrame, neighbours: dict[str, set[str]], metro_cores: set[str]) -> pd.Series:
    """Area type for each row of ``counties`` (columns teryt, county_type)."""
    labels = []
    for teryt, county_type in zip(counties["teryt"], counties["county_type"], strict=True):
        if teryt in metro_cores:
            labels.append("Metro core")
        elif county_type == "city":
            labels.append("Other city")
        elif neighbours.get(teryt, set()) & metro_cores:
            labels.append("Suburban ring")
        else:
            labels.append("Periphery")
    return pd.Series(labels, index=counties.index, name="area_type")


def rebasing_effect(women: pd.Series, year: int = 2020, window: int = 3) -> float:
    """Extra % change of the denominator in a census-rebasing year, beyond the usual trend.

    = (change into ``year``) − (mean yearly change in the ``window`` years before and after).
    A negative value means the census cut the county's population of women aged 15–49.
    """
    change = women.sort_index().pct_change(fill_method=None) * 100
    around = [y for y in range(year - window, year + window + 1) if y != year and y in change.index]
    trend = change.loc[around].mean()
    return float(change.loc[year] - trend)
