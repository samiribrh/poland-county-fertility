"""Tests for map helpers: attaching values to county polygons by TERYT code."""

import json

import pandas as pd

from src.geo import load_geojson, values_by_teryt


def tiny_geojson(codes):
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"terc": c, "name": c},
             "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}}
            for c in codes
        ],
    }




def test_values_by_teryt_paints_merged_city_like_its_county():
    # Wałbrzych city (0265) is merged into Powiat wałbrzyski (0221): both polygons get its value
    metrics = pd.DataFrame({"county_id": ["030210321000"], "value": [21.1]})
    unit_map = pd.DataFrame({"original_unit_id": ["030210321000", "030210365000"],
                             "county_id": ["030210321000", "030210321000"]})
    out = values_by_teryt(metrics, unit_map).set_index("teryt")["value"]
    assert out["0221"] == 21.1 and out["0265"] == 21.1


def test_load_geojson_uses_cache(tmp_path, monkeypatch):
    cache = tmp_path / "counties.json"
    cache.write_text(json.dumps(tiny_geojson(["0201"])), encoding="utf-8")

    def no_network(*args, **kwargs):
        raise AssertionError("network used although the cache exists")

    monkeypatch.setattr("src.geo.requests.get", no_network)
    assert load_geojson("http://example.invalid", cache)["features"][0]["properties"]["terc"] == "0201"


def test_choropleth_draws_every_county_grey_underneath():
    from src.geo import choropleth_figure

    values = pd.DataFrame({"teryt": ["1201"], "value": [30.0]})
    fig = choropleth_figure(tiny_geojson(["1201", "9999"]), values, "GFR")
    base, data = fig.data
    assert sorted(base.locations) == ["1201", "9999"]        # grey layer covers all polygons
    assert list(data.locations) == ["1201"]                  # coloured layer only where values exist
    assert base.showscale is False


def test_choropleth_returns_none_when_no_values():
    from src.geo import choropleth_figure

    values = pd.DataFrame({"teryt": ["1201"], "value": [float("nan")]})
    assert choropleth_figure(tiny_geojson(["1201"]), values, "GFR") is None


def test_choropleth_ignores_codes_without_polygon():
    from src.geo import choropleth_figure

    values = pd.DataFrame({"teryt": ["1201", "0263"], "value": [30.0, 30.0]})   # 0263: no polygon (old unit)
    fig = choropleth_figure(tiny_geojson(["1201"]), values, "GFR")
    assert list(fig.data[1].locations) == ["1201"]


def test_choropleth_fixed_colour_range_and_readable_hover():
    from src.geo import choropleth_figure

    values = pd.DataFrame({"teryt": ["1201"], "value": [30.0]})
    fig = choropleth_figure(tiny_geojson(["1201"]), values, "GFR", value_range=(15.0, 45.0))
    data = fig.data[1]
    assert (data.zmin, data.zmax) == (15.0, 45.0)
    assert data.colorbar.orientation == "h"
    assert list(data.text) == ["1201"]            # name from the borders file, shown in the hover


def test_choropleth_uses_given_names_and_diverging_scale():
    from src.geo import choropleth_figure

    values = pd.DataFrame({"teryt": ["1201", "1202"], "value": [-3.0, 5.0]})
    fig = choropleth_figure(tiny_geojson(["1201", "1202"]), values, "Net migration",
                            given_names={"1201": "Powiat bocheński (Małopolskie)"}, diverging=True)
    data = fig.data[1]
    assert list(data.text) == ["Powiat bocheński (Małopolskie)", "1202"]
    assert data.zmid == 0


def test_choropleth_diverging_scale_centred_on_given_value():
    from src.geo import choropleth_figure

    values = pd.DataFrame({"teryt": ["1201", "1202"], "value": [0.8, 1.3]})
    fig = choropleth_figure(tiny_geojson(["1201", "1202"]), values, "SFR", diverging=True, centre=1.0)
    assert fig.data[1].zmid == 1.0


def squares(codes_and_x):
    """Unit squares side by side: [(terc, x0), ...]."""
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"terc": c, "name": c},
         "geometry": {"type": "Polygon", "coordinates": [[[x, 0], [x + 1, 0], [x + 1, 1], [x, 1], [x, 0]]]}}
        for c, x in codes_and_x]}


def test_region_outlines_drop_edges_inside_a_voivodeship():
    from src.geo import region_outlines

    same = region_outlines(squares([("1201", 0), ("1202", 1)]))      # both in voivodeship 12
    edges = {tuple(sorted(e)) for e in same}
    assert ((1, 0), (1, 1)) not in edges                            # shared edge is internal
    assert len(edges) == 6                                          # outer boundary of the 2×1 block


def test_region_outlines_keep_edges_between_voivodeships():
    from src.geo import region_outlines

    edges = {tuple(sorted(e)) for e in region_outlines(squares([("1201", 0), ("1401", 1)]))}
    assert ((1, 0), (1, 1)) in edges


def test_choropleth_draws_voivodeship_outlines():
    from src.geo import choropleth_figure

    values = pd.DataFrame({"teryt": ["1201"], "value": [1.0]})
    fig = choropleth_figure(squares([("1201", 0), ("1401", 1)]), values, "SFR", outlines=True)
    assert fig.data[-1].type == "scattergeo" and fig.data[-1].mode == "lines"


def test_region_outlines_ignore_a_city_inside_its_land_county():
    from src.geo import region_outlines

    hole = [[1, 1], [2, 1], [2, 2], [1, 2], [1, 1]]
    land = {"type": "Feature", "properties": {"terc": "1206", "name": "land"},
            "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [3, 0], [3, 3], [0, 3], [0, 0]], hole]}}
    city = {"type": "Feature", "properties": {"terc": "1261", "name": "city"},
            "geometry": {"type": "Polygon", "coordinates": [hole]}}
    edges = {tuple(sorted(e)) for e in region_outlines({"type": "FeatureCollection", "features": [land, city]})}
    assert ((1, 1), (2, 1)) not in edges and len(edges) == 4
