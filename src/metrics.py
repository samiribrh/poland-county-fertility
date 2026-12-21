"""Demographic metrics per county and year, plus validation against official TFR.

Headline metric: General Fertility Rate (GFR) = live births per 1000 women aged
15–49. It is better than the crude birth rate (births per 1000 people) because
it does not punish counties for simply having many old people.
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
    for col in PASS_THROUGH + WOMEN_GROUPS + ["nursery_places", "children_0_2", "nursery_places_per_1000"]:
        if col not in wide.columns:
            wide[col] = np.nan

    # sum(min_count=7): if any age group is missing the total is unknown, not too small
    wide["women_15_49"] = wide[WOMEN_GROUPS].sum(axis=1, min_count=len(WOMEN_GROUPS))
    wide["gfr"] = gfr(wide["births"], wide["women_15_49"])
    wide["crude_birth_rate"] = wide["births"] / wide["population"].where(wide["population"] > 0) * 1000
    children = wide["children_0_2"].where(wide["children_0_2"] > 0)
    from_counts = wide["nursery_places"] / children * 100
    # GUS publishes the indicator per 1000 children up to 3; prefer it when present
    wide["nursery_places_per_100"] = (wide["nursery_places_per_1000"] / 10).fillna(from_counts)
    wide = wide.reset_index()
    if asfr is not None:
        wide = standardised_rates(wide, asfr)
    else:
        wide[["expected_births", "sfr", "tfr_std"]] = np.nan
    return wide[METRIC_COLUMNS]


def change_between(metrics: pd.DataFrame, col: str, y0: int, y1: int) -> pd.DataFrame:
    """Absolute and % change of ``col`` between two years, per county."""
    a = metrics[metrics["year"] == y0].set_index("county_id")[col].rename("value_y0")
    b = metrics[metrics["year"] == y1].set_index("county_id")[col].rename("value_y1")
    out = pd.concat([a, b], axis=1)
    out["abs_change"] = out["value_y1"] - out["value_y0"]
    out["pct_change"] = out["abs_change"] / out["value_y0"].where(out["value_y0"] != 0) * 100
    return out.reset_index().rename(columns={"index": "county_id"})


def subregion_gfr(metrics: pd.DataFrame, counties: pd.DataFrame) -> pd.DataFrame:
    """GFR per subregion: sum births and women first, then divide (never average rates)."""
    df = metrics.merge(counties[["county_id", "subregion_id"]], on="county_id")
    sums = df.groupby(["subregion_id", "year"])[["births", "women_15_49"]].sum(min_count=1).reset_index()
    sums["gfr"] = gfr(sums["births"], sums["women_15_49"])
    return sums


def validate_against_tfr(sub_gfr: pd.DataFrame, tfr: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """Join our subregion GFR with official TFR; Spearman rank correlation for the latest common year."""
    merged = sub_gfr.merge(tfr, on=["subregion_id", "year"]).dropna(subset=["gfr", "tfr"])
    if merged.empty:
        return merged, float("nan")
    latest = merged[merged["year"] == merged["year"].max()]
    rho = latest[["gfr", "tfr"]].corr(method="spearman").loc["gfr", "tfr"]
    return latest.reset_index(drop=True), float(rho)
