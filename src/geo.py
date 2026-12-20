"""County boundaries for the dashboard map.

Polygons come from a public-domain GeoJSON (see config.GEOJSON_URL) whose
features carry the 4-digit TERYT county code in ``properties.terc``. Our
counties are matched to polygons through that code.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pandas as pd
import requests

from src.harmonise import teryt_from_unit_id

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


def attach_values(geojson: dict, values: pd.DataFrame, key: str = "teryt") -> tuple[dict, list[str]]:
    """Copy the GeoJSON and set ``properties.value`` on each polygon.

    Polygons without a value get ``None`` (drawn grey) and are listed as unmatched.
    """
    lookup = dict(zip(values[key], values["value"]))
    out = copy.deepcopy(geojson)
    unmatched = []
    for feature in out["features"]:
        code = feature["properties"][KEY_PROPERTY]
        value = lookup.get(code)
        if value is None or pd.isna(value):
            feature["properties"]["value"] = None
            unmatched.append(code)
        else:
            feature["properties"]["value"] = float(value)
    return out, unmatched
