"""Shared test fixtures: a tiny but complete SQLite database (2 voivodeships, 4 counties)."""

import pandas as pd
import pytest

from src.db import connect, create_schema, load_tables

V1, V2 = "011200000000", "030200000000"
C = {"krk": "011212061000", "boch": "011212001000", "wal": "030210321000", "wro": "030210464000"}


def fixture_tables() -> dict[str, pd.DataFrame]:
    voivodeships = pd.DataFrame({"voiv_id": [V1, V2], "name": ["Małopolskie", "Dolnośląskie"]})
    counties = pd.DataFrame(
        {
            "county_id": [C["krk"], C["boch"], C["wal"], C["wro"]],
            "name": ["City with powiat status Kraków", "Powiat bocheński", "Powiat wałbrzyski",
                     "City with powiat status Wrocław"],
            "voiv_id": [V1, V1, V2, V2],
            "county_type": ["city", "land", "land", "city"],
            "subregion_id": ["S1", "S1", "S2", "S2"],
            "teryt": ["1261", "1201", "0221", "0264"],
        }
    )
    unit_map = pd.DataFrame(
        {
            "original_unit_id": list(C.values()) + ["030210365000"],
            "original_name": ["Kraków", "bocheński", "wałbrzyski", "Wrocław", "Wałbrzych"],
            "county_id": list(C.values()) + [C["wal"]],
            "reason": ["unchanged"] * 4 + ["split 2013: merged into Powiat wałbrzyski"],
        }
    )
    variables = pd.DataFrame(
        {"variable_id": [59, 64429], "short_name": ["births", "wage_index"],
         "description": ["live births", "wage index"], "unit": ["persons", "Poland=100"],
         "theme": ["fertility", "income"]}
    )
    flags = pd.DataFrame(
        {"flag_id": [1, 91], "symbol": ["", "x"], "description": ["normal", "confidential"],
         "policy": ["keep", "missing_confidential"]}
    )
    observations = pd.DataFrame(
        {
            "original_unit_id": [C["krk"], C["boch"], C["wal"], "030210365000"],
            "variable_id": [59, 59, 64429, 64429],
            "year": [2024, 2024, 2024, 2024],
            "value": [8000.0, 900.0, None, 95.0],
            "flag_id": [1, 1, 91, 1],
        }
    )
    # gfr: krk 40, boch 45, wal 30, wro 50 in 2024; 2014 all higher
    births24 = {"krk": 8000, "boch": 900, "wal": 600, "wro": 7500}
    women24 = {"krk": 200000, "boch": 20000, "wal": 20000, "wro": 150000}
    rows = []
    for key, cid in C.items():
        for year, factor in ((2014, 1.25), (2024, 1.0)):
            b, w = births24[key] * factor, women24[key]
            rows.append({"county_id": cid, "year": year, "births": b, "women_15_49": w,
                         "population": w * 4, "gfr": b / w * 1000, "crude_birth_rate": b / (w * 4) * 1000,
                         "wage_index": {"krk": 130, "boch": 85, "wal": 80, "wro": 125}[key],
                         "unemployment": 5.0, "nursery_places_per_100": 20.0, "dwellings_per_1000": 5.0,
                         "net_migration": 1.0, "urban_share": 50.0})
    county_metrics = pd.DataFrame(rows)
    county_typology = pd.DataFrame(
        {"county_id": list(C.values()), "period": ["2014-2024"] * 4,
         "type": ["Prosperous, low fertility", "Resilient", "Struggling", "Prosperous & fertile"],
         "quality_grade": ["A", "A", "B", "A"]}
    )
    official_tfr = pd.DataFrame({"subregion_id": ["S1", "S2"], "year": [2024, 2024], "tfr": [1.2, 1.1]})
    return {
        "voivodeships": voivodeships, "counties": counties, "unit_map": unit_map, "variables": variables,
        "flags": flags, "observations": observations, "county_metrics": county_metrics,
        "county_typology": county_typology, "official_tfr": official_tfr,
    }


def build_fixture_db(path) -> None:
    conn = connect(path)
    create_schema(conn)
    load_tables(conn, fixture_tables())
    conn.close()


@pytest.fixture
def fixture_db(tmp_path):
    """Path to a freshly built fixture database file."""
    path = tmp_path / "fixture.db"
    build_fixture_db(path)
    return path


@pytest.fixture(autouse=True)
def _close_figures():
    """Close matplotlib figures after each test so they don't pile up."""
    yield
    import matplotlib.pyplot as plt
    plt.close("all")
