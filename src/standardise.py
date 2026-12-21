"""Age standardisation: separate "how many women, of which ages" from "how fertile".

GFR divides births by all women aged 15–49, so it falls when the women get
OLDER (e.g. the large 1980s cohorts moving from their 30s into their 40s) even
if no woman changes her behaviour. Indirect standardisation fixes this:

    expected births  = Σ  women in age group  ×  national birth rate of that age group
    SFR              = observed births / expected births     (1.0 = national level)
    age-std. TFR     = SFR × national TFR                    (children per woman)

The national age-specific fertility rates (ASFR) come from GUS "live births by
single age of mother" (national level) and our county counts of women by age.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

AGE_GROUPS = ["women_15_19", "women_20_24", "women_25_29", "women_30_34",
              "women_35_39", "women_40_44", "women_45_49"]


def age_group(label: str) -> str:
    """Mother's age label from GUS ('12 and less', '13' … '49', '50 and more') → 5-year group.

    Births to mothers under 15 are counted in 15–19 and those of 50+ in 45–49
    (the usual demographic convention: rates are defined for ages 15–49).
    """
    if label.startswith("12"):
        return AGE_GROUPS[0]
    if label.startswith("50"):
        return AGE_GROUPS[-1]
    if not label.isdigit():
        raise ValueError(f"Not a mother's age: {label!r}")
    age = int(label)
    if age < 20:
        return AGE_GROUPS[0]
    index = min((age - 15) // 5, len(AGE_GROUPS) - 1)
    return AGE_GROUPS[index]


def national_asfr(births_by_age: pd.DataFrame, women_national: pd.DataFrame) -> pd.DataFrame:
    """National age-specific fertility rates (births per woman) by year and 5-year group.

    ``births_by_age``: columns year, age (GUS label), births.
    ``women_national``: one row per year with columns women_15_19 … women_45_49.
    Returns a frame indexed by year with one column per age group.
    """
    births = births_by_age.assign(group=births_by_age["age"].map(age_group))
    births = births.pivot_table(index="year", columns="group", values="births", aggfunc="sum")
    births = births.reindex(columns=AGE_GROUPS, fill_value=0.0).fillna(0.0)
    women = women_national.set_index("year").reindex(columns=AGE_GROUPS)
    rates = births / women.where(women > 0)
    rates = rates.where(births > 0, 0.0)                  # no births in a group → rate 0
    return rates.loc[births.index.intersection(women.index)]


def expected_births(wide: pd.DataFrame, asfr: pd.DataFrame) -> pd.Series:
    """Births a county would have if its women had the national rates of that year (NaN if no rates)."""
    rates = asfr.reindex(wide["year"].to_numpy())           # one row of rates per county-year
    women = wide[AGE_GROUPS].to_numpy()
    expected = np.sum(women * rates[AGE_GROUPS].to_numpy(), axis=1)
    return pd.Series(expected, index=wide.index, name="expected_births")


def standardised_rates(wide: pd.DataFrame, asfr: pd.DataFrame) -> pd.DataFrame:
    """Add ``expected_births``, ``sfr`` (observed / expected) and ``tfr_std`` (SFR × national TFR)."""
    out = wide.copy()
    out["expected_births"] = expected_births(out, asfr)
    out["sfr"] = out["births"] / out["expected_births"].where(out["expected_births"] > 0)
    national_tfr = 5 * asfr[AGE_GROUPS].sum(axis=1)       # 5 years per group
    out["tfr_std"] = out["sfr"] * out["year"].map(national_tfr)
    return out


def decompose_births(births0: float, women0: float, expected0: float,
                     births1: float, women1: float, expected1: float) -> dict[str, float]:
    """Split a change in births into three multiplicative parts (shares of the log change, in %):

        births = women  ×  (expected / women)   ×  (births / expected)
                 count     age structure            fertility level

    ``expected0`` and ``expected1`` must use the SAME fixed age-specific rates
    (e.g. the start year's national rates); otherwise rate changes leak into
    the age-structure part.
    """
    parts = {
        "women": math.log(women1 / women0),
        "age_structure": math.log((expected1 / women1) / (expected0 / women0)),
        "fertility": math.log((births1 / expected1) / (births0 / expected0)),
    }
    total = sum(parts.values())                            # = log(births1 / births0)
    result = {"births_change_pct": (births1 / births0 - 1) * 100}
    for name, value in parts.items():
        result[f"share_{name}"] = value / total * 100 if total else 0.0
    return result


def decompose_from_tables(women_age: pd.DataFrame, asfr_long: pd.DataFrame, births: pd.DataFrame,
                          groups: pd.Series, y0: int, y1: int) -> pd.DataFrame:
    """Births decomposition y0 → y1 for Poland and for each group of counties.

    ``women_age``: county_id, year, age_group, women   (table county_women_age)
    ``asfr_long``: year, age_group, asfr               (table national_asfr)
    ``births``:    county_id, year, births
    ``groups``:    county_id → group label (e.g. area type)
    Expected births in BOTH years use the y0 national rates (a fixed standard).
    """
    standard = asfr_long[asfr_long["year"] == y0].set_index("age_group")["asfr"]
    women = women_age[women_age["year"].isin([y0, y1])].copy()
    women["expected"] = women["women"] * women["age_group"].map(standard)
    per_county = women.groupby(["county_id", "year"])[["women", "expected"]].sum().reset_index()
    per_county = per_county.merge(births, on=["county_id", "year"])
    per_county["group"] = per_county["county_id"].map(groups)

    rows = []
    for label, part in [("Poland", per_county)] + list(per_county.groupby("group")):
        totals = part.groupby("year")[["births", "women", "expected"]].sum()
        if not {y0, y1} <= set(totals.index):
            continue
        t0, t1 = totals.loc[y0], totals.loc[y1]
        parts = decompose_births(t0["births"], t0["women"], t0["expected"],
                                 t1["births"], t1["women"], t1["expected"])
        rows.append({"group": label, "births_start": t0["births"], "births_end": t1["births"], **parts})
    return pd.DataFrame(rows)
