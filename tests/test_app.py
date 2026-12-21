"""Smoke tests for the Streamlit app, run headless against the fixture database."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.test_geo import tiny_geojson

APP = str(Path(__file__).resolve().parent.parent / "app.py")
TABS = ["Overview", "Trends", "Why births fell", "What goes with fertility", "County profile", "Data quality",
        "About & definitions"]


@pytest.fixture
def app(fixture_db, monkeypatch):
    import streamlit as st

    from src import config

    st.cache_data.clear()
    monkeypatch.setattr(config, "DB_PATH", fixture_db)
    monkeypatch.setattr("src.geo.load_geojson", lambda url, cache: tiny_geojson(["1261", "1201", "0221", "0264"]))
    at = AppTest.from_file(APP, default_timeout=300)  # generous: slow disks (WSL) can exceed 60s
    return at.run()


def all_text(app) -> str:
    return " ".join(str(e.value) for kind in ("markdown", "caption", "info", "warning", "subheader")
                    for e in getattr(app, kind))


def test_app_runs_on_fixture_db(app):
    assert not app.exception
    assert [t.label for t in app.tabs] == TABS
    assert app.metric  # KPI cards rendered


def test_sidebar_only_selects_counties(app):
    # year and measure live in the tabs that use them, so no tab can silently ignore them
    keys = {w.key for kind in ("slider", "radio", "multiselect", "select_slider") for w in getattr(app.sidebar, kind)}
    assert keys == {"voivodeships", "area_type"}      # city/land is implied by the area type


def test_key_findings_say_they_describe_poland(app):
    assert any("Poland" in i.value and "not filtered" in i.value for i in app.info)


def test_app_empty_filter_shows_info(app):
    app.sidebar.multiselect(key="voivodeships").set_value(["Małopolskie"])
    app.sidebar.multiselect(key="area_type").set_value(["Suburban ring"])   # only exists in Dolnośląskie
    app.run()
    assert not app.exception
    assert any("No counties match the filters" in i.value for i in app.info)


def test_single_voivodeship_titles_do_not_compare_it_with_itself(app):
    app.sidebar.multiselect(key="voivodeships").set_value(["Dolnośląskie"]).run()
    assert not app.exception
    text = all_text(app)
    assert "highest Dolnośląskie" not in text and "Dolnośląskie 2×" not in text


def test_association_year_is_chosen_in_its_tab(app):
    app.slider(key="assoc_year").set_value(2014).run()
    assert not app.exception


def test_map_change_view_runs(app):
    app.radio(key="map_view").set_value(app.radio(key="map_view").options[1]).run()
    assert not app.exception


def test_county_profile_switches_county(app):
    app.selectbox(key="profile_county").set_value("bocheński (Małopolskie)").run()
    assert not app.exception


def test_kpis_do_not_repeat_the_findings(app):
    labels = [m.label for m in app.metric]
    assert any("below Poland" in label for label in labels)
    assert not any("fertility fell" in label for label in labels)
