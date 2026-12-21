"""Demographic metrics per county and year.

GFR (general fertility rate) = live births per 1000 women aged 15–49. Unlike the
crude birth rate it ignores the population outside 15–49, but it still depends
on the age structure WITHIN 15–49; the age-standardised ratio (SFR, see
src/standardise.py) removes that too.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.standardise import AGE_GROUPS, standardised_rates

WOMEN_GROUPS = ["women_15_19", "women_20_24", "women_25_29", "women_30_34",
                "women_35_39", "women_40_44", "women_45_49"]

# Columns of the final metrics table (also the `county_metrics` SQL table).
METRIC_COLUMNS = [
    "county_id", "year", "births", "women_15_49", "population", "gfr", "crude_birth_rate",
    "wage_index", "unemployment", "nursery_places_per_100", "dwellings_per_1000",
    "net_migration", "urban_share", "expected_births", "sfr", "tfr_std",
]

# Explanatory variables copied straight from the harmonised data.
PASS_THROUGH = ["births", "population", "wage_index", "unemployment",
                "dwellings_per_1000", "net_migration", "urban_share"]


def gfr(births: pd.Series, women_15_49: pd.Series) -> pd.Series:
    """Births per 1000 women aged 15–49; NaN where the denominator is 0 or missing."""
    women = women_15_49.where(women_15_49 > 0)
    return births / women * 1000


def build_county_metrics(obs_h: pd.DataFrame, asfr: pd.DataFrame | None = None) -> pd.DataFrame:
    """Harmonised long data (county_id, variable, year, value) → one row per county-year.

    With ``asfr`` (national age-specific fertility rates, see src/standardise.py)
    the age-standardised columns expected_births, sfr and tfr_std are added.
    """
    wide = obs_h.pivot_table(
        index=["county_id", "year"], columns="variable", values="value", aggfunc="first", dropna=False
    )
    for col in PASS_THROUGH + WOMEN_GROUPS + ["nursery_places_per_1000"]:
        if col not in wide.columns:
            wide[col] = np.nan

    # sum(min_count=7): if any age group is missing the total is unknown, not too small
    wide["women_15_49"] = wide[WOMEN_GROUPS].sum(axis=1, min_count=len(WOMEN_GROUPS))
    wide["gfr"] = gfr(wide["births"], wide["women_15_49"])
    wide["crude_birth_rate"] = wide["births"] / wide["population"].where(wide["population"] > 0) * 1000
    # GUS publishes nursery places per 1000 children under 3; we show it per 100
    wide["nursery_places_per_100"] = wide["nursery_places_per_1000"] / 10
    wide = wide.reset_index()
    if asfr is not None:
        wide = standardised_rates(wide, asfr)
    else:
        wide[["expected_births", "sfr", "tfr_std"]] = np.nan
    return wide[METRIC_COLUMNS]


def partial_corr(df: pd.DataFrame, x: str, y: str, controls: list[str]) -> float:
    """Correlation of x and y after removing the linear influence of ``controls`` from both.

    Each variable is regressed on the controls (least squares with NumPy); the
    residuals — the part the controls cannot explain — are then correlated.
    """
    d = df[[x, y] + controls].dropna()
    design = np.column_stack([np.ones(len(d))] + [d[c].to_numpy() for c in controls])

    def residual(col: str) -> np.ndarray:
        coefficients = np.linalg.lstsq(design, d[col].to_numpy(), rcond=None)[0]
        return d[col].to_numpy() - design @ coefficients

    return float(np.corrcoef(residual(x), residual(y))[0, 1])


def association_table(df: pd.DataFrame, variables: list[str], controls: list[str], y: str = "sfr") -> pd.DataFrame:
    """For each variable: its correlation with ``y`` (raw) and the partial correlation given ``controls``."""
    rows = {v: {"raw": df[[v, y]].corr().iloc[0, 1], "controlled": partial_corr(df, v, y, controls)}
            for v in variables}
    return pd.DataFrame.from_dict(rows, orient="index")
