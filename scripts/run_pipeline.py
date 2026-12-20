"""One command that rebuilds everything: API → clean → harmonise → metrics → SQLite → figures.

Usage:
    python scripts/run_pipeline.py            # uses cached API responses where available
    python scripts/run_pipeline.py --refresh  # deletes the cache and downloads everything again

Needs a BDL API key in .env (BDL_API_KEY=...). See README.
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib

matplotlib.use("Agg")

import pandas as pd
from dotenv import load_dotenv

from src import plots
from src.bdl_client import BDLClient
from src.config import (
    DB_PATH, FIG_DIR, FLAG_POLICY, PROCESSED_DIR, RAW_DIR, ROOT, STITCHED_VARIABLES, TYPOLOGY, VARIABLES,
    WOMEN_AGE_VARIABLES, YEARS,
)
from src.db import connect, create_schema, load_tables, run_query
from src.extract import extract_all
from src.harmonise import build_unit_tables, detect_splits, harmonise
from src.logic import classify_all, detect_anomalies, grade_data_quality
from src.metrics import build_county_metrics, subregion_gfr, validate_against_tfr
from src.transform import clean_observations, flatten, missing_report

log = logging.getLogger("pipeline")

QUALITY_KEY_VARS = ["births", "population", "women_15_19", "wage_index", "net_migration"]
CENSUS_REBASING_YEARS = [2010, 2020]   # population re-based on census results (NSP 2011, NSP 2021)
VARIABLE_INFO = {  # short_name -> (description, unit, theme)
    "births": ("Live births", "persons", "fertility"),
    "population": ("Population, total", "persons", "population"),
    "wage_index": ("Average gross wage, Poland = 100", "index", "income"),
    "unemployment": ("Registered unemployment rate, December", "%", "labour market"),
    "dwellings_per_1000": ("Dwellings completed per 1000 population", "per 1000", "housing"),
    "net_migration": ("Total net migration per 1000 population", "per 1000", "migration"),
    "urban_share": ("Urbanisation rate (urban population share)", "%", "structure"),
    "nursery_places_per_1000": (
        "Places in nurseries and children's clubs per 1000 children up to 3 "
        "(ids 745255 for 2014-2021 and 1649860 for 2022-2024, stitched)", "per 1000", "childcare"),
}


@contextmanager
def step(name: str):
    """Log how long each pipeline step takes."""
    start = time.perf_counter()
    log.info("▶ %s", name)
    yield
    log.info("✔ %s (%.1fs)", name, time.perf_counter() - start)


def variables_table() -> pd.DataFrame:
    rows = []
    for name, var_id in VARIABLES.items():
        rows.append((var_id, name, *VARIABLE_INFO[name]))
    for name, var_id in WOMEN_AGE_VARIABLES.items():
        rows.append((var_id, name, f"Women aged {name[6:].replace('_', '-')}", "persons", "population"))
    for name, parts in STITCHED_VARIABLES.items():
        rows.append((parts[-1][0], name, *VARIABLE_INFO[name]))
    return pd.DataFrame(rows, columns=["variable_id", "short_name", "description", "unit", "theme"])


def flags_table(client: BDLClient, used_flags: set[int]) -> pd.DataFrame:
    attrs = client.get_all_pages("attributes", {})
    rows = {a["id"]: (a["id"], (a.get("symbol") or "").strip(), (a.get("description") or "").strip())
            for a in attrs}
    for flag in used_flags - set(rows):           # a flag the dictionary doesn't list
        rows[flag] = (flag, "?", "not in the BDL attribute dictionary")
    df = pd.DataFrame(rows.values(), columns=["flag_id", "symbol", "description"])
    df["policy"] = df["flag_id"].map(FLAG_POLICY).fillna("unknown_flag")
    return df


def main(refresh: bool = False) -> None:
    load_dotenv(ROOT / ".env")
    if refresh and RAW_DIR.exists():
        shutil.rmtree(RAW_DIR)
    client = BDLClient(os.getenv("BDL_API_KEY"), RAW_DIR)

    with step("extract (API, cached)"):
        raw = extract_all(client)

    with step("flatten + flag policy"):
        series = [k for k in raw if not k.startswith("units_") and k != "tfr"]
        obs = clean_observations(pd.concat([flatten(raw[k], k) for k in series], ignore_index=True))
        log.info("observations: %d rows, %d units, %d variables",
                 len(obs), obs["unit_id"].nunique(), obs["variable"].nunique())
        report = missing_report(obs)
        log.info("non-ok values by reason: %s", report.groupby("reason")["n"].sum().to_dict())

    with step("units + territorial harmonisation"):
        voivodeships, _subregions, counties_raw = build_unit_tables(raw["units_2"], raw["units_4"], raw["units_5"])
        unit_map = detect_splits(obs, YEARS)
        population = (obs[obs["variable"] == "population"]
                      .rename(columns={"value_clean": "population"})[["unit_id", "year", "population"]])
        obs_h = harmonise(obs, unit_map, population)
        merged = unit_map[unit_map["reason"] != "unchanged"]
        log.info("merged units: %s", merged.to_dict("records"))

    with step("metrics, typology, quality, anomalies"):
        metrics = build_county_metrics(obs_h)
        county_ids = set(unit_map["county_id"])
        counties = (counties_raw[counties_raw["unit_id"].isin(county_ids)]
                    .rename(columns={"unit_id": "county_id"}))
        metrics = metrics[metrics["county_id"].isin(counties["county_id"])]
        typology = classify_all(metrics)
        quality_input = obs_h.rename(columns={"value": "value_clean"})
        mean_births = metrics.groupby("county_id")["births"].mean()
        typology["quality_grade"] = [
            grade_data_quality(quality_input, cid, QUALITY_KEY_VARS, mean_births.get(cid))
            for cid in typology["county_id"]
        ]
        split_years = {int(r.split()[1].rstrip(":")) for r in merged["reason"]}
        anomalies = []
        for cid, part in metrics.groupby("county_id"):
            for year in detect_anomalies(part.set_index("year")["births"], split_years):
                anomalies.append({"county_id": cid, "year": year})
        log.info("typology: %s", typology["type"].value_counts().to_dict())
        log.info("quality grades: %s", typology["quality_grade"].value_counts().to_dict())
        log.info("unexplained births jumps (>30%%): %s", anomalies)
        boundary = []
        for cid, part in metrics.groupby("county_id"):
            for year in detect_anomalies(part.set_index("year")["women_15_49"], split_years | set(CENSUS_REBASING_YEARS),
                                         threshold_pct=TYPOLOGY["boundary_jump_pct"]):
                boundary.append({"county_id": cid, "year": year})
        log.info("possible municipality transfers (women 15-49 jump >10%%): %s", boundary)

    with step("validation against official TFR"):
        tfr = flatten(raw["tfr"], "tfr")
        tfr = clean_observations(tfr)
        official_tfr = tfr.rename(columns={"unit_id": "subregion_id", "value_clean": "tfr"})[
            ["subregion_id", "year", "tfr"]]
        sub = subregion_gfr(metrics, counties)
        validation, rho = validate_against_tfr(sub, official_tfr)
        log.info("Spearman rho (our subregion GFR vs official TFR, %s): %.3f over %d subregions",
                 validation["year"].max() if len(validation) else None, rho, len(validation))

    with step("SQLite"):
        if DB_PATH.exists():
            DB_PATH.unlink()
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        variables = variables_table()
        name_to_id = dict(zip(variables["short_name"], variables["variable_id"]))
        names = obs.drop_duplicates("unit_id").set_index("unit_id")["unit_name"]
        unit_map_db = unit_map.assign(original_name=unit_map["original_unit_id"].map(names))
        observations = pd.DataFrame({
            "original_unit_id": obs["unit_id"],
            "variable_id": obs["variable"].map(name_to_id),
            "year": obs["year"],
            "value": obs["value_clean"],
            "flag_id": obs["flag"],
        })
        conn = connect(DB_PATH)
        create_schema(conn)
        load_tables(conn, {
            "voivodeships": voivodeships,
            "counties": counties[["county_id", "name", "voiv_id", "county_type", "subregion_id", "teryt"]],
            "unit_map": unit_map_db[["original_unit_id", "original_name", "county_id", "reason"]],
            "variables": variables,
            "flags": flags_table(client, set(obs["flag"])),
            "observations": observations,
            "county_metrics": metrics,
            "county_typology": typology,
            "official_tfr": official_tfr.dropna(subset=["tfr"]),
        })
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        report.to_csv(PROCESSED_DIR / "missing_report.csv", index=False)
        pd.DataFrame(anomalies, columns=["county_id", "year"]).to_csv(PROCESSED_DIR / "anomalies.csv", index=False)
        pd.DataFrame(boundary, columns=["county_id", "year"]).to_csv(PROCESSED_DIR / "boundary_candidates.csv",
                                                                     index=False)
        log.info("database: %s (%.1f MB)", DB_PATH, DB_PATH.stat().st_size / 1e6)

    with step("figures"):
        named = (metrics.merge(counties[["county_id", "name", "voiv_id", "county_type"]], on="county_id")
                 .merge(voivodeships.rename(columns={"name": "voivodeship"}), on="voiv_id")
                 .merge(typology[["county_id", "type"]], on="county_id", how="left"))
        totals = metrics.groupby("year")[["births", "women_15_49"]].sum(min_count=1).reset_index()
        totals["gfr"] = totals["births"] / totals["women_15_49"] * 1000
        figs = {
            "01_gfr_distribution": plots.plot_gfr_distribution(metrics),
            "02_gfr_by_voivodeship": plots.plot_gfr_by_voivodeship(named, 2024),
            "03_city_vs_land": plots.plot_city_vs_land(named, 2024),
            "04_national_trend": plots.plot_national_trend(totals, CENSUS_REBASING_YEARS, "census rebasing"),
            "05_voiv_small_multiples": plots.plot_voiv_small_multiples(run_query(conn, "voiv_gfr_by_year")),
            "06_wage_vs_gfr": plots.plot_wage_vs_gfr(named, 2024),
            "07_correlation": plots.plot_correlation_heatmap(metrics, 2024),
            "08_tfr_validation": plots.plot_tfr_validation(validation, rho),
        }
        plots.save_all(figs, FIG_DIR)
        conn.close()
        log.info("national 2024: births=%.0f, GFR=%.2f", *totals.set_index("year").loc[2024, ["births", "gfr"]])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--refresh", action="store_true", help="re-download everything")
    main(parser.parse_args().refresh)
