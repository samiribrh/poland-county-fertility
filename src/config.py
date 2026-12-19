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
VARIABLES: dict[str, int] = {
    "births": 59,          # live births, total (subject P1873), verified 2026-12-18
    "wage_index": 64429,   # avg gross wage, Poland = 100 (subject P2497), verified 2026-12-18
    # filled in Task 3: population, unemployment, nursery places, children 0-2,
    # dwellings per 1000, net migration per 1000, urban share
}

# Women by 5-year age group (subject P2137); filled in Task 3.
WOMEN_AGE_VARIABLES: dict[str, int] = {}

# Official total fertility rate, subregion level only (subject P2346); Task 3.
TFR_VARIABLE: int | None = None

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
# territorial            : list of units changed; handled by harmonisation
FLAG_POLICY: dict[int, str] = {
    1: "keep", 0: "keep", 94: "keep", 98: "keep",
    3: "keep", 7: "keep", 20: "keep", 21: "keep", 97: "keep",
    4: "missing_confidential", 14: "missing_confidential", 91: "missing_confidential",
    50: "missing_not_published",
    9: "keep_preliminary",
    11: "keep_method_break", 13: "keep_method_break", 17: "keep_method_break",
    15: "territorial",
}

# --- Deployment / map --------------------------------------------------------
# Raw GitHub URL of data/project.db; set in Task 13 after the repo exists.
DB_DOWNLOAD_URL: str = ""
# County (powiat) boundaries; chosen in Task 12.
GEOJSON_URL: str = ""

# --- Business-rule thresholds (Task 7) ---------------------------------------
TYPOLOGY: dict[str, float] = {
    "fast_decline_margin_pp": 10.0,   # pp below the national % change
    "wage_ref": 100.0,                # wage index of Poland = 100
    "grade_a_max_missing": 0.05,
    "grade_b_max_missing": 0.20,
    "anomaly_jump_pct": 30.0,
}
