"""One command that rebuilds everything: API → clean → harmonise → metrics → SQLite → figures.

Usage:
    python scripts/run_pipeline.py            # uses cached API responses where available
    python scripts/run_pipeline.py --refresh  # deletes the cache and downloads everything again

A BDL API key in .env (BDL_API_KEY=...) is optional but avoids the anonymous request limit. See README.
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
from src.areas import adjacency, area_types, rebasing_effect
from src.bdl_client import BDLClient
from src.config import (
    CENSUS_REBASING_YEARS, DB_PATH, FIG_DIR, FLAG_POLICY, GEOJSON_CACHE, GEOJSON_URL, LAST_YEAR, METRO_CORES,
    POLICY_EVENTS, PROCESSED_DIR, RAW_DIR, ROOT, STITCHED_VARIABLES, TYPOLOGY, VARIABLES, WOMEN_AGE_VARIABLES,
    YEARS,
)
from src.db import connect, create_schema, load_metrics_named, load_national, load_tables, run_query
from src.extract import extract_all
from src.geo import load_geojson, values_by_teryt
from src.harmonise import build_unit_tables, detect_splits, harmonise
from src.logic import classify_all, detect_anomalies, grade_data_quality
from src.metrics import association_table, build_county_metrics
from src.standardise import AGE_GROUPS, decompose_from_tables, national_asfr
from src.transform import clean_observations, flatten, missing_report

log = logging.getLogger("pipeline")

QUALITY_KEY_VARS = ["births", "population", "women_15_19", "wage_index", "net_migration"]
DECOMPOSITION_START = 2020             # first year on the 2021-census population base
ASSOCIATION_VARIABLES = ["dwellings_per_1000", "net_migration", "unemployment", "wage_index",
                         "nursery_places_per_100"]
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
        "(ids 745255 for 2014-2021 and 1649860 for 2022-2025, stitched)", "per 1000", "childcare"),
}


@contextmanager
def step(name: str):
    """Log how long each pipeline step takes."""
    start = time.perf_counter()
    log.info("▶ %s", name)
    yield
    log.info("✔ %s (%.1fs)", name, time.perf_counter() - start)


def variables_table() -> pd.DataFrame:
    """The `variables` table: one row per downloaded BDL variable."""
    rows = []
    for name, var_id in VARIABLES.items():
        rows.append((var_id, name, *VARIABLE_INFO[name]))
    for name, var_id in WOMEN_AGE_VARIABLES.items():
        rows.append((var_id, name, f"Women aged {name[6:].replace('_', '-')}", "persons", "population"))
    for name, parts in STITCHED_VARIABLES.items():
        rows.append((parts[-1][0], name, *VARIABLE_INFO[name]))
    return pd.DataFrame(rows, columns=["variable_id", "short_name", "description", "unit", "theme"])


def flags_table(client: BDLClient, used_flags: set[int]) -> pd.DataFrame:
    """The `flags` table: BDL attribute dictionary plus how config.FLAG_POLICY treats each flag."""
    attrs = client.get_all_pages("attributes", {})
    rows = {a["id"]: (a["id"], (a.get("symbol") or "").strip(), (a.get("description") or "").strip())
            for a in attrs}
    for flag in used_flags - set(rows):           # a flag the dictionary doesn't list
        rows[flag] = (flag, "?", "not in the BDL attribute dictionary")
    df = pd.DataFrame(rows.values(), columns=["flag_id", "symbol", "description"])
    df["policy"] = df["flag_id"].map(FLAG_POLICY).fillna("unknown_flag")
    return df


def main(refresh: bool = False) -> None:
    """Run every step; see the module docstring."""
    load_dotenv(ROOT / ".env")
    if refresh and RAW_DIR.exists():
        shutil.rmtree(RAW_DIR)
    client = BDLClient(os.getenv("BDL_API_KEY"), RAW_DIR)

    with step("extract (API, cached)"):
        raw = extract_all(client)

    with step("flatten + flag policy"):
        series = [k for k in raw if not k.startswith("units_") and k not in ("tfr", "tfr_national", "mother_age")]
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
        county_ids = set(unit_map["county_id"])
        counties = (counties_raw[counties_raw["unit_id"].isin(county_ids)]
                    .rename(columns={"unit_id": "county_id"}).reset_index(drop=True))

    with step("age-specific fertility rates (national)"):
        women_age = (obs_h[obs_h["variable"].isin(AGE_GROUPS) & obs_h["county_id"].isin(counties["county_id"])]
                     .rename(columns={"variable": "age_group", "value": "women"}))
        women_national = women_age.pivot_table(index="year", columns="age_group", values="women",
                                               aggfunc="sum").reset_index()
        births_by_age = pd.concat(
            [flatten(rows, label).rename(columns={"variable": "age", "value_clean": "births"})
             for label, rows in raw["mother_age"].items() if rows], ignore_index=True)
        births_by_age = clean_observations(births_by_age.rename(columns={"births": "value"})) \
            .rename(columns={"value_clean": "births"})[["year", "age", "births"]]
        asfr = national_asfr(births_by_age, women_national)
        national_tfr = (5 * asfr.sum(axis=1)).round(3)
        log.info("national TFR from age-specific rates: %s",
                 national_tfr.loc[[2002, 2017, 2024, LAST_YEAR]].to_dict())

    with step("metrics, areas, typology, quality, anomalies"):
        metrics = build_county_metrics(obs_h, asfr)
        metrics = metrics[metrics["county_id"].isin(counties["county_id"])]
        borders = load_geojson(GEOJSON_URL, GEOJSON_CACHE)
        counties["area_type"] = area_types(counties, adjacency(borders), set(METRO_CORES))
        women_series = metrics.set_index(["county_id", "year"])["women_15_49"]
        counties["rebasing_effect"] = [rebasing_effect(women_series.loc[cid], CENSUS_REBASING_YEARS[-1])
                                       for cid in counties["county_id"]]
        log.info("area types: %s", counties["area_type"].value_counts().to_dict())
        log.info("2020 rebasing effect (pp): min %.1f, max %.1f", counties["rebasing_effect"].min(),
                 counties["rebasing_effect"].max())

        typology = classify_all(metrics)
        quality_input = obs_h.rename(columns={"value": "value_clean"})
        mean_births = metrics.groupby("county_id")["births"].mean()
        typology["quality_grade"] = [
            grade_data_quality(quality_input, cid, QUALITY_KEY_VARS, mean_births.get(cid))
            for cid in typology["county_id"]
        ]
        split_years = {int(y) for y in merged["change_year"].dropna()}
        anomalies, boundary = [], []
        for cid, part in metrics.groupby("county_id"):
            by_year = part.set_index("year")
            for year in detect_anomalies(by_year["births"], split_years):
                anomalies.append({"county_id": cid, "year": year})
            for year in detect_anomalies(by_year["women_15_49"], split_years | set(CENSUS_REBASING_YEARS),
                                         threshold_pct=TYPOLOGY["boundary_jump_pct"]):
                boundary.append({"county_id": cid, "year": year})
        log.info("typology: %s", typology["type"].value_counts().to_dict())
        log.info("quality grades: %s", typology["quality_grade"].value_counts().to_dict())
        log.info("unexplained births jumps (>30%%): %s", anomalies)
        log.info("possible municipality transfers (women 15-49 jump >10%%): %s", boundary)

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
        tfr = clean_observations(flatten(raw["tfr"], "tfr"))
        tfr_pl = clean_observations(flatten(raw["tfr_national"], "tfr")).assign(unit_id="PL")
        official_tfr = pd.concat([tfr, tfr_pl]).rename(columns={"unit_id": "subregion_id", "value_clean": "tfr"})[
            ["subregion_id", "year", "tfr"]]
        asfr_long = asfr.reset_index().melt(id_vars="year", var_name="age_group", value_name="asfr")
        conn = connect(DB_PATH)
        try:
            create_schema(conn)
            load_tables(conn, {
                "voivodeships": voivodeships,
                "counties": counties[["county_id", "name", "voiv_id", "county_type", "subregion_id", "teryt",
                                      "area_type", "rebasing_effect"]],
                "unit_map": unit_map_db[["original_unit_id", "original_name", "county_id", "reason",
                                         "change_year"]],
                "variables": variables,
                "flags": flags_table(client, set(obs["flag"])),
                "observations": observations,
                "county_metrics": metrics,
                "county_typology": typology,
                "official_tfr": official_tfr.dropna(subset=["tfr"]),
                "county_women_age": women_age[["county_id", "year", "age_group", "women"]],
                "national_asfr": asfr_long,
            })
        finally:
            conn.close()
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        report.to_csv(PROCESSED_DIR / "missing_report.csv", index=False)
        pd.DataFrame(anomalies, columns=["county_id", "year"]).to_csv(PROCESSED_DIR / "anomalies.csv", index=False)
        pd.DataFrame(boundary, columns=["county_id", "year"]).to_csv(PROCESSED_DIR / "boundary_candidates.csv",
                                                                     index=False)
        log.info("database: %s (%.1f MB)", DB_PATH, DB_PATH.stat().st_size / 1e6)

    with step("validation, decomposition, figures"):
        conn = connect(DB_PATH)
        try:
            validation = run_query(conn, "tfr_validation")
            rho = {y: (part[["gfr", "tfr"]].corr(method="spearman").iloc[0, 1],
                       part[["sfr", "tfr"]].corr(method="spearman").iloc[0, 1])
                   for y, part in validation.groupby("year")}
            for year in (2002, 2010, 2017, 2020, 2024, LAST_YEAR):
                if year in rho:
                    log.info("validation %s: Spearman GFR %.2f | age-standardised %.2f", year, *rho[year])
            latest = validation[validation["year"] == validation["year"].max()]

            births = metrics[["county_id", "year", "births"]]
            groups = counties.set_index("county_id")["area_type"]
            decomposition = decompose_from_tables(women_age, asfr_long, births, groups,
                                                  DECOMPOSITION_START, LAST_YEAR)
            log.info("births decomposition %s-%s:\n%s", DECOMPOSITION_START, LAST_YEAR,
                     decomposition.round(1).to_string(index=False))

            national = load_national(conn)
            named = load_metrics_named(conn)
            final = named[named["year"] == LAST_YEAR]
            young = (women_age[women_age["year"] == LAST_YEAR]
                     .pivot_table(index="county_id", columns="age_group", values="women"))
            final = final.merge(((young["women_25_29"] + young["women_30_34"]) / young.sum(axis=1))
                                .rename("share_25_34"), left_on="county_id", right_index=True)
            associations = association_table(final, ASSOCIATION_VARIABLES, ["urban_share", "share_25_34"])
            associations.index = [plots.LABELS[v].split(" (")[0] for v in associations.index]
            log.info("associations with SFR %s (raw / controlled):\n%s", LAST_YEAR, associations.round(2))
            map_values = values_by_teryt(final[["county_id", "sfr"]].rename(columns={"sfr": "value"}),
                                         unit_map.rename(columns={"original_unit_id": "original_unit_id"}))
            figs = {
                "01_sfr_distribution": plots.plot_distribution(named, (2020, LAST_YEAR)),
                "02_sfr_by_voivodeship": plots.plot_by_voivodeship(named, LAST_YEAR),
                "03_area_types": plots.plot_area_type_trends(run_query(conn, "area_type_trend"),
                                                             list(CENSUS_REBASING_YEARS[-1:]),
                                                             national.set_index("year")["births"]),
                "04_national_trend": plots.plot_national_trend(
                    national.assign(tfr=national["official_tfr"].fillna(national["tfr"])),
                    list(CENSUS_REBASING_YEARS), "census rebasing", POLICY_EVENTS,
                    rate_label="TFR (children per woman, GUS)"),
                "05_voiv_relative_to_poland": plots.plot_voiv_small_multiples(run_query(conn, "voiv_rates_by_year")),
                "06_dwellings_vs_sfr": plots.plot_relationship(named, LAST_YEAR, x="dwellings_per_1000"),
                "07_associations": plots.plot_associations(associations, LAST_YEAR),
                "08_validation": plots.plot_validation(validation),
                "09_births_decomposition": plots.plot_births_decomposition(decomposition, DECOMPOSITION_START,
                                                                           LAST_YEAR),
                "10_sfr_map": plots.plot_county_map(
                    borders, map_values, "Age-standardised fertility (SFR, Poland = 1)",
                    f"Fertility relative to Poland, {LAST_YEAR}: high east of Warsaw, around Poznań, in southern "
                    "Małopolska and Kashubia;\nlow along the western border and in the south-west, the north and "
                    "the far south-east", center=1.0, limits=(0.7, 1.3)),
            }
            plots.save_all(figs, FIG_DIR)
            last = national.set_index("year").loc[LAST_YEAR]
            log.info("national %s: births=%.0f, GFR=%.2f, TFR (own estimate)=%.3f, TFR (GUS)=%.3f", LAST_YEAR,
                     last["births"], last["gfr"], last["tfr"], last["official_tfr"])
        finally:
            conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--refresh", action="store_true", help="re-download everything")
    main(parser.parse_args().refresh)
