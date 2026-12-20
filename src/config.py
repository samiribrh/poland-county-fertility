"""Project-wide settings: paths, years, BDL variable IDs and rule thresholds.

Everything that is a *decision* (which variables, which years, how each data
flag is treated, typology thresholds) lives here, so the rest of the code
contains logic only and the decisions are easy to find and defend.
"""

from pathlib import Path

# --- Paths -------------------------------------------------------------------
ROOT: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = ROOT / "data"
RAW_DIR: Path = DATA_DIR / "raw"            # cached API responses (gitignored)
PROCESSED_DIR: Path = DATA_DIR / "processed"
DB_PATH: Path = DATA_DIR / "project.db"     # the SQLite database the app reads
FIG_DIR: Path = ROOT / "figures"
SQL_DIR: Path = ROOT / "sql"

# --- Scope -------------------------------------------------------------------
YEARS: list[int] = list(range(2002, 2025))  # 2002..2024 inclusive

# --- GUS BDL API -------------------------------------------------------------
API_BASE: str = "https://bdl.stat.gov.pl/api/v1"
VOIV_LEVEL: int = 2        # voivodeships (województwa)
SUBREGION_LEVEL: int = 4   # subregions (NUTS-3), where the official TFR exists
COUNTY_LEVEL: int = 5      # counties (powiaty)

# short_name -> BDL variable id. Verified IDs carry a comment.
# Coverage = years with county values, checked 2026-12-20 (scripts/00_find_variables.py).
VARIABLES: dict[str, int] = {
    "births": 59,                 # live births, total (P1873); 2002-2024
    "population": 72305,          # population, total (P2137); 2002-2024
    "wage_index": 64429,          # avg gross wage, Poland = 100 (P2497); 2002-2024, 2 confidential
    "unemployment": 461691,       # registered unemployment rate, December (P3559); 2011-2024 only
    "dwellings_per_1000": 747060, # dwellings completed per 1000 pop. (P3820); 2002-2024
                                  #   (old id 148156 ends 2017; identical in overlap, max diff 0.05)
    "net_migration": 1365239,     # total net migration per 1000 (P1350); 2003-2024, 2015 confidential
    "urban_share": 1725015,       # urbanisation rate, % (P2425); 2010-2024, rural counties = 0
}

# A series published under different IDs over time: (id, first_year, last_year).
STITCHED_VARIABLES: dict[str, list[tuple[int, int, int]]] = {
    # places in nurseries (+wards) and children's clubs per 1000 children up to age 3 (P3227)
    "nursery_places_per_1000": [(745255, 2014, 2021), (1649860, 2022, 2024)],
}
NURSERY_SERIES_BREAK: int = 2022   # "nursery wards" leave the definition from 2022

# Women by 5-year age group (subject P2137, sex = females); 2002-2024.
WOMEN_AGE_VARIABLES: dict[str, int] = {
    "women_15_19": 72299, "women_20_24": 47738, "women_25_29": 47696, "women_30_34": 47695,
    "women_35_39": 47716, "women_40_44": 47698, "women_45_49": 47727,
}

# Official total fertility rate ("fertility", P2346), subregion level only; used 2002-2024.
TFR_VARIABLE: int | None = 59049

# Variables that are counts of people/events: when two units are merged
# (territorial harmonisation) these are SUMMED. Everything else (rates,
# indices) is combined with a population-weighted mean.
COUNT_VARIABLES: set[str] = {
    "births", "population", "children_0_2", "nursery_places",
    "women_15_19", "women_20_24", "women_25_29", "women_30_34",
    "women_35_39", "women_40_44", "women_45_49",
}

# --- Data flags (BDL "attrId") -> how we treat the value ----------------------
# keep                   : normal value
# missing_confidential   : confidential / not available  -> NaN
# missing_not_published  : not published yet             -> NaN
# keep_preliminary       : keep, but mark as preliminary estimate
# keep_method_break      : keep, but mark a methodological change
# missing_territorial    : "-" no information due to a change of units      -> NaN
# missing_aggregate      : value covers powiat + city together (double count) -> NaN
FLAG_POLICY: dict[int, str] = {
    1: "keep", 0: "keep", 94: "keep", 98: "keep",
    3: "keep", 7: "keep", 20: "keep", 21: "keep",
    4: "missing_confidential", 14: "missing_confidential", 91: "missing_confidential",
    50: "missing_not_published",
    9: "keep_preliminary",
    11: "keep_method_break", 13: "keep_method_break", 17: "keep_method_break",
    15: "missing_territorial",          # "-": no information because units changed
    97: "missing_aggregate",            # powiat incl. its city: would double count after merging
}

# --- Deployment / map --------------------------------------------------------
# Raw GitHub URL of data/project.db (the app downloads it if the local file is missing).
DB_DOWNLOAD_URL: str = "https://raw.githubusercontent.com/samiribrh/poland-county-fertility/main/data/project.db"
# County (powiat) boundaries, simplified, public domain (github.com/jusuff/PolandGeoJson),
# derived from official PRG administrative borders; properties.terc = 4-digit TERYT code.
GEOJSON_URL: str = "https://raw.githubusercontent.com/jusuff/PolandGeoJson/main/data/poland.counties.json"
GEOJSON_CACHE: Path = DATA_DIR / "cache" / "poland.counties.json"

# --- Business-rule thresholds ------------------------------------------------
TYPOLOGY: dict[str, float] = {
    "fast_decline_margin_pp": 10.0,   # pp below the national % change
    "grade_a_max_missing": 0.05,
    "grade_b_max_missing": 0.20,
    "anomaly_jump_pct": 30.0,          # births jump: possible unnoticed border change / noise
    "boundary_jump_pct": 10.0,         # women 15-49 jump: possible municipality transfer
    "small_county_births": 300.0,      # fewer births a year on average -> grade at most B
}
