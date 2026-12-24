# Where are Polish babies still born?
### Fertility and local conditions across Polish counties (powiaty), 2002–2025

Individual project: *Python and SQL: intro* (WNE UW, winter 2026/27), Samir Ibrahimov.

- **Live dashboard:** https://poland-county-fertility.streamlit.app/
- **Code repository:** https://github.com/samiribrh/poland-county-fertility
- **Dataset (direct link):** GUS Bank Danych Lokalnych, https://bdl.stat.gov.pl/bdl/start. Example of the raw data as the pipeline downloads it (live births in every county, 2024): https://bdl.stat.gov.pl/api/v1/data/by-variable/59?unit-level=5&year=2024&format=json&lang=en&page-size=100

---

## 1. Problem

Poland's total fertility rate fell to **1.07 children per woman in 2025** (GUS; our own estimate from age-specific rates: 1.08), among the lowest in Europe (replacement level, which keeps a population stable in the long run without migration, is 2.1). This project asks:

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
| Nursery + children's-club places per 1000 children under 3 (shown per 100) | 745255 (2014–2021) + 1649860 (2022–2025), **stitched** | county | 2014–2025 |
| Official total fertility rate (validation; national value for comparison) | 59049 | 73 subregions + Poland | 2002–2025 |

The submission zip contains no data: the pipeline downloads everything (see §3).

## 3. How to run it

**Requires Python 3.12 or newer.** Order: install → (optional) API key → pipeline → notebook → dashboard.

```bash
python3 -m venv .venv && source .venv/bin/activate     # Windows: py -m venv .venv  then  .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                      # optional: your free BDL API key (higher request limit)
python scripts/run_pipeline.py            # API → clean → harmonise → metrics → SQLite → figures/ (~3 min first time)
jupyter nbconvert --to notebook --execute --inplace notebooks/eda.ipynb   # or open it in Jupyter / VS Code
streamlit run app.py                      # http://localhost:8501
pytest -q                                 # tests, no network needed
ruff check .                              # optional code check (pip install ruff); settings in pyproject.toml
```

- **Without running the pipeline:** the dashboard and the notebook work on their own. If `data/project.db` is missing they download the published database (14.6 MB) from this project's GitHub repository, so the first run needs an internet connection.
- **API limits:** BDL also answers without a key, but with a lower limit. If it refuses requests (HTTP 429), wait a minute and rerun, or add a free key (https://api.stat.gov.pl/Home/BdlApi) to `.env`. Every response is cached in `data/raw/`, so a rerun repeats no request.

**Reading the code**, following the data: `src/config.py` (all decisions) → `bdl_client.py`, `extract.py` (download) → `transform.py` (types, flags) → `harmonise.py` (territorial changes) → `standardise.py`, `metrics.py` (fertility measures) → `areas.py`, `logic.py` (area types, business rules) → `sql/` and `db.py` (database) → `plots.py`, `geo.py` (figures, map) → `scripts/run_pipeline.py` → `notebooks/eda.ipynb` → `app.py` and `dashboard/`.

## 4. Files

`scripts/` holds the programs you run; `src/` the analysis modules they use; `dashboard/` the Streamlit app.

| File | What it does |
|---|---|
| `app.py` | **Streamlit entry point:** page setup, the two sidebar filters (voivodeship, area type) and the seven tabs |
| `dashboard/data.py`, `context.py` | Loading and caching the database; `Context`: the values every tab shares (years, comparison windows, selection, Poland-wide facts), computed once per rerun |
| `dashboard/tabs/*.py` | One module per tab, each with `render(ctx)`: overview (findings, map, rankings), trends, births (why births fell), associations, profile, quality, about |
| `dashboard/helpers.py`, `settings.py` | Pooled rates, labels, rendering helpers; thresholds and definitions |
| `scripts/run_pipeline.py` | One command that rebuilds everything step by step with logging; its step "SQLite" loads the database |
| `scripts/make_zip.py`, `00_find_variables.py` | Builds the Moodle zip (code only); searches the BDL catalogue for variable IDs |
| `src/config.py` | Years, variable IDs, flag policy, thresholds, regional capitals, policy dates, URLs |
| `src/bdl_client.py`, `extract.py` | API client (key header, paging, retries, disk cache, `BDLError` classes); downloads, incl. a series stitched from two GUS ids |
| `src/transform.py` | JSON → typed table; **quality-flag policy**; missing-data report; availability summary |
| `src/harmonise.py` | County hierarchy; **detection and merging of territorial changes** |
| `src/standardise.py` | National age-specific rates, expected births, **SFR**; **births decomposition** |
| `src/metrics.py` | County-year panel (GFR, SFR, explanatory variables); partial correlations |
| `src/areas.py` | Neighbouring counties, **area types**, **census-rebasing effect** |
| `src/logic.py` | **Business rules:** county types, data-quality grade, two-window Poisson test (`change_z`), anomaly and border-change detection, `Window` dataclass |
| `src/db.py`, `sql/` | SQLite schema (11 tables), loading, validated download, 9 named queries |
| `src/plots.py`, `src/geo.py` | The 10 Seaborn/Matplotlib figures; county borders and the interactive map |
| `notebooks/eda.ipynb` | The analysis, §1–§15 (raw data → findings and limitations) |
| `tests/` | pytest suite, no network: every module, the SQL, the figures, the app and the zip |
| `requirements.txt`, `pyproject.toml`, `.env.example` | Packages; project, pytest and ruff settings; template for the optional API key |

## 5. Requirement → code map

| Course requirement | Where |
|---|---|
| Real dataset + research problem | GUS BDL (§2); question in §1 and the notebook introduction |
| **Data wrangling** (pandas/NumPy), missing values, types | Notebook §1–§3; `transform.py` (`flatten`: types; `apply_flag_policy`: 18 flags → keep / NaN with a reason); `harmonise.py` (merging territorial changes); `extract.py::extract_stitched`; NumPy in `standardise.py`, `metrics.py::partial_corr` (`np.linalg.lstsq`), `plots.py` |
| **EDA** | `notebooks/eda.ipynb` §1–§13: availability, distributions and spread, voivodeships, counties, map, area types, decomposition, trends, associations, tests of change, consistency check, anomalies |
| **Custom logic**: modular functions, if/else, loops, business rules | `logic.py` (`classify_county`: ordered if/elif rules; `grade_data_quality`: nested loops; `detect_anomalies`; `relative_jumps`); `transform.py::apply_flag_policy`; `harmonise.py::detect_splits`; `areas.py` |
| **SQL**: SQLite, multi-table JOINs, aggregations | `sql/schema.sql` loaded by `run_pipeline.py`; 9 queries in `sql/queries/` with 3-table JOINs, `GROUP BY` + `HAVING` with correlated subqueries, CTEs, `ROW_NUMBER` / `RANK` / `NTILE`, `UNION ALL` |
| **5–10 Seaborn/Matplotlib plots** | `plots.py`, 10 figures: distribution (histogram + KDE), voivodeships (box plot), area types and national trend (lines), voivodeships over time (small multiples), housing vs fertility (scatter), associations (dot plot), consistency check, births decomposition (stacked bars), county map |
| **Streamlit dashboard** with filters, deployed | `app.py` + `dashboard/`: 2 sidebar filters plus per-tab controls; every headline computed from the data shown; https://poland-county-fertility.streamlit.app/ |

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

| Table | Content |
|---|---|
| `voivodeships`, `counties` | 16 voivodeships; 379 analysis counties with type, subregion, TERYT code, **area type** and **census effect** |
| `unit_map` | every unit as GUS publishes it → its analysis county, with the reason and year of any change |
| `variables`, `flags`, `observations` | every raw value per original unit with its quality flag (`NULL` where confidential) |
| `county_metrics` | the cleaned, harmonised panel: births, women, GFR, SFR, age-standardised TFR, explanatory variables |
| `county_women_age`, `national_asfr` | women by 5-year age group; national age-specific birth rates |
| `county_typology` | county type and data-quality grade |
| `official_tfr` | GUS total fertility rate for the 73 subregions and Poland |

## 7. Key data decisions

- **Missing values:** confidential and not-yet-published values become `NaN` with a reason, never 0; preliminary values are kept and marked; an unknown flag counts as missing and is logged.
- **Territorial change:** Wałbrzych left Powiat wałbrzyski in 2013 (and joined it in 2003); both are merged for all years, so the change causes no fake break.
- **Group rates are never averages of rates:** SFR of a group = its births ÷ its expected births; totals use only years in which every county has data.
- **Age standardisation** (indirect, national rates from births by single age of mother). It ranks the 73 subregions like the official TFR (Spearman ρ 0.96–0.995 every year); the crude GFR drops to 0.75 after the 2020 census.
- **Census rebasing:** in 2020 GUS re-based population on the 2021 census (−9.1% to +13.5% in single counties), so changes are compared from 2020 on.
- **Area types:** metro cores = city counties of the 18 regional capitals plus Gdynia and Sopot; suburban rings = land counties bordering them (from shared borders in the map file).
- **County names** repeat across voivodeships (10 pairs), so counties are labelled "name (voivodeship)".

## 8. Key findings

1. **Fertility fell everywhere.** Age-adjusted, it fell in all 379 counties between 2020–22 and 2023–25 (median −17%, close to Poland's −16%). "Holding up" can only mean falling least.
2. **Births fell 41% since 2017** (402k → 238k; official TFR 1.45 → 1.07). About half of the fall is fewer and older women (46%), half lower fertility at each age (54%).
3. **Where fertility is high and low.** Highest in Mazowieckie (1.10 relative to Poland), Małopolskie and Podlaskie; lowest in Warmińsko-Mazurskie (0.91), Zachodniopomorskie and Świętokrzyskie. The rural east and north lost the lead they had in 2002 (Warmińsko-Mazurskie 1.12 → 0.91).
4. **The suburbs hold up best.** Metro cores and their suburban rings went from 29.5% to 41.1% of Poland's births (2002 → 2025). The rings have the highest fertility of any area type (1.12) and are the only type gaining women aged 15–49; the big cities themselves are below Poland (0.95).
5. **Counties are moving apart.** The spread between counties grew since 2020 (coefficient of variation 0.106 → 0.146), and low-fertility counties fell further. After correcting for testing 379 counties, only one county's change stands out (Rzeszów).
6. **What goes with fertility** (2025, after controlling for urbanisation and age structure): higher with new housing (r = +0.44) and in-migration, lower with unemployment (r = −0.45). No association with wages, and none with **childcare**: nursery places −0.10 raw, +0.05 after controls (nursery supply follows demand, so this says nothing about their effect). The associations are weaker among large counties and partly inflated by registration drift; in 2021, right after the census, they are +0.34 and −0.39.
7. **Measurement matters.** Without age adjustment the crude rate ranks regions wrongly: its rank agreement with the official TFR falls to 0.75, against at least 0.96 for the age-adjusted measure.

The notebook (§5–§14) gives the evidence, robustness checks and caveats for each finding.

## 9. Limitations

- **Associations, not causes:** county-level (ecological) data, with urbanisation, age structure, migration and housing intertwined. Policy dates on the charts (500+, COVID-19, 800+) are timing markers only.
- **Census rebasing:** in 2020 population was re-based on the 2021 census (−9.1% to +13.5% in single counties), so changes are compared from 2020 on.
- **Registration:** births count at the mother's registered residence, and between censuses the registered population drifts from reality (emigrants stay registered, newcomers register late). This distorts big cities, growing counties and emigration areas.
- **Small counties:** 112 counties had fewer than 300 births in 2025; their single-year values are noisy, so rankings and the *faster decline* rule use counties with 300+ births a year.
- **Tempo vs quantum:** period rates mix fewer births with later births; the tempo adjustment in the notebook is a rough upper bound.
- **Standardisation:** national age-specific rates are applied to every county (indirect standardisation).
- **Border changes:** Wałbrzych is harmonised; smaller municipality transfers are only flagged.
- **Ring definition:** suburban rings are land counties *bordering* a metro core, so outer suburbs one step further out count as periphery.
