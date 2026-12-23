"""Download every configured variable and the territorial units from the BDL API.

The client caches each response on disk (data/raw), so running this twice
costs no extra API calls.
"""

from __future__ import annotations

import logging

from src.bdl_client import BDLClient
from src.config import (
    COUNTY_LEVEL,
    MOTHER_AGE_VARIABLES,
    NATIONAL_LEVEL,
    STITCHED_VARIABLES,
    SUBREGION_LEVEL,
    TFR_VARIABLE,
    VARIABLES,
    VOIV_LEVEL,
    WOMEN_AGE_VARIABLES,
    YEARS,
)

log = logging.getLogger(__name__)

YEAR_CHUNK = 10  # the API accepts several `year=` parameters; keep URLs short


def extract_variable(client: BDLClient, var_id: int, level: int, years: list[int]) -> list[dict]:
    """Fetch one variable for all units of ``level``; one record per unit with all years."""
    by_unit: dict[str, dict] = {}
    for start in range(0, len(years), YEAR_CHUNK):
        chunk = years[start:start + YEAR_CHUNK]
        rows = client.get_all_pages(f"data/by-variable/{var_id}", {"unit-level": level, "year": chunk})
        for unit in rows:
            record = by_unit.setdefault(unit["id"], {"id": unit["id"], "name": unit["name"], "values": []})
            record["values"].extend(unit.get("values", []))
    return list(by_unit.values())


def extract_stitched(
    client: BDLClient, parts: list[tuple[int, int, int]], level: int, years: list[int]
) -> list[dict]:
    """Join a series GUS publishes under different IDs in different years.

    ``parts`` = [(variable_id, first_year, last_year), ...]; each ID is asked
    only for its own years, then the values are merged per unit.
    """
    by_unit: dict[str, dict] = {}
    for var_id, first, last in parts:
        part_years = [y for y in years if first <= y <= last]
        for unit in extract_variable(client, var_id, level, part_years):
            record = by_unit.setdefault(unit["id"], {"id": unit["id"], "name": unit["name"], "values": []})
            record["values"].extend(unit["values"])
    return list(by_unit.values())


def extract_units(client: BDLClient, level: int) -> list[dict]:
    """Fetch the list of territorial units at ``level`` (id, name, parentId, ...)."""
    return client.get_all_pages("units", {"level": level})


def extract_all(client: BDLClient) -> dict[str, list[dict]]:
    """Fetch every variable in config plus unit lists and the official TFR."""
    raw: dict[str, list[dict]] = {}
    for name, var_id in {**VARIABLES, **WOMEN_AGE_VARIABLES}.items():
        log.info("Fetching %s (variable %s)", name, var_id)
        raw[name] = extract_variable(client, var_id, COUNTY_LEVEL, YEARS)
    for name, parts in STITCHED_VARIABLES.items():
        log.info("Fetching %s (stitched from %s)", name, [p[0] for p in parts])
        raw[name] = extract_stitched(client, parts, COUNTY_LEVEL, YEARS)
    if TFR_VARIABLE is not None:
        log.info("Fetching official TFR (variable %s)", TFR_VARIABLE)
        raw["tfr"] = extract_variable(client, TFR_VARIABLE, SUBREGION_LEVEL, YEARS)
        raw["tfr_national"] = extract_variable(client, TFR_VARIABLE, NATIONAL_LEVEL, YEARS)
    log.info("Fetching national births by single age of mother (%d series)", len(MOTHER_AGE_VARIABLES))
    raw["mother_age"] = {label: extract_variable(client, var_id, NATIONAL_LEVEL, YEARS)
                         for label, var_id in MOTHER_AGE_VARIABLES.items()}
    for level in (VOIV_LEVEL, SUBREGION_LEVEL, COUNTY_LEVEL):
        raw[f"units_{level}"] = extract_units(client, level)
    return raw
