"""Turn raw BDL JSON into a tidy table and apply the data-flag policy.

Every BDL value comes with an ``attrId`` (a quality flag). We never drop or
zero-fill flagged values silently: each one gets a clean value (or NaN) plus
a *reason*, so missing data can be reported and defended.
"""

from __future__ import annotations

import logging
import math

import pandas as pd

from src.config import FLAG_POLICY

log = logging.getLogger(__name__)

COLUMNS = ["unit_id", "unit_name", "variable", "year", "value", "flag"]


def flatten(raw: list[dict], short_name: str) -> pd.DataFrame:
    """Flatten ``[{id, name, values: [{year, val, attrId}]}]`` into one row per value.

    ``unit_id`` stays a string: the 12-digit BDL codes have leading zeros.
    """
    rows = []
    for unit in raw:
        for v in unit.get("values", []):
            rows.append(
                {
                    "unit_id": str(unit["id"]),
                    "unit_name": unit["name"],
                    "variable": short_name,
                    "year": int(v["year"]),
                    "value": float(v["val"]) if v.get("val") is not None else math.nan,
                    "flag": int(v.get("attrId", 1)),
                }
            )
    df = pd.DataFrame(rows, columns=COLUMNS)
    return df.astype({"unit_id": str, "year": "int64", "value": "float64", "flag": "int64"})


def apply_flag_policy(flag: int, value: float) -> tuple[float, str]:
    """Return ``(clean_value, reason)`` for one value according to FLAG_POLICY."""
    policy = FLAG_POLICY.get(flag)
    if policy is None:
        log.warning("Unknown BDL flag %s: value treated as missing", flag)
        return math.nan, "unknown_flag"
    elif policy == "keep":
        return value, "ok"
    elif policy == "missing_confidential":
        return math.nan, "confidential"
    elif policy == "missing_not_published":
        return math.nan, "not_published"
    elif policy == "keep_preliminary":
        return value, "preliminary"
    elif policy == "keep_method_break":
        return value, "method_break"
    elif policy == "missing_territorial":
        return math.nan, "territorial"
    elif policy == "missing_aggregate":
        return math.nan, "aggregate_double_count"
    else:
        raise ValueError(f"FLAG_POLICY has an unknown policy name: {policy!r}")


def clean_observations(df: pd.DataFrame) -> pd.DataFrame:
    """Add ``value_clean``, ``reason``, ``is_preliminary`` and ``method_break`` columns."""
    out = df.copy()
    results = [apply_flag_policy(f, v) for f, v in zip(out["flag"], out["value"], strict=True)]
    out["value_clean"] = [r[0] for r in results]
    out["reason"] = [r[1] for r in results]
    out["is_preliminary"] = out["reason"] == "preliminary"
    out["method_break"] = out["reason"] == "method_break"
    return out


def missing_report(df: pd.DataFrame) -> pd.DataFrame:
    """Count non-``ok`` values by variable, year and reason (input: clean_observations output)."""
    flagged = df[df["reason"] != "ok"]
    return (
        flagged.groupby(["variable", "year", "reason"])
        .size()
        .reset_index(name="n")
        .sort_values(["variable", "year", "reason"], ignore_index=True)
    )


def availability_summary(panel: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """One row per variable: the years it exists and the gaps inside that period.

    ``panel`` has one row per county and year. A year counts as available if any
    county has a value; a gap is a missing county-year inside the available period.
    """
    n_counties = panel["county_id"].nunique()
    rows = []
    for col in columns:
        has_value = panel[col].notna()
        years_with_data = sorted(panel.loc[has_value, "year"].unique())
        if not years_with_data:
            rows.append({"variable": col, "available": "never", "gaps": "–"})
            continue
        first, last = years_with_data[0], years_with_data[-1]
        inside = panel[panel["year"].between(first, last)]
        missing = inside[inside[col].isna()].groupby("year").size()
        gaps = [f"{year}: missing for {n} of {n_counties} counties" for year, n in missing.items()]
        rows.append({"variable": col, "available": f"{first}–{last}", "gaps": "; ".join(gaps) or "none"})
    return pd.DataFrame(rows, columns=["variable", "available", "gaps"])
