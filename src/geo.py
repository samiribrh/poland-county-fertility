"""County boundaries for the dashboard map.

Polygons come from a public-domain GeoJSON (see config.GEOJSON_URL) whose
features carry the 4-digit TERYT county code in ``properties.terc``. Our
counties are matched to polygons through that code.
"""

from __future__ import annotations

import json
from collections import Counter
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd
import requests

from src.harmonise import teryt_from_unit_id

if TYPE_CHECKING:                                  # only for the return type; plotly is imported lazily
    import plotly.graph_objects as go

KEY_PROPERTY = "terc"


def load_geojson(url: str, cache_path: Path) -> dict:
    """Return the GeoJSON, downloading it once and reading the cached copy afterwards."""
    cache_path = Path(cache_path)
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(response.text, encoding="utf-8")
    return response.json()


def values_by_teryt(metrics: pd.DataFrame, unit_map: pd.DataFrame) -> pd.DataFrame:
    """Give every ORIGINAL unit's polygon the value of the county it was merged into.

    ``metrics``: county_id, value. ``unit_map``: original_unit_id, county_id.
    So after harmonisation, the Wałbrzych city polygon shows Powiat wałbrzyski's value.
    """
    merged = unit_map[["original_unit_id", "county_id"]].merge(metrics, on="county_id")
    merged["teryt"] = merged["original_unit_id"].map(teryt_from_unit_id)
    return merged[["teryt", "value"]].drop_duplicates("teryt")


def region_outlines(geojson: dict, digits: int = 2) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Edges of the regions formed by counties sharing the first ``digits`` of their TERYT code.

    An edge belongs to a region's outline if only one county of that region has it (an edge two
    counties of the same voivodeship share is internal). Works because neighbouring polygons in the
    borders file share their vertices exactly (the same fact ``areas.adjacency`` relies on).
    """
    edges_by_region: dict[str, Counter] = {}
    for feature in geojson["features"]:
        region = feature["properties"][KEY_PROPERTY][:digits]
        geometry = feature["geometry"]
        polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
        counter = edges_by_region.setdefault(region, Counter())
        for polygon in polygons:
            for raw_ring in polygon:                   # outer ring and holes (a city inside its land county)
                ring = [tuple(round(c, 6) for c in point[:2]) for point in raw_ring]
                for a, b in pairwise(ring):
                    if a != b:
                        counter[tuple(sorted((a, b)))] += 1
    outline = {edge for counter in edges_by_region.values() for edge, n in counter.items() if n == 1}
    return sorted(outline)


def choropleth_figure(geojson: dict, values: pd.DataFrame, label: str,
                      value_range: tuple[float, float] | None = None, given_names: dict[str, str] | None = None,
                      diverging: bool = False, value_format: str = ".1f", centre: float = 0.0,
                      outlines: bool = False) -> go.Figure | None:
    """Two-layer county map: every polygon grey underneath, counties with a value coloured on top.

    ``value_range`` fixes the colour scale (e.g. all counties of that year) so colours stay
    comparable when filters change. ``given_names`` (TERYT → label) replaces the short names of the
    borders file in the hover; ``diverging`` centres a red–blue scale on ``centre`` (1.0 for SFR, 0 for a change);
    ``outlines`` draws voivodeship borders on top so a reader can place the counties.
    Returns None when no county has a value (e.g. a series that starts later), so the caller
    can show a message instead of a one-colour map.
    """
    import plotly.graph_objects as go

    names = {f["properties"][KEY_PROPERTY]: f["properties"].get("name", "") for f in geojson["features"]}
    labels = {**names, **(given_names or {})}
    numeric = values.assign(value=pd.to_numeric(values["value"], errors="coerce")).dropna(subset=["value"])
    numeric = numeric[numeric["teryt"].isin(names)]   # e.g. a pre-2003 unit has no polygon on today's map
    if numeric.empty:
        return None
    all_codes = list(names)
    common = {"geojson": geojson, "featureidkey": f"properties.{KEY_PROPERTY}", "marker_line_color": "white",
              "marker_line_width": 0.4}
    base = go.Choropleth(locations=all_codes, z=[0] * len(all_codes), showscale=False,
                         colorscale=[[0, "#d9d9d9"], [1, "#d9d9d9"]], hoverinfo="skip", **common)
    zmin, zmax = value_range if value_range else (numeric["value"].min(), numeric["value"].max())
    data = go.Choropleth(
        locations=list(numeric["teryt"]), z=list(numeric["value"]), zmin=zmin, zmax=zmax,
        text=[labels.get(c) or c for c in numeric["teryt"]],
        colorscale="RdBu" if diverging else "Blues", zmid=centre if diverging else None,
        colorbar={"title": {"text": label}, "orientation": "h", "y": -0.08, "thickness": 14, "len": 0.6},
        hovertemplate="<b>%{text}</b><br>" + label + ": %{z:" + value_format + "}<extra></extra>", **common)
    layers = [base, data]
    if outlines:
        lons, lats = [], []
        for (x0, y0), (x1, y1) in region_outlines(geojson):
            lons += [x0, x1, None]
            lats += [y0, y1, None]
        layers.append(go.Scattergeo(lon=lons, lat=lats, mode="lines", line={"color": "#333333", "width": 1.1},
                                    hoverinfo="skip", showlegend=False))
    fig = go.Figure(layers)
    fig.update_geos(fitbounds="locations", visible=False)
    fig.update_layout(height=650, margin={"l": 0, "r": 0, "t": 10, "b": 40}, font={"size": 14})
    return fig
