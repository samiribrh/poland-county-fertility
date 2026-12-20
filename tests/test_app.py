"""Smoke tests for the Streamlit app, run headless against the fixture database."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.test_geo import tiny_geojson

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def app(fixture_db, monkeypatch):
    import streamlit as st

    from src import config

    st.cache_data.clear()
    monkeypatch.setattr(config, "DB_PATH", fixture_db)
    monkeypatch.setattr("src.geo.load_geojson", lambda url, cache: tiny_geojson(["1261", "1201", "0221", "0264"]))
    at = AppTest.from_file(APP, default_timeout=300)  # generous: slow disks (WSL) can exceed 60s
    return at.run()


def test_app_runs_on_fixture_db(app):
    assert not app.exception
    assert len(app.tabs) == 7
    assert app.metric  # KPI cards rendered


def test_app_empty_filter_shows_info(app):
    app.sidebar.multiselect(key="voivodeships").set_value(["Małopolskie"])
    app.sidebar.multiselect(key="typology").set_value(["Struggling"])   # only exists in Dolnośląskie
    app.run()
    assert not app.exception
    assert any("No counties match the filters" in i.value for i in app.info)


def test_county_profile_switches_county(app):
    app.selectbox(key="profile_county").set_value("Powiat bocheński (Małopolskie)").run()
    assert not app.exception
