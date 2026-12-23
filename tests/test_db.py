"""Tests for the SQLite schema, loader and the nine named queries."""

import sqlite3

import pandas as pd
import pytest

from src.config import SQL_DIR
from src.db import connect, create_schema, run_query

QUERY_PARAMS = {
    "top_bottom_counties": {"year": 2024, "n": 2, "min_births": 0},
    "wage_quintiles": {"year": 2024},
    "change_ranked": {"y0": 2014, "y1": 2024},
}


def test_schema_creates_eleven_tables():
    conn = connect(":memory:")
    create_schema(conn)
    n = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
    assert n == 11


def test_fk_enforced(fixture_db):
    conn = connect(fixture_db)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO county_metrics (county_id, year) VALUES ('nope', 2024)")


def test_top_bottom_has_voivodeship_name(fixture_db):
    df = run_query(connect(fixture_db), "top_bottom_counties", {"year": 2024, "n": 2, "min_births": 0})
    assert {"county_name", "voivodeship", "gfr", "sfr", "births", "area_type", "group_label"} <= set(df.columns)
    top = df[df["group_label"] == "top"].sort_values("gfr", ascending=False)
    assert top.iloc[0]["county_name"] == "City with powiat status Wrocław"   # gfr 50
    assert top.iloc[0]["voivodeship"] == "Dolnośląskie"
    assert len(df) == 4


def test_voiv_gfr_is_weighted(fixture_db):
    df = run_query(connect(fixture_db), "voiv_rates_by_year")
    row = df[(df["voivodeship"] == "Małopolskie") & (df["year"] == 2024)].iloc[0]
    assert row["gfr"] == pytest.approx((8000 + 900) / (200000 + 20000) * 1000)


def test_change_ranked_within_voivodeship(fixture_db):
    df = run_query(connect(fixture_db), "change_ranked", {"y0": 2014, "y1": 2024})
    assert {"county_name", "voivodeship", "pct_change", "rank_in_voiv"} <= set(df.columns)
    assert df["pct_change"].round(6).eq(-20.0).all()     # every fixture county fell 20%
    assert set(df["rank_in_voiv"]) == {1}                 # ties share rank 1


def test_missing_report_joins_flags(fixture_db):
    df = run_query(connect(fixture_db), "missing_data_report")
    row = df.iloc[0]
    assert (row["variable"], row["flag_symbol"], row["n"]) == ("wage_index", "x", 1)


def test_tfr_validation_joins(fixture_db):
    df = run_query(connect(fixture_db), "tfr_validation")
    assert set(df["subregion_id"]) == {"S1", "S2"}
    assert {"gfr", "tfr"} <= set(df.columns)


def test_every_query_runs(fixture_db):
    conn = connect(fixture_db)
    files = sorted((SQL_DIR / "queries").glob("*.sql"))
    assert len(files) == 9
    for f in files:
        df = run_query(conn, f.stem, QUERY_PARAMS.get(f.stem))
        assert isinstance(df, pd.DataFrame) and not df.empty, f.stem


def test_load_metrics_named_joins_names_and_types(fixture_db):
    from src.db import load_metrics_named

    df = load_metrics_named(connect(fixture_db))
    assert len(df) == 8                      # 4 counties x 2 years
    assert {"name", "voivodeship", "county_type", "type", "quality_grade", "teryt", "gfr"} <= set(df.columns)
    row = df[(df["name"] == "Powiat bocheński") & (df["year"] == 2024)].iloc[0]
    assert row["voivodeship"] == "Małopolskie" and row["type"] == "Resilient"


def test_load_national_is_weighted(fixture_db):
    from src.db import load_national

    df = load_national(connect(fixture_db)).set_index("year")
    births = 8000 + 900 + 600 + 7500
    women = 200000 + 20000 + 20000 + 150000
    assert df.loc[2024, "births"] == births
    assert df.loc[2024, "gfr"] == pytest.approx(births / women * 1000)


def test_metrics_named_label_is_unique_per_county(fixture_db):
    from src.db import load_metrics_named

    df = load_metrics_named(connect(fixture_db))
    assert df.groupby("label")["county_id"].nunique().max() == 1
    assert "Powiat bocheński (Małopolskie)" in set(df["label"])


def test_ensure_database_replaces_empty_file(tmp_path, monkeypatch, fixture_db):
    from src.db import ensure_database

    target = tmp_path / "data" / "project.db"
    target.parent.mkdir()
    target.write_bytes(b"")                     # what sqlite3.connect leaves behind

    class Resp:
        content = fixture_db.read_bytes()
        def raise_for_status(self): pass

    monkeypatch.setattr("src.db.requests.get", lambda url, timeout: Resp())
    ensure_database(target, "http://example.invalid/project.db")
    assert target.stat().st_size > 0
    assert not run_query(connect(target), "missing_data_report").empty


def test_ensure_database_keeps_valid_file(fixture_db, monkeypatch):
    from src.db import ensure_database

    monkeypatch.setattr("src.db.requests.get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no download")))
    assert ensure_database(fixture_db, "http://example.invalid") == fixture_db


def test_voiv_gfr_skips_incomplete_years(fixture_db):
    conn = connect(fixture_db)
    conn.execute("UPDATE county_metrics SET births = NULL WHERE county_id = '011212001000' AND year = 2014")
    conn.commit()
    df = run_query(conn, "voiv_rates_by_year")
    assert not ((df["voivodeship"] == "Małopolskie") & (df["year"] == 2014)).any()
    assert ((df["voivodeship"] == "Małopolskie") & (df["year"] == 2024)).any()


def test_national_skips_incomplete_years(fixture_db):
    from src.db import load_national

    conn = connect(fixture_db)
    conn.execute("UPDATE county_metrics SET births = NULL WHERE county_id = '011212001000' AND year = 2014")
    conn.commit()
    assert list(load_national(conn)["year"]) == [2024]



def test_area_type_trend_groups_by_area(fixture_db):
    df = run_query(connect(fixture_db), "area_type_trend")
    row = df[(df["area_type"] == "Metro core") & (df["year"] == 2024)].iloc[0]
    assert row["births"] == 8000 + 7500
    assert row["gfr"] == pytest.approx((8000 + 7500) / (200000 + 150000) * 1000)
    assert {"sfr", "n_counties"} <= set(df.columns)


def test_tfr_validation_has_both_measures(fixture_db):
    df = run_query(connect(fixture_db), "tfr_validation")
    assert {"gfr", "sfr", "tfr"} <= set(df.columns)


def test_national_has_tfr_from_age_specific_rates(fixture_db):
    from src.db import load_national

    df = load_national(connect(fixture_db)).set_index("year")
    assert df.loc[2024, "tfr"] == pytest.approx(5 * (0.01 + 0.04 + 0.09 + 0.08 + 0.03 + 0.006 + 0.0004))


def test_ensure_database_rejects_a_download_that_is_not_a_database(tmp_path, monkeypatch, fixture_db):
    from src.db import ensure_database

    target = tmp_path / "project.db"

    class Resp:
        content = b"<html>404</html>"
        def raise_for_status(self): pass

    monkeypatch.setattr("src.db.requests.get", lambda url, timeout: Resp())
    with pytest.raises(ValueError):
        ensure_database(target, "http://example.invalid/project.db")
    assert not target.exists()                      # nothing half-written left behind



def test_national_has_official_tfr_next_to_own_estimate(fixture_db):
    from src.db import load_national

    df = load_national(connect(fixture_db)).set_index("year")
    assert df.loc[2024, "official_tfr"] == pytest.approx(1.15)
    assert pd.isna(df.loc[2014, "official_tfr"])



def test_voiv_by_year_has_pooled_sfr(fixture_db):
    df = run_query(connect(fixture_db), "voiv_rates_by_year")
    row = df[(df["voivodeship"] == "Małopolskie") & (df["year"] == 2024)].iloc[0]
    assert row["sfr"] == pytest.approx((8000 + 900) / ((200000 + 20000) * 0.04))



def test_top_bottom_excludes_small_counties(fixture_db):
    df = run_query(connect(fixture_db), "top_bottom_counties", {"year": 2024, "n": 2, "min_births": 1000})
    assert set(df["county_name"]) == {"City with powiat status Kraków", "City with powiat status Wrocław"}


def test_change_ranked_pools_three_year_windows(fixture_db):
    # add 2023 inside the end window (2022–24) with 3× the births and the same expected births:
    # pooled end SFR = (3b + b) / (e + e) = 2 × the 2024 value, not 3× (mean of rates) nor 1×
    import sqlite3
    conn = sqlite3.connect(fixture_db)
    single = dict(conn.execute("SELECT county_id, births / expected_births FROM county_metrics WHERE year = 2024"))
    conn.execute("""INSERT INTO county_metrics (county_id, year, births, women_15_49, expected_births, gfr, sfr)
                    SELECT county_id, 2023, births * 3, women_15_49, expected_births, gfr, sfr * 3
                    FROM county_metrics WHERE year = 2024""")
    conn.commit()
    names = dict(conn.execute("SELECT name, county_id FROM counties"))
    df = run_query(connect(fixture_db), "change_ranked", {"y0": 2014, "y1": 2024})
    for name, sfr_end in zip(df["county_name"], df["sfr_end"], strict=True):
        assert sfr_end == pytest.approx(2 * single[names[name]], abs=1e-3)



def test_wage_quintiles_report_pooled_sfr(fixture_db):
    df = run_query(connect(fixture_db), "wage_quintiles", {"year": 2024})
    assert {"wage_quintile", "n_counties", "pooled_sfr", "births"} <= set(df.columns)
    assert df["n_counties"].sum() == 4


def test_city_vs_land_trend_uses_sfr(fixture_db):
    df = run_query(connect(fixture_db), "city_vs_land_trend")
    assert {"county_type", "year", "sfr"} <= set(df.columns)
    city = df[(df["county_type"] == "city") & (df["year"] == 2024)].iloc[0]
    conn = sqlite3.connect(fixture_db)
    births, expected = conn.execute("""SELECT SUM(m.births), SUM(m.expected_births) FROM county_metrics m
        JOIN counties c USING (county_id) WHERE c.county_type = 'city' AND m.year = 2024""").fetchone()
    assert city["sfr"] == pytest.approx(births / expected)


def test_typology_by_area_counts_every_county(fixture_db):
    df = run_query(connect(fixture_db), "typology_by_area")
    assert {"area_type", "type", "n_counties"} <= set(df.columns) and df["n_counties"].sum() == 4
