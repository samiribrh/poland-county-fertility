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
    return re.sub(r"\s+(since|od|to|do)\s+\d{4}$", "", base).strip()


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


# --- Split / merge detection -------------------------------------------------
SPLIT_JUMP = SPLIT_DROP  # same threshold for a county that suddenly gains a city


def _find_partner(uid: str, before_year: int, after_year: int, series: pd.DataFrame,
                  names: pd.Series, direction: str) -> str | None:
    """Find the county that lost (direction='drop') or gained ('rise') >40% of births
    between two years, in the same voivodeship; prefer a name match with the city."""
    candidates = []
    for other in series.index:
        if other == uid or voiv_id_of(other) != voiv_id_of(uid):
            continue
        before, after = series.loc[other].get(before_year), series.loc[other].get(after_year)
        if pd.isna(before) or pd.isna(after) or before <= 0:
            continue
        change = (after - before) / before
        if (direction == "drop" and change < -SPLIT_DROP) or (direction == "rise" and change > SPLIT_JUMP):
            candidates.append(other)
    base = city_base_name(names[uid]).lower()[:5]
    named = [c for c in candidates if base and base in names[c].lower()]
    if named:
        return named[0]
    return candidates[0] if len(candidates) == 1 else None


def detect_splits(obs: pd.DataFrame, years: list[int]) -> pd.DataFrame:
    """Find units that appear or disappear during the period and map them to a stable county.

    - A unit whose births START after the first year (a city split off in year Y)
      is merged into the county whose births DROPPED by >40% in Y.
    - A unit whose births END before the last year (a city absorbed in year Y)
      is merged into the county whose births ROSE by >40% in Y.
    Name matches ("Wałbrzych" ↔ "wałbrzyski") are preferred.
    Returns ``unit_map(original_unit_id, county_id, reason, change_year)`` for all units.
    """
    births = obs[obs["variable"] == "births"].dropna(subset=["value_clean"])
    names = obs.drop_duplicates("unit_id").set_index("unit_id")["unit_name"]
    series = births.pivot_table(index="unit_id", columns="year", values="value_clean")
    first_year = births.groupby("unit_id")["year"].min()
    last_year = births.groupby("unit_id")["year"].max()

    mapping = {uid: (uid, "unchanged", None) for uid in names.index}
    for uid in series.index:
        start, end = first_year[uid], last_year[uid]
        if start > years[0]:          # appeared: split off from a county
            change_year, kind = int(start), "split"
            partner = _find_partner(uid, start - 1, start, series, names, "drop")
        elif end < years[-1] - 1:     # disappeared (a unit missing only the newest year is not "gone")
            change_year, kind = int(end + 1), "merged"
            partner = _find_partner(uid, end, end + 1, series, names, "rise")
        else:
            continue
        if partner is None:
            log.warning("Unit %s (%s) changes in the period but no partner county found", uid, names[uid])
            continue
        if kind == "split":
            reason = f"split {change_year}: merged into {names[partner]}"
        else:
            reason = f"merged {change_year}: absorbed by {names[partner]}"
        mapping[uid] = (partner, reason, change_year)
        log.info("Harmonisation: %s → %s", names[uid], names[partner])

    out = pd.DataFrame(
        [(orig, cid, reason, year) for orig, (cid, reason, year) in mapping.items()],
        columns=["original_unit_id", "county_id", "reason", "change_year"],
    )
    out["change_year"] = out["change_year"].astype("Int64")
    return out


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

    Count variables are summed; if any part is missing the total is NaN. Rates and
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
    # if ANY part of a merged unit is missing, the total is unknown (NaN), not too small
    summed = counts.groupby(keys)["value_clean"].agg(
        lambda s: s.sum() if s.notna().all() else np.nan).rename("value")
    others = df[~df["variable"].isin(COUNT_VARIABLES)]
    parts = [summed]
    if not others.empty:  # groupby.apply on an empty frame returns a DataFrame, not a Series
        parts.append(others.groupby(keys)[["value_clean", "weight"]].apply(_weighted_mean).rename("value"))
    return pd.concat(parts).reset_index().sort_values(keys, ignore_index=True)
