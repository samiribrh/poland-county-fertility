"""Tests for map helpers: attaching values to county polygons by TERYT code."""

import json

import pandas as pd

from src.geo import attach_values, load_geojson, values_by_teryt


def tiny_geojson(codes):
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"terc": c, "name": c},
             "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}}
            for c in codes
        ],
    }


def test_unmatched_codes_reported():
    values = pd.DataFrame({"teryt": ["1201"], "value": [30.0]})
    geo, unmatched = attach_values(tiny_geojson(["1201", "9999"]), values)
    assert unmatched == ["9999"]
    props = {f["properties"]["terc"]: f["properties"] for f in geo["features"]}
    assert props["1201"]["value"] == 30.0
    assert props["9999"]["value"] is None      # drawn grey, not dropped


def test_attach_values_does_not_mutate_input():
    original = tiny_geojson(["1201"])
    attach_values(original, pd.DataFrame({"teryt": ["1201"], "value": [1.0]}))
    assert "value" not in original["features"][0]["properties"]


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
