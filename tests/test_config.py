"""Sanity checks for the project-wide settings in src/config.py."""

from src import config


def test_years_and_policy():
    assert config.YEARS[0] == 2002
    assert config.YEARS[-1] == 2025
    assert config.LAST_YEAR == 2025
    assert config.FLAG_POLICY[1] == "keep"
    assert config.FLAG_POLICY[91] == "missing_confidential"
    assert "births" in config.COUNT_VARIABLES
    assert config.DB_PATH.name == "project.db"


def test_pinned_variables_present():
    # Verified against the live API on 2026-12-18.
    assert config.VARIABLES["births"] == 59
    assert config.VARIABLES["wage_index"] == 64429
