# Where are Polish babies still born?
### Fertility and local conditions across Polish counties (powiaty), 2002–2024

Individual project: *Python and SQL: intro* (WNE UW, winter 2026/27).

**Live dashboard:** https://poland-county-fertility.streamlit.app/

---

## 1. Problem

Poland's fertility is among the lowest in the world. This project asks:

> **Across Poland's ~380 counties, where is fertility holding up or collapsing, and which local labour-market, income, housing, childcare and migration conditions are *associated* with it?**

The headline metric is the **general fertility rate (GFR)** = live births per 1000 women aged 15–49. Unlike the crude birth rate (per 1000 people), it does not penalise counties for having an old population. The analysis is descriptive: every relationship is an *association*, never a causal claim (see [Limitations](#8-limitations)).

## 2. Data

| Source | Link | Used for |
|---|---|---|
| **GUS Bank Danych Lokalnych (BDL)**, Statistics Poland | https://bdl.stat.gov.pl/bdl/start · API: https://api.stat.gov.pl/Home/BdlApi?lang=en | all county data, official TFR |
| County borders (simplified, public domain) | https://github.com/jusuff/PolandGeoJson | dashboard map |

Data © GUS (Statistics Poland), Bank Danych Lokalnych, reused with attribution. The API variables used (IDs pinned in `src/config.py`):

| Variable | BDL id | County coverage |
|---|---|---|
| Live births | 59 | 2002–2024 |
| Population; women by age 15–19 … 45–49 | 72305; 72299, 47738, 47696, 47695, 47716, 47698, 47727 | 2002–2024 |
| Average gross wage index (Poland = 100) | 64429 | 2002–2024 (2 confidential values) |
| Registered unemployment rate (December) | 461691 | 2011–2024 |
| Dwellings completed per 1000 population | 747060 | 2002–2024 |
| Net migration per 1000 population | 1365239 | 2003–2024 (2015 confidential) |
| Urbanisation rate (%) | 1725015 | 2010–2024 |
| Nursery + children's-club places per 1000 children under 3 | 745255 (2014–2021) + 1649860 (2022–2024), **stitched** | 2014–2024 |
| Official total fertility rate (subregions, validation only) | 59049 | 2002–2024 |

No data files are included in the submission zip. The pipeline downloads everything; the dashboard downloads the published database (see §4).

## 3. Execution order

```bash
# 0. install (Python 3.11+)
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 1. API key: register (free) at https://api.stat.gov.pl/Home/BdlApi, then
cp .env.example .env          # and put your key in it: BDL_API_KEY=...

# 2. full pipeline: API → clean → harmonise → metrics → SQLite → figures  (~2 min; responses are cached)
python scripts/run_pipeline.py

# 3. exploratory analysis
jupyter nbconvert --to notebook --execute notebooks/eda.ipynb   # or open it in Jupyter / VS Code

# 4. dashboard
streamlit run app.py

# tests (no network)
pytest -q
```

**Without an API key:** `streamlit run app.py` works on its own. If `data/project.db` is missing, the app downloads the published database from the project's GitHub repository.

## 4. Files

| File | What it does |
|---|---|
| `app.py` | **Streamlit presentation layer.** Sidebar filters (year, period, voivodeship, county type, typology, metric) and 7 tabs: Overview, Map, Trends, Relationships, County profile, Data quality, About & limitations |
| `scripts/run_pipeline.py` | One command that rebuilds everything, step by step, with logging |
| `scripts/00_find_variables.py` | Helper used to search the BDL catalogue and pin variable IDs |
| `scripts/make_zip.py` | Builds the Moodle zip (code only; refuses data files) |
| `src/config.py` | All decisions in one place: years, variable IDs, flag policy, thresholds, URLs |
| `src/bdl_client.py` | BDL API client: API key header, paging, retries with back-off, disk cache, quota error |
| `src/extract.py` | Downloads every variable (years in chunks) and the unit lists; stitches split series |
| `src/transform.py` | JSON → tidy table; **quality-flag policy** (keep / missing-with-reason / mark); missing-data report |
| `src/harmonise.py` | Unit hierarchy (county → subregion → voivodeship); **detection and merging of territorial changes** |
| `src/metrics.py` | GFR, crude birth rate, nursery places, change 2014→2024, subregion GFR, validation vs official TFR |
| `src/logic.py` | **Business rules:** county typology (pooled 3-year windows), data-quality grade A/B/C, anomaly and border-change detection |
| `src/db.py` | SQLite: schema, loading, named queries, the views used by notebook and app |
| `src/plots.py` | The 8 Seaborn/Matplotlib figures |
| `src/geo.py` | County borders for the map, joined by TERYT code |
| `sql/schema.sql` | 9 tables with primary/foreign keys and CHECK constraints |
| `sql/queries/*.sql` | 8 named analytical queries (JOINs, CTEs, window functions, aggregations) |
| `notebooks/eda.ipynb` | EDA narrative: data quality, harmonisation, distributions, categories, trends, relationships, typology, validation, findings, limitations |
| `tests/` | pytest suite (no network): flags, harmonisation, metrics, rules, SQL, plots, app, zip |

## 5. Requirement → code map

| Course requirement | Where |
|---|---|
| Real-world dataset + research problem | GUS BDL open portal (§2); question in §1 and `notebooks/eda.ipynb` |
| **Data wrangling** (pandas/NumPy), missing values, types | `src/transform.py` (`flatten`: types, leading-zero IDs; `apply_flag_policy`: 20+ GUS flags → keep / NaN-with-reason; `missing_report`); `src/harmonise.py` (`detect_splits`, `harmonise`: sums counts, population-weighted rates); `src/extract.py::extract_stitched` (two GUS series joined); `src/metrics.py` (`sum(min_count=…)` so missing ≠ 0) |
| **EDA** | `notebooks/eda.ipynb` §1–§10 (coverage, distributions, categories, trends, correlations) |
| **Custom logic**: modular functions, if/else, loops, business rules | `src/logic.py` (`classify_county`: ordered if/elif rules; `grade_data_quality`: nested loops; `detect_anomalies`); `src/transform.py::apply_flag_policy` (if/elif chain); `src/harmonise.py::_find_partner` |
| **SQL**: SQLite, multi-table JOINs, aggregations | `sql/schema.sql` (9 tables, FKs); `sql/queries/`: `top_bottom_counties` (3-table JOIN, `ROW_NUMBER`, `UNION ALL`), `voiv_gfr_by_year` (JOIN + `GROUP BY` + `HAVING` with a correlated subquery: complete years only), `city_vs_land_trend` (same), `change_2014_2024_ranked` (3 CTEs + `RANK() OVER (PARTITION BY …)`), `wage_quintiles_gfr` (`NTILE`), `missing_data_report` (3-table JOIN + aggregation), `typology_by_voiv`, `tfr_validation` (CTE + JOIN); executed from Python by `src/db.py::run_query` |
| **5–10 Seaborn/Matplotlib plots** (distributions, categorical, trends) | `src/plots.py`, 8 figures: distribution (histogram+KDE), by voivodeship (box), city vs land (violin), national trend, voivodeship small multiples, wage vs GFR (scatter + fit), correlation heatmap, TFR validation |
| **Streamlit dashboard**: user filters, dynamic charts | `app.py` (5 sidebar filters + per-tab selectors; every chart and table recomputed from the filtered data; interactive county map) |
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
    counties ||--o{ county_typology : classified
    official_tfr }o--|| counties : "by subregion_id"

    voivodeships { TEXT voiv_id PK  TEXT name }
    counties { TEXT county_id PK  TEXT name  TEXT voiv_id FK  TEXT county_type  TEXT subregion_id  TEXT teryt }
    unit_map { TEXT original_unit_id PK  TEXT original_name  TEXT county_id FK  TEXT reason }
    variables { INTEGER variable_id PK  TEXT short_name  TEXT description  TEXT unit  TEXT theme }
    flags { INTEGER flag_id PK  TEXT symbol  TEXT description  TEXT policy }
    observations { TEXT original_unit_id FK  INTEGER variable_id FK  INTEGER year  REAL value  INTEGER flag_id FK }
    county_metrics { TEXT county_id FK  INTEGER year  REAL births  REAL women_15_49  REAL gfr  REAL wage_index  REAL unemployment  REAL nursery_places_per_100  REAL dwellings_per_1000  REAL net_migration  REAL urban_share }
    county_typology { TEXT county_id FK  TEXT period  TEXT type  TEXT quality_grade }
    official_tfr { TEXT subregion_id  INTEGER year  REAL tfr }
```

`observations` keeps every value per **original** GUS unit with its quality flag (the value after the flag policy, i.e. `NULL` where GUS marks it confidential). The stitched nursery series is stored under its current id (1649860). `county_metrics` holds the cleaned, harmonised analysis panel.

## 7. Key data decisions

- **Quality flags** (`config.FLAG_POLICY`): confidential, not-yet-published, "no information due to territorial change" and powiat+city aggregate values become `NaN` with a reason, never 0; preliminary and method-break values are kept and marked; an unknown flag is treated as missing and logged. When merging units, a total with any missing part is missing.
- **Territorial harmonisation:** Wałbrzych was a city county until 2002, part of Powiat wałbrzyski in 2003–2012, and a city county again from 2013. Both city units are merged into the land county for all years, so this change causes no fake ×3 / −⅔ trend break (smaller municipality transfers: see Limitations). Detection is automatic (`detect_splits`). Counts are summed; rates and indices use a population-weighted mean.
- **Rates of groups are never averages of rates:** voivodeship, national and subregion GFR = total births / total women.
- **Validation:** our GFR aggregated to the 73 subregions vs the official GUS TFR gives Spearman ρ = 0.79 (2024).
- **Typology thresholds are relative to the median county.** With the national wage index of 100, only 28 of 379 counties count as above average, because a few big cities pull the average up. GFR is **pooled over 3-year windows** (2013–15 vs 2022–24), so a small county is not typed by one noisy year.
- **Complete years only:** voivodeship and national totals (`HAVING COUNT(*) = number of counties`) use only years in which every county has data, so a partly published year cannot look like a drop.
- **Duplicated names:** 10 county names exist twice (e.g. Powiat bielski in Podlaskie and Śląskie), so the app identifies counties as "name (voivodeship)".

## 8. Key findings

1. National GFR fell from **44.3 (2017) to 29.5 (2024)**, −33%; births from ~402k to ~252k.
2. The **rural fertility advantage disappeared**: land counties 39.0 vs cities 28.5 in 2002, parity (29.6 vs 29.3) in 2024.
3. **Convergence, then divergence:** relative differences between counties narrowed in 2002–2014 (coefficient of variation 0.165 → 0.104) and widened again by 2024 (0.152).
4. **No simple cross-county wage association** with GFR in 2024 (r ≈ −0.02). This is not evidence that income is irrelevant for individuals.
5. Counties with **more new housing** (r ≈ +0.30; +0.35 controlling for urbanisation) and **net in-migration** (r ≈ +0.21) have higher GFR. These are typically growing suburban counties, partly an age-structure effect.

## 9. Limitations

- **Ecological data:** county-level associations do not describe individual behaviour.
- **Confounding:** urbanisation, age structure and migration are intertwined. Nursery availability is correlated with GFR at r ≈ −0.18, but ≈ 0 once urbanisation is controlled for. Nothing here is causal.
- **GFR** does not adjust for the age structure within 15–49. Rank agreement with the official TFR is high but not perfect (big-city subregions differ most).
- **Series breaks:** nursery data stitched from two GUS series (definition change 2022); unemployment exists from 2011, urbanisation from 2010. Population (the GFR denominator) is **re-based on census results in 2010 and 2020**; long comparisons cross at least one rebasing (marked on the trend plot).
- **Border changes:** whole-county splits (Wałbrzych) are harmonised. **Municipality transfers** are flagged, not harmonised: Zielona Góra 2015 (detected: women 15–49 jump >10%), plus smaller ones such as Opole 2017 and repeated Rzeszów annexations.
- **Registration:** births are counted by the mother's registered residence, and emigration is under-recorded.
- **Small numbers:** small counties are noisy year to year (flagged in the Data quality tab: Powiat wschowski 2004, Powiat leski 2024); counties under 300 births a year get quality grade B.
- **Time window:** 2002–2024; the period is one setting (`YEARS` in `src/config.py`).

## 10. Running the dashboard

```bash
streamlit run app.py        # opens http://localhost:8501
```
Deployed version: https://poland-county-fertility.streamlit.app/ (Streamlit Community Cloud, built from https://github.com/samiribrh/poland-county-fertility). It reads only `data/project.db` and makes no API calls.
