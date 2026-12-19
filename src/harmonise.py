"""Unit hierarchy (county → subregion → voivodeship) and territorial harmonisation.

Problem: county borders change. In 2013 the city of Wałbrzych became its own
county, so "Powiat wałbrzyski" suddenly lost ~2/3 of its births. A naive trend
would show a fake collapse. Fix: map every original unit to a stable
*analysis unit* and recompute values for that unit in every year.
"""

from __future__ import annotations

import logging
import re

import numpy as np
import pandas as pd

from src.config import COUNT_VARIABLES

log = logging.getLogger(__name__)

SPLIT_DROP = 0.40  # a land county losing >40% of births in one year = a split


# --- Unit codes and names ----------------------------------------------------
def teryt_from_unit_id(unit_id: str) -> str:
    """BDL id ``MM WW R SS PP GGG`` → 4-digit TERYT county code ``WWPP`` (used by maps)."""
    return unit_id[2:4] + unit_id[7:9]


def voiv_id_of(unit_id: str) -> str:
    """The voivodeship's BDL id: same first 4 digits, the rest zeros."""
    return unit_id[:4] + "0" * 8


def county_type(name: str) -> str:
    """'city' for a city with county status, otherwise 'land'."""
    if name.startswith("City with powiat status") or name.startswith("Powiat m."):
        return "city"
    return "land"


def city_base_name(name: str) -> str:
    """'City with powiat status Wałbrzych since 2013' → 'Wałbrzych'."""
    base = re.sub(r"^(City with powiat status|Powiat m\.)\s*", "", name)
    return re.sub(r"\s+(since|od)\s+\d{4}$", "", base).strip()


def build_unit_tables(
    units_2: list[dict], units_4: list[dict], units_5: list[dict]
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Build voivodeships, subregions and counties_raw tables from /units responses."""
    voivodeships = pd.DataFrame(
        [{"voiv_id": u["id"], "name": u["name"].title()} for u in units_2]
    )
    subregions = pd.DataFrame(
        [{"subregion_id": u["id"], "name": u["name"], "voiv_id": voiv_id_of(u["id"])} for u in units_4]
    )
    counties = pd.DataFrame(
        [
            {
                "unit_id": u["id"],
                "name": u["name"],
                "subregion_id": u["parentId"],
                "voiv_id": voiv_id_of(u["id"]),
                "county_type": county_type(u["name"]),
                "teryt": teryt_from_unit_id(u["id"]),
            }
            for u in units_5
        ]
    )
    return voivodeships, subregions, counties


# --- Split detection ---------------------------------------------------------
def detect_splits(obs: pd.DataFrame, years: list[int]) -> pd.DataFrame:
    """Find counties created during the period and the land county they came from.

    Rule: a unit whose births start after the first year is "new" in year Y.
    Its parent is a county in the same voivodeship whose births fell by more
    than 40% in Y, preferring one whose name matches the city's name.
    Returns ``unit_map(original_unit_id, county_id, reason)`` for all units.
    """
    births = obs[obs["variable"] == "births"].dropna(subset=["value_clean"])
    names = obs.drop_duplicates("unit_id").set_index("unit_id")["unit_name"]
    series = births.pivot_table(index="unit_id", columns="year", values="value_clean")
    first_year = births.groupby("unit_id")["year"].min()

    mapping = {uid: (uid, "unchanged") for uid in names.index}
    for uid, start in first_year.items():
        if start <= years[0]:
            continue
        candidates = []
        for other in series.index:
            if other == uid or voiv_id_of(other) != voiv_id_of(uid):
                continue
            before, after = series.loc[other].get(start - 1), series.loc[other].get(start)
            if pd.notna(before) and pd.notna(after) and before > 0 and (before - after) / before > SPLIT_DROP:
                candidates.append(other)
        base = city_base_name(names[uid]).lower()[:5]
        named = [c for c in candidates if base and base in names[c].lower()]
        chosen = named[0] if named else (candidates[0] if len(candidates) == 1 else None)
        if chosen is None:
            log.warning("Unit %s (%s) starts in %s but no parent county found", uid, names[uid], start)
            continue
        mapping[uid] = (chosen, f"split {start}: merged into {names[chosen]}")
        log.info("Harmonisation: %s → %s (split in %s)", names[uid], names[chosen], start)

    return pd.DataFrame(
        [(orig, cid, reason) for orig, (cid, reason) in mapping.items()],
        columns=["original_unit_id", "county_id", "reason"],
    )


# --- Harmonisation -----------------------------------------------------------
def _weighted_mean(group: pd.DataFrame) -> float:
    valid = group.dropna(subset=["value_clean"])
    if valid.empty:
        return np.nan
    weights = valid["weight"]
    if weights.isna().any() or weights.sum() == 0:
        return float(valid["value_clean"].mean())
    return float(np.average(valid["value_clean"], weights=weights))


def harmonise(obs: pd.DataFrame, unit_map: pd.DataFrame, population: pd.DataFrame | None) -> pd.DataFrame:
    """Re-express observations on analysis units: ``county_id, variable, year, value``.

    Count variables are summed (NaN stays NaN if every part is NaN). Rates and
    indices get a population-weighted mean of the parts (an approximation,
    documented in the README).
    """
    df = obs.merge(unit_map, left_on="unit_id", right_on="original_unit_id", how="left")
    df["county_id"] = df["county_id"].fillna(df["unit_id"])
    if population is not None:
        df = df.merge(
            population.rename(columns={"population": "weight"}), on=["unit_id", "year"], how="left"
        )
    else:
        df["weight"] = np.nan

    keys = ["county_id", "variable", "year"]
    counts = df[df["variable"].isin(COUNT_VARIABLES)]
    summed = counts.groupby(keys)["value_clean"].sum(min_count=1).rename("value")
    others = df[~df["variable"].isin(COUNT_VARIABLES)]
    parts = [summed]
    if not others.empty:  # groupby.apply on an empty frame returns a DataFrame, not a Series
        parts.append(others.groupby(keys)[["value_clean", "weight"]].apply(_weighted_mean).rename("value"))
    return pd.concat(parts).reset_index().sort_values(keys, ignore_index=True)
