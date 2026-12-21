# Where are Polish babies still born?
### Fertility and local conditions across Polish counties (powiaty), 2002–2025

Individual project: *Python and SQL: intro* (WNE UW, winter 2026/27), Samir Ibrahimov.

- **Live dashboard:** https://poland-county-fertility.streamlit.app/
- **Code repository:** https://github.com/samiribrh/poland-county-fertility
- **Dataset (direct link):** GUS Bank Danych Lokalnych, https://bdl.stat.gov.pl/bdl/start. Example of the raw data as the pipeline downloads it (live births in every county, 2024): https://bdl.stat.gov.pl/api/v1/data/by-variable/59?unit-level=5&year=2024&format=json&lang=en&page-size=100

---

## 1. Problem

Poland's total fertility rate fell to **1.08 children per woman in 2025**, among the lowest in Europe (2.1 keeps a population stable). This project asks:

> **Across Poland's 379 counties, where is fertility holding up or collapsing, and which local labour-market, income, housing, childcare and migration conditions are *associated* with it?**

Two audiences need different measures:
- **Planners** of maternity wards, nurseries and schools need the **number of births**.
- **Researchers** asking whether people *want* fewer children need the **fertility level**, independent of how many women of which ages live in a county.

So the project measures both:
- **GFR** (general fertility rate): births per 1000 women aged 15–49. A simple first measure.
- **SFR** (standardised fertility ratio): observed ÷ *expected* births, where expected births = the county's women in each 5-year age group × Poland's age-specific birth rates that year. 1.0 is Poland's level, whatever the age structure.

The change in births is split into three parts: fewer women, older women, and lower fertility.

The analysis is descriptive: every relationship is an *association*, never a causal claim (see [Limitations](#9-limitations)).

## 2. Data

| Source | Link | Used for |
|---|---|---|
| **GUS Bank Danych Lokalnych (BDL)**, Statistics Poland | https://bdl.stat.gov.pl/bdl/start · API docs: https://api.stat.gov.pl/Home/BdlApi?lang=en | all county data, births by age of mother, official TFR |
| County borders (simplified, public domain) | https://github.com/jusuff/PolandGeoJson | dashboard map, neighbouring counties |

Data © GUS (Statistics Poland), Bank Danych Lokalnych, reused with attribution. The BDL variables used (IDs pinned in `src/config.py`) are listed below. All 2025 values are final (normal flag).

| Variable | BDL id | Level | Years |
|---|---|---|---|
| Live births | 59 | county | 2002–2025 |
| Population; women by age 15–19 … 45–49 | 72305; 72299, 47738, 47696, 47695, 47716, 47698, 47727 | county | 2002–2025 |
| Live births by single age of mother (12 and less … 50 and more) | 39 series in 59854–59893 (subject P2167) | Poland | 2002–2025 |
| Average gross wage index (Poland = 100) | 64429 | county | 2002–2025 (2 confidential values) |
| Registered unemployment rate (December) | 461691 | county | 2011–2025 |
| Dwellings completed per 1000 population | 747060 | county | 2002–2025 |
| Net migration per 1000 population | 1365239 | county | 2003–2025 (2015 confidential) |
| Urbanisation rate (%) | 1725015 | county | 2010–2025 |
| Nursery + children's-club places per 1000 children under 3 | 745255 (2014–2021) + 1649860 (2022–2025), **stitched** | county | 2014–2025 |
| Official total fertility rate (validation only) | 59049 | 73 subregions | 2002–2025 |

The submission zip contains no data files. The pipeline downloads everything; the dashboard downloads the published database (see §3).

## 3. How to run it

**Recommended order for running:** install → (optional) API key → `scripts/run_pipeline.py` → `notebooks/eda.ipynb` → `streamlit run app.py`.

Linux / macOS:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                      # optional: put your BDL API key in it (higher request limit)
python scripts/run_pipeline.py            # API → clean → harmonise → metrics → SQLite → figures/ (~3 min first time)
jupyter nbconvert --to notebook --execute --inplace notebooks/eda.ipynb   # or open it in Jupyter / VS Code
streamlit run app.py                      # http://localhost:8501
pytest -q                                 # tests, no network needed
```

Windows (PowerShell or cmd):
```bat
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python scripts\run_pipeline.py
jupyter nbconvert --to notebook --execute --inplace notebooks\eda.ipynb
streamlit run app.py
pytest -q
```

- **API key:** BDL also answers without a key, but with a lower request limit. A free key (https://api.stat.gov.pl/Home/BdlApi) avoids hitting the limit on the first full download. Every response is cached in `data/raw/`, so a rerun makes no new requests.
- **Without running the pipeline:** `streamlit run app.py` and the notebook work on their own. If `data/project.db` is missing, they download the published database from the GitHub repository (and the county borders file).

**Recommended order for reading the code**, following the data:
1. `src/config.py`: every decision (years, variable IDs, flag policy, thresholds)
2. `src/bdl_client.py` → `src/extract.py`: download
3. `src/transform.py`: JSON → typed table, quality flags
4. `src/harmonise.py`: county hierarchy, territorial changes
5. `src/standardise.py` → `src/metrics.py`: GFR, age-standardised fertility, decomposition
6. `src/areas.py` → `src/logic.py`: area types, census effect, county types, quality grade, anomalies
7. `sql/schema.sql` + `src/db.py` + `sql/queries/*.sql`: the database
8. `src/plots.py`, `src/geo.py`: charts and map
9. `scripts/run_pipeline.py`: everything together
10. `notebooks/eda.ipynb`, then `app.py`

## 4. Files

`scripts/` holds the programs you run (entry points); `src/` holds the source modules they use: wrangling, custom logic and SQL setup. Together they correspond to the brief's "Scripts/ or source files".

| File | What it does |
|---|---|
| `app.py` | **Streamlit dashboard.** Sidebar filters (year, period, voivodeship, area type, city/land, county type, measure) and 8 tabs: Overview (key findings), Map, Trends, Why births fell, Relationships, County profile, Data quality, About & definitions |
| `scripts/run_pipeline.py` | One command that rebuilds everything, step by step, with logging; the **load into SQLite** is its step "SQLite" (`create_schema` + `load_tables`) |
| `scripts/00_find_variables.py` | Helper used to search the BDL catalogue and pin variable IDs |
| `scripts/make_zip.py` | Builds the Moodle zip (code only; refuses data files) |
| `src/config.py` | All decisions in one place: years, variable IDs, flag policy, thresholds, regional capitals, policy dates, URLs |
| `src/bdl_client.py` | BDL API client class: API key header, paging, retries with back-off, disk cache. Errors form a small class hierarchy (`BDLError` → `QuotaExceeded`, `RequestFailed`) |
| `src/extract.py` | Downloads every variable (years in chunks), the unit lists and the births by age of mother; stitches split series |
| `src/transform.py` | JSON → tidy table with types; **quality-flag policy** (keep / missing-with-reason / mark); missing-data report |
| `src/harmonise.py` | Unit hierarchy (county → subregion → voivodeship); **detection and merging of territorial changes** |
| `src/standardise.py` | National age-specific fertility rates, expected births, **SFR**, age-standardised TFR; **births decomposition** (women / age structure / fertility) |
| `src/metrics.py` | One row per county and year: GFR, crude birth rate, SFR, explanatory variables |
| `src/areas.py` | Neighbouring counties from the borders file; **area types** (metro core / suburban ring / other city / periphery); **2020 census-rebasing effect** |
| `src/logic.py` | **Business rules:** `Window` (a dataclass for pooled year windows), county types, data-quality grade, anomaly and border-change detection |
| `src/db.py` | SQLite: schema, loading, validated download, named queries, shared views |
| `src/plots.py` | The 9 Seaborn/Matplotlib figures |
| `src/geo.py` | County borders and the two-layer map |
| `sql/schema.sql` | 11 tables with primary/foreign keys and CHECK constraints |
| `sql/queries/*.sql` | 9 named analytical queries (JOINs, CTEs, window functions, aggregations) |
| `notebooks/eda.ipynb` | EDA narrative, §1–§15: raw → clean, data quality, harmonisation, measuring fertility, distributions, categories, area types, births decomposition, trends, relationships, typology & census rebasing, validation, anomalies, findings, limitations |
| `tests/` | pytest suite (no network): flags, API client, harmonisation, standardisation, metrics, areas, rules, SQL, plots, app, zip |
| `requirements.txt` | Python packages (pandas, numpy, matplotlib, seaborn, streamlit, plotly, requests, …) |
| `.env.example` | Template for the optional BDL API key (`BDL_API_KEY=`) |

## 5. Requirement → code map

| Course requirement | Where |
|---|---|
| Real-world dataset + research problem | GUS BDL open portal (§2); question in §1 and the notebook introduction |
| **Data wrangling (pandas/NumPy)**, missing values, types | - **Shown step by step:** notebook §1 (raw → clean) <br>- **Types:** `src/transform.py` (`flatten`: integer years, float values, string IDs with leading zeros) <br>- **Missing values:** `apply_flag_policy` maps 20+ GUS flags → keep / NaN-with-reason; `missing_report` <br>- **Territorial changes:** `src/harmonise.py` (`detect_splits`, `harmonise`: counts summed, a total with a missing part stays missing; rates combined with a population-weighted `np.average`) <br>- **Two GUS series joined:** `src/extract.py::extract_stitched` <br>- **NumPy:** `src/standardise.py` (`expected_births`: `np.sum` over women × rates as NumPy arrays), `np.polyfit` / `np.triu` in `src/plots.py`, notebook §10 least squares with `np.linalg.lstsq` |
| **EDA** | `notebooks/eda.ipynb` §1–§13: coverage, distributions, coefficient of variation, categories, trends, correlations and partial correlations, validation |
| **Custom logic**: modular functions, if/else, loops, business rules | - `src/logic.py` (`classify_county`: ordered if/elif rules; `grade_data_quality`: nested loops; `detect_anomalies`; `Window` dataclass) <br>- `src/transform.py::apply_flag_policy` (if/elif chain) <br>- `src/harmonise.py::detect_splits` / `_find_partner` <br>- `src/areas.py` (`adjacency`, `area_types`) <br>- `src/standardise.py::age_group` |
| **SQL**: load into SQLite, multi-table JOINs, aggregations | - **Load:** `sql/schema.sql` (11 tables, FKs) loaded by `scripts/run_pipeline.py`, step "SQLite" (`src/db.py::create_schema`, `load_tables`) <br>- **Queries in `sql/queries/`:** `top_bottom_counties` (3-table JOIN, `ROW_NUMBER`, `UNION ALL`), `voiv_gfr_by_year` and `city_vs_land_trend` (JOIN + `GROUP BY` + `HAVING` with a correlated subquery: complete years only), `area_type_trend`, `change_ranked` (CTEs + `RANK() OVER (PARTITION BY …)`), `wage_quintiles_gfr` (`NTILE`), `missing_data_report` (3-table JOIN), `typology_by_voiv`, `tfr_validation` (CTE + JOIN) <br>- **National view:** `src/db.py::NATIONAL_SQL` computes the TFR with a scalar subquery on `national_asfr` |
| **5–10 Seaborn/Matplotlib plots** (distributions, categorical, trends) | `src/plots.py`, 9 figures: <br>1. distribution (histogram + KDE) <br>2. by voivodeship (box) <br>3. city vs land (violin) <br>4. national births and TFR (trend, with census and policy markers) <br>5. voivodeship small multiples (trend) <br>6. scatter + fit <br>7. correlation heatmap <br>8. TFR validation <br>9. births decomposition (stacked bars) |
| **Streamlit dashboard**: user filters, dynamic charts | `app.py`: 7 sidebar filters plus per-tab selectors; every chart and table is recomputed from the filtered data; interactive county map |
| Deployment on Streamlit Community Cloud | https://poland-county-fertility.streamlit.app/ |

## 6. Database schema

```mermaid
erDiagram
    voivodeships ||--o{ counties : contains
    counties ||--o{ unit_map : "receives original units"
    unit_map ||--o{ observations : "raw values of"
    variables ||--o{ observations : measures
    flags ||--o{ observations : "quality flag"
    counties ||--o{ county_metrics : "one row per year"
    counties ||--o{ county_women_age : "women by age"
    counties ||--o{ county_typology : classified
```

| Table | Key | Content |
|---|---|---|
| `voivodeships` | voiv_id | 16 voivodeships |
| `counties` | county_id → voivodeships | 379 analysis units: name, city/land, subregion, TERYT, **area type**, **census effect** |
| `unit_map` | original_unit_id → counties | every unit as GUS publishes it → its analysis unit, reason, change year |
| `variables`, `flags` | ids | meaning of each variable and quality flag (with the policy applied) |
| `observations` | (original_unit_id, variable_id, year) → unit_map, variables, flags | every value per original GUS unit with its flag (after the flag policy: `NULL` where confidential) |
| `county_metrics` | (county_id, year) → counties | the cleaned, harmonised panel: births, women, GFR, SFR, age-standardised TFR, explanatory variables |
| `county_women_age` | (county_id, year, age_group) → counties | women by 5-year age group (long format) |
| `county_typology` | (county_id, period) → counties | county type and data-quality grade |
| `national_asfr` | (year, age_group) | national age-specific fertility rates |
| `official_tfr` | (subregion_id, year) | GUS total fertility rate; joined to `counties.subregion_id` (no foreign key: subregions have no own table) |

The stitched nursery series is stored under its current id (1649860).

## 7. Key data decisions

- **Quality flags** (`config.FLAG_POLICY`):
  - Confidential, not-yet-published, "no information due to territorial change" and powiat+city aggregate values become `NaN` with a reason, never 0.
  - Preliminary and method-break values are kept and marked.
  - An unknown flag is treated as missing and logged.
- **Territorial harmonisation:** Wałbrzych was a city county until 2002, part of Powiat wałbrzyski in 2003–2012, and a city county again from 2013. Both city units are merged into the land county for all years, so this change causes no fake ×3 / −⅔ trend break. Municipality transfers are flagged; see Limitations.
- **Rates of groups are never averages of rates:** voivodeship, national, area-type and subregion GFR = total births / total women; SFR = total births / total expected births.
- **Complete years only:** voivodeship, area-type and national totals use only years in which every county has data (`HAVING COUNT(*) = number of counties`).
- **Age standardisation** (indirect): national age-specific rates from GUS births by single age of mother. Validation against the official TFR of the 73 subregions gives a Spearman ρ of **0.96–1.00** in every year for SFR, against 0.99 → 0.80 for the crude GFR.
- **Census rebasing:** in 2020 GUS re-based population on the 2021 census. This changed women 15–49 by **−9% to +14%** beyond trend in single counties (big cities up, emigration areas down). The county types therefore compare **2020–22 with 2023–25** on one population base.
- **County types** (`src/logic.py`):
  - *Faster decline* when pooled SFR fell more than 10 pp more than Poland's.
  - Otherwise wage above/below the **median county** × SFR above/below the median county. With the national wage index of 100, only 29 of 379 counties would count as above average.
  - The wage index is workplace-based.
- **Area types** (`src/areas.py`):
  - The metro cores are the city counties of the 18 regional capitals plus Gdynia and Sopot (Tricity).
  - A suburban ring county is a land county sharing a border with one of them, found from shared boundary points in the borders file.
- **Duplicated names:** 10 county names exist twice (e.g. Powiat bielski in Podlaskie and Śląskie), so counties are identified as "name (voivodeship)".

## 8. Key findings

1. **Births fell 41% in eight years** (402k in 2017 → 238k in 2025); the TFR fell from 1.48 to 1.08.
2. **About half of the fall in births is demography, half is behaviour.** Of the fall:
   - 13% comes from fewer women aged 15–49
   - 32% from their older age structure (the 1980s baby boom leaving its 30s)
   - 54% from lower fertility
3. **Births hold up in the suburban rings of the regional capitals** (−33% vs −44% in the periphery). The rings gain women *and* their age-adjusted fertility rose relative to Poland (SFR 1.08 → 1.12). The periphery's fertility kept pace with Poland; it loses births mainly through fewer and older women.
4. **The rural fertility advantage shrank but did not vanish.** Age-adjusted, land counties went from 42% above cities (2002) to about 7% above (2025). The crude GFR (28.1 vs 28.4) hides this.
5. **Growth goes with births.** New housing (r ≈ +0.43) and in-migration (r ≈ +0.37) are associated with higher age-adjusted fertility, even after controlling for urbanisation and age structure. This is consistent with family-forming couples moving to growing counties. The wage level shows no simple cross-county association, and the nursery association disappears once urbanisation is controlled for.
6. **Measurement matters.** The crude GFR's agreement with the official TFR fell from 0.99 to 0.80; the age-standardised measure stays at about 0.98.

## 9. Limitations

- **Ecological data:** county-level associations do not describe individual behaviour.
- **Confounding and reverse causality:** urbanisation, age structure, migration and housing are intertwined. Nothing here is causal, and the policy dates on the trend charts (500+ 2016/2019, COVID-19, 800+ 2024) are timing markers only.
- **Census rebasing** (2010, 2020) changes denominators by up to ±14% in single counties; changes are compared within one census base where it matters.
- **Border changes:** whole-county splits (Wałbrzych) are harmonised. **Municipality transfers** are flagged, not harmonised: Zielona Góra 2015 (detected: women 15–49 jump >10%), plus smaller ones such as Opole 2017 and repeated Rzeszów annexations.
- **Indirect standardisation** applies national age-specific rates to every county; differences in the timing of births within age groups are not captured.
- **Series breaks:** nursery data is stitched from two GUS series (definition change 2022); unemployment exists from 2011, urbanisation from 2010.
- **Registration:** births are counted by the mother's registered residence, and emigration is under-recorded between censuses.
- **Small numbers:** small counties are noisy year to year (flagged in the Data quality tab: Powiat wschowski 2004, Powiat leski 2024); counties under 300 births a year get quality grade B.
