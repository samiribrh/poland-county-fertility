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
YEARS: list[int] = list(range(2002, 2026))  # 2002..2025 inclusive
LAST_YEAR: int = YEARS[-1]
BASE_YEAR: int = 2014                        # reference year for "change since" figures

# Population figures were re-based on census results (NSP 2011, NSP 2021).
CENSUS_REBASING_YEARS: tuple[int, ...] = (2010, 2020)

# Policy and shock timing markers for trend charts (descriptive only, no causal claim).
POLICY_EVENTS: dict[int, str] = {
    2016: "500+ (2nd child+)",
    2019: "500+ every child",
    2020: "COVID-19",
    2024: "800+",
}

# City counties of the regional capitals (TERYT). Their neighbouring land counties
# form the "suburban ring" (src/areas.py). Tricity = Gdańsk, Gdynia, Sopot.
METRO_CORES: dict[str, str] = {
    "1465": "Warszawa", "1261": "Kraków", "1061": "Łódź", "0264": "Wrocław", "3064": "Poznań",
    "2261": "Gdańsk", "2262": "Gdynia", "2264": "Sopot", "3262": "Szczecin", "0461": "Bydgoszcz",
    "0463": "Toruń", "0663": "Lublin", "2469": "Katowice", "2061": "Białystok", "1863": "Rzeszów",
    "2661": "Kielce", "2862": "Olsztyn", "1661": "Opole", "0861": "Gorzów Wielkopolski",
    "0862": "Zielona Góra",
}

# --- GUS BDL API -------------------------------------------------------------
API_BASE: str = "https://bdl.stat.gov.pl/api/v1"
VOIV_LEVEL: int = 2        # voivodeships (województwa)
SUBREGION_LEVEL: int = 4   # subregions (NUTS-3), where the official TFR exists
COUNTY_LEVEL: int = 5      # counties (powiaty)

# short_name -> BDL variable id. Verified IDs carry a comment.
# Coverage = years with county values, checked 2026-12-20 (scripts/00_find_variables.py).
VARIABLES: dict[str, int] = {
    "births": 59,                 # live births, total (P1873); 2002-2025
    "population": 72305,          # population, total (P2137); 2002-2025
    "wage_index": 64429,          # avg gross wage, Poland = 100 (P2497); 2002-2025, 2 confidential
    "unemployment": 461691,       # registered unemployment rate, December (P3559); 2011-2025 only
    "dwellings_per_1000": 747060, # dwellings completed per 1000 pop. (P3820); 2002-2025
                                  #   (old id 148156 ends 2017; identical in overlap, max diff 0.05)
    "net_migration": 1365239,     # total net migration per 1000 (P1350); 2003-2025, 2015 confidential
    "urban_share": 1725015,       # urbanisation rate, % (P2425); 2010-2025, rural counties = 0
}

# A series published under different IDs over time: (id, first_year, last_year).
STITCHED_VARIABLES: dict[str, list[tuple[int, int, int]]] = {
    # places in nurseries (+wards) and children's clubs per 1000 children up to age 3 (P3227)
    "nursery_places_per_1000": [(745255, 2014, 2021), (1649860, 2022, 2025)],
}

# Women by 5-year age group (subject P2137, sex = females); 2002-2025.
WOMEN_AGE_VARIABLES: dict[str, int] = {
    "women_15_19": 72299, "women_20_24": 47738, "women_25_29": 47696, "women_30_34": 47695,
    "women_35_39": 47716, "women_40_44": 47698, "women_45_49": 47727,
}

# Live births by single age of mother (P2167), NATIONAL level (used for age-specific
# fertility rates and age standardisation, see src/standardise.py); 2002-2025.
NATIONAL_LEVEL: int = 0
MOTHER_AGE_VARIABLES: dict[str, int] = {
    "12 and less": 59888,
    "13": 59862,
    "14": 59882,
    "15": 59879,
    "16": 59869,
    "17": 59865,
    "18": 59861,
    "19": 59856,
    "20": 59883,
    "21": 59872,
    "22": 59858,
    "23": 59875,
    "24": 59855,
    "25": 59864,
    "26": 59863,
    "27": 59870,
    "28": 59887,
    "29": 59884,
    "30": 59893,
    "31": 59889,
    "32": 59866,
    "33": 59859,
    "34": 59876,
    "35": 59890,
    "36": 59892,
    "37": 59871,
    "38": 59873,
    "39": 59860,
    "40": 59886,
    "41": 59880,
    "42": 59891,
    "43": 59867,
    "44": 59881,
    "45": 59885,
    "46": 59878,
    "47": 59857,
    "48": 59877,
    "49": 59874,
    "50 and more": 59854,
}

# Official total fertility rate ("fertility", P2346): 73 subregions (validation) and Poland; 2002-2025.
TFR_VARIABLE: int | None = 59049

# Variables that are counts of people/events: when two units are merged
# (territorial harmonisation) these are SUMMED. Everything else (rates,
# indices) is combined with a population-weighted mean.
COUNT_VARIABLES: set[str] = {
    "births", "population",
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


# --- County map (figure 10 and the notebook use the same title and labels) ---------------
# The spatial pattern was read off the 2025 map; the code cannot describe geography itself.
SFR_MAP_TITLE: str = (f"Fertility relative to Poland, {LAST_YEAR}: high east of Warsaw, around Poznań, in southern "
                      "Małopolska and Kashubia;\nlow along the western border and in the Sudetes, the north and the "
                      "far south-east")
MAP_PLACE_LABELS: dict[str, str] = {"1465": "Warszawa", "1261": "Kraków", "3064": "Poznań", "2261": "Gdańsk",
                                    "0264": "Wrocław", "2061": "Białystok", "3262": "Szczecin", "0663": "Lublin",
                                    "1863": "Rzeszów", "2862": "Olsztyn"}
