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
| `app.py` | **Streamlit dashboard.** The sidebar chooses counties (voivodeship, area type; city/land follows from the area type); a year or measure is chosen inside the tab that uses it. 7 tabs: Overview (key findings for Poland, county map with level or change 2020–22 → 2023–25, highest/lowest counties), Trends, Why births fell, What goes with fertility, County profile, Data quality, About & definitions |
| `scripts/run_pipeline.py` | One command that rebuilds everything, step by step, with logging; the **load into SQLite** is its step "SQLite" (`create_schema` + `load_tables`) |
| `scripts/00_find_variables.py` | Helper used to search the BDL catalogue and pin variable IDs |
| `scripts/make_zip.py` | Builds the Moodle zip (code only; refuses data files) |
| `src/config.py` | All decisions in one place: years, variable IDs, flag policy, thresholds, regional capitals, policy dates, URLs |
| `src/bdl_client.py` | BDL API client class: API key header, paging, retries with back-off, disk cache. Errors form a small class hierarchy (`BDLError` → `QuotaExceeded`, `RequestFailed`) |
| `src/extract.py` | Downloads every variable (years in chunks), the unit lists and the births by age of mother; stitches split series |
| `src/transform.py` | JSON → tidy table with types; **quality-flag policy** (keep / missing-with-reason / mark); missing-data report; data availability summary |
| `src/harmonise.py` | Unit hierarchy (county → subregion → voivodeship); **detection and merging of territorial changes** |
| `src/standardise.py` | National age-specific fertility rates, expected births, **SFR**, age-standardised TFR; **births decomposition** (women / age structure / fertility) |
| `src/metrics.py` | One row per county and year (GFR, crude birth rate, SFR, explanatory variables); partial correlations (`partial_corr`, `association_table`) |
| `src/areas.py` | Neighbouring counties from the borders file; **area types** (metro core / suburban ring / other city / periphery); **2020 census-rebasing effect** |
| `src/logic.py` | **Business rules:** `Window` (a dataclass for pooled year windows), county types, a two-window Poisson test of unusual changes (`change_z`), data-quality grade, anomaly and border-change detection |
| `src/db.py` | SQLite: schema, loading, validated download, named queries, shared views |
| `src/plots.py` | The 10 Seaborn/Matplotlib figures, each with its message in the title |
| `src/geo.py` | County borders and the two-layer map |
| `sql/schema.sql` | 11 tables with primary/foreign keys and CHECK constraints |
| `sql/queries/*.sql` | 9 named analytical queries (JOINs, CTEs, window functions, aggregations) |
| `notebooks/eda.ipynb` | EDA narrative, §1–§15: raw → clean, data quality, harmonisation, measuring fertility (GFR vs age-standardised), distribution, where (voivodeships, counties, map, city vs land), metropolitan concentration, births decomposition, trends, what goes with fertility (partial correlations, test on change), unusual declines and census rebasing, consistency check, anomalies, findings, limitations |
| `tests/` | pytest suite (no network): flags, API client, harmonisation, standardisation, metrics, areas, rules, SQL, plots, app, zip |
| `requirements.txt` | Python packages (pandas, numpy, matplotlib, seaborn, streamlit, plotly, requests, …) |
| `.env.example` | Template for the optional BDL API key (`BDL_API_KEY=`) |

## 5. Requirement → code map

| Course requirement | Where |
|---|---|
| Real-world dataset + research problem | GUS BDL open portal (§2); question in §1 and the notebook introduction |
| **Data wrangling (pandas/NumPy)**, missing values, types | - **Shown step by step:** notebook §1 (raw → clean) <br>- **Types:** `src/transform.py` (`flatten`: integer years, float values, string IDs with leading zeros) <br>- **Missing values:** `apply_flag_policy` maps 18 GUS flags → keep / NaN-with-reason; `missing_report` <br>- **Territorial changes:** `src/harmonise.py` (`detect_splits`, `harmonise`: counts summed, a total with a missing part stays missing; rates combined with a population-weighted `np.average`) <br>- **Two GUS series joined:** `src/extract.py::extract_stitched` <br>- **NumPy:** `src/standardise.py` (`expected_births`: `np.sum` over women × rates as NumPy arrays), `np.polyfit` and `np.histogram_bin_edges` in `src/plots.py`, partial correlations by least squares (`np.linalg.lstsq` in `src/metrics.py::partial_corr`, used in notebook §10) |
| **EDA** | `notebooks/eda.ipynb` §1–§13 (then §14 findings, §15 limitations): availability and gaps, distributions and coefficient of variation (with a small-number noise check), voivodeships and counties, area types, decomposition, trends, correlations, partial correlations and a test on change, Poisson test of unusual declines, consistency check |
| **Custom logic**: modular functions, if/else, loops, business rules | - `src/logic.py` (`classify_county`: ordered if/elif rules; `grade_data_quality`: nested loops; `detect_anomalies`; `Window` dataclass) <br>- `src/transform.py::apply_flag_policy` (if/elif chain) <br>- `src/harmonise.py::detect_splits` / `_find_partner` <br>- `src/areas.py` (`adjacency`, `area_types`) <br>- `src/standardise.py::age_group` |
| **SQL**: load into SQLite, multi-table JOINs, aggregations | - **Load:** `sql/schema.sql` (11 tables, FKs) loaded by `scripts/run_pipeline.py`, step "SQLite" (`src/db.py::create_schema`, `load_tables`) <br>- **Queries in `sql/queries/`:** `top_bottom_counties` (3-table JOIN, `ROW_NUMBER`, `UNION ALL`), `voiv_rates_by_year` and `city_vs_land_trend` (JOIN + `GROUP BY` + `HAVING` with a correlated subquery: complete years only; pooled SFR), `area_type_trend`, `change_ranked` (pooled 3-year windows with CTEs + `CASE`, `RANK() OVER (PARTITION BY …)`), `wage_quintiles` (`NTILE`; pooled SFR per wage fifth), `missing_data_report` (3-table JOIN), `typology_by_area` (3-table JOIN), `tfr_validation` (CTE + JOIN) <br>- **National view:** `src/db.py::NATIONAL_SQL` computes the TFR with a scalar subquery on `national_asfr` |
| **5–10 Seaborn/Matplotlib plots** (distributions, categorical, trends) | `src/plots.py`, 10 figures (saved to `figures/` by the pipeline, shown in the notebook), each stating its message in the title: <br>1. distribution of county SFR, 2020 vs 2025, and its coefficient of variation every year (histogram + KDE, line) <br>2. SFR by voivodeship (box plot of counties + the voivodeship as a whole, extremes named) <br>3. area types: share of Poland's births and SFR over time (trend) <br>4. national births and TFR (trend, with census and policy markers) <br>5. voivodeship SFR relative to Poland (small multiples) <br>6. new dwellings vs SFR by area type (scatter + fit) <br>7. associations with SFR, raw vs controlled (dot plot) <br>8. consistency check with the official TFR (scatter + rank agreement over time) <br>9. why births changed (stacked bars in percentage points) <br>10. county map of SFR |
| **Streamlit dashboard**: user filters, dynamic charts | `app.py`: 2 sidebar filters (which counties: voivodeship, area type) plus per-tab selectors (map view and year, decomposition period, year and variable for associations, county); every chart, table and headline is computed from the data it shows, and national figures are labelled as such; interactive county map with voivodeship borders |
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
| `official_tfr` | (subregion_id, year) | GUS total fertility rate for the 73 subregions (joined to `counties.subregion_id`; no foreign key, subregions have no own table) and for Poland (`subregion_id = 'PL'`) |

The stitched nursery series is stored under its current id (1649860).

## 7. Key data decisions

- **Quality flags** (`config.FLAG_POLICY`):
  - Confidential, not-yet-published, "no information due to territorial change" and powiat+city aggregate values become `NaN` with a reason, never 0.
  - Preliminary and method-break values are kept and marked.
  - An unknown flag is treated as missing and logged.
- **Territorial harmonisation:** Wałbrzych was a city county until 2002, part of Powiat wałbrzyski in 2003–2012, and a city county again from 2013. Both city units are merged into the land county for all years, so this change causes no fake ×3 / −⅔ trend break. Municipality transfers are flagged; see Limitations.
- **Rates of groups are never averages of rates:** voivodeship, national, area-type and subregion GFR = total births / total women; SFR = total births / total expected births.
- **Complete years only:** voivodeship, area-type and national totals use only years in which every county has data (`HAVING COUNT(*) = number of counties`).
- **Age standardisation** (indirect): national age-specific rates from GUS births by single age of mother. A consistency check against the official TFR of the 73 subregions (same GUS data, so not independent validation) gives a Spearman ρ of **0.96–0.995** in every year for SFR; the crude GFR drops in one step at the 2020 census rebasing (0.97 → 0.78, lowest 0.75). Our national TFR uses end-of-year numbers of women and differs from the official value by −0.01 to +0.03 (2025: 1.082 vs 1.068); the dashboard and findings quote the official value.
- **Census rebasing:** in 2020 GUS re-based population on the 2021 census. This changed women 15–49 by **−9.1% to +13.5%** beyond trend in single counties (big cities up, emigration areas down). Area-type and city/land comparisons of change, the area decomposition and the county types therefore use **2020 onward**, on one population base.
- **County types** (`src/logic.py`):
  - *Faster decline* when the county's pooled SFR (fertility relative to Poland) fell by more than 10%, counted only for counties with at least 300 births a year: in smaller ones a 10% fall is within chance variation (14% of them cross it, against 1% of larger counties).
  - Otherwise wage above/below the **median county** × SFR above/below the median county. With the national wage index of 100, only 28 of 379 counties would count as above average (2025).
  - The wage index is workplace-based.
- **Area types** (`src/areas.py`):
  - The metro cores are the city counties of the 18 regional capitals plus Gdynia and Sopot (Tricity).
  - A suburban ring county is a land county sharing a border with one of them, found from shared boundary points in the borders file.
  - In the Silesian conurbation Katowice's neighbours are mostly city counties, so they count as *Other city*.
- **Duplicated names:** 10 county names exist twice (e.g. Powiat bielski in Podlaskie and Śląskie), so counties are identified as "name (voivodeship)".

## 8. Key findings

1. **Fertility fell everywhere.** Age-adjusted, it fell in **all 379 counties** between 2020–22 and 2023–25 (by 2% to 35%, median 17%). Most of that is the national fall (Poland's TFR −16% between the two windows, about the median county); "holding up" can only mean *falling least*.
2. **Births fell 41% in eight years** (402k in 2017 → 238k in 2025); the official TFR fell from 1.45 to 1.07 children per woman. Of the fall 2017–2025:
   - 13% comes from fewer women aged 15–49
   - 32% from their older age structure (the 1980s generation leaving its 30s)
   - 54% from lower fertility at each age

   This period crosses the 2020 census, but nationally the rebasing changed women aged 15–49 by only −0.6%. Birth rates fell at every age from 15 to 44. A rough tempo adjustment (Bongaarts–Feeney) gives 1.67 (2017) → 1.38 (2025), −17% against −27% observed: read as an upper bound (all birth orders together, and the collapse of rates at 15–24 counts as timing), the fall is mostly fewer births, with some postponement.
3. **Where fertility is high and low.** Relative to Poland (age-standardised, 2025), highest in Mazowieckie (1.10), Małopolskie (1.07) and Podlaskie (1.05); lowest in Warmińsko-Mazurskie (0.91), Zachodniopomorskie (0.91) and Świętokrzyskie (0.92). On the map: high east of Warsaw towards Siedlce, around Poznań, in southern Małopolska and Kashubia (Powiat kartuski: 1.49, the highest in Poland); low along the western border and in the Sudetes, the north and the far south-east. The rural east and north lost the lead they had in 2002 (2002 → 2020 → 2025: Warmińsko-Mazurskie 1.12 → 0.97 → 0.91, Podkarpackie 1.10 → 1.00 → 0.98; most of it before 2020: since then, on pooled windows, no voivodeship moved by more than 0.03; Warmińsko-Mazurskie's pooled fall comes mostly from a one-year spike in 2020, and its yearly values have been flat since 2021; Podlaskie is the exception, back at 1.05), and the land counties' advantage over city counties shrank from 42% (2002) to 9% (2020) on census-anchored years.
4. **The suburbs hold up best.** Metro cores and suburban rings had 29.5% of Poland's births in 2002 and 41.1% in 2025. Since 2020 (one census base) births fell 27% in the rings and 30% in the metro cores, against 35–37% elsewhere. The rings now have the highest fertility of any area type (1.12) and are the only type that gained women aged 15–49; about half of their advantage over the periphery comes from more women, half from fertility falling less. The metro cores *lost* women; they keep their births mainly because their measured fertility fell less (0.93 → 0.95), but that gain is smaller than the registration drift the cities showed before 2020, so the rings' gain is the more robust one.
5. **The spread between counties widened.** On one census base the spread grew from CV 0.106 (2020) to 0.146 (2025), and counties with lower fertility fell further (r = +0.25); chance in small birth counts explains only about 12% of the variance. The typical county fell below Poland: the median county SFR went from 0.996 to 0.965, and 59% of counties are now below Poland's level; fewer, larger counties are above it (185 → 157, holding 48% → 45% of births), mostly peripheral ones and 27 of the 41 suburban rings; 16 of the 20 metro cores are measured below Poland, a level biased down by counting births at registered residence against census-based women. Part of this may be registration drift, which only the next census can correct: the drift years 2014 → 2019 showed a similar shift (share below Poland 50% → 64%) that the 2020 census reversed. Among counties with 300+ births a year, three lost more than 10% relative to Poland: Powiat bielski and Powiat bieruńsko-lędziński in Upper Silesia and Powiat ostródzki in Warmia (Bielski 1.12 → 1.01, pooled); the list is provisional, since it changes if the start window leaves out the 2020 rebasing spike. Without that size floor the 10% rule picks up mostly small counties (13 of 16). Counting the chance variation of both periods, county changes vary about 2.5 times more than Poisson chance; allowing for that real spread (quasi-Poisson), about 60% of the variance in county changes is real, so counties genuinely differ in how fast fertility falls, but apart from the one case below no single county stands out from that spread. After correcting for 379 tests (Benjamini–Hochberg), only one county stands out: Rzeszów, whose births shifted up from 2024 while its women stayed flat (possibly births to Ukrainian residents not in the registered population). The other large changes (Wielicki up; Bielski, Ostródzki, Poznań down) are within what chance gives across so many counties.
6. **What goes with fertility** (2025, after controlling for urbanisation and the share of women aged 25–34):
   - Fertility is **lower where unemployment is higher** (r ≈ −0.45).
   - It is **higher where more housing is built** (+0.44), also within the suburban rings, other cities and the periphery (rank correlation 0.42–0.59; in the 20 metro cores it rests on two outliers) and in its change over 2020–25 (+0.27; +0.18 once area type and the starting level are controlled, while migration and unemployment then vanish), although registration drift would produce that change pattern too. In-migration moves with housing (r = 0.71) and adds nothing once housing is controlled for.
   - The wage level shows no association: pooled fertility is flat across the five wage fifths (1.02, 0.99, 1.03, 0.97, 0.99).
   - The unemployment association is not only registration drift (emigrants kept on registers lower measured fertility in high-unemployment areas): it holds in the census year 2021 (−0.39).
   - Weighted by births, both are weak or absent among the large counties in most years (2020–24: housing −0.03 to +0.19, unemployment −0.03 to −0.10; 2025: +0.28 and −0.19), so they describe small and medium counties, and 2025 is the strongest year. These correlations grow between censuses and drop at each rebasing (housing 0.50 in 2019 → 0.19 in 2020 → 0.43 in 2025), the signature of registration drift; the cleanest years, 2020–21, right after the census, still show housing +0.21 to +0.34 and unemployment −0.33 to −0.39 after controls. Before 2020 the births-weighted correlations were even stronger (housing 0.61 in 2019) and collapsed at the rebasing (−0.03), a sign that the large-county association was drift concentrated in the big cities.
7. **Measurement matters.** Without age standardisation, the 2020 census break and the ageing of the 1980s generation distort both the level and the geography of fertility. The crude GFR's rank agreement with the official TFR drops to 0.75.

## 9. Limitations

- **Ecological data:** county-level associations do not describe individual behaviour.
- **Confounding and reverse causality:** urbanisation, age structure, migration and housing are intertwined. Nothing here is causal, and the policy dates on the trend charts (500+ 2016/2019, COVID-19, 800+ 2024) are timing markers only.
- **Census rebasing** (2010, 2020) changes denominators by −9.1% to +13.5% in single counties; changes are compared within one census base where it matters.
- **Numerator vs denominator:** births count at the mother's registered residence, while census-based population counts actual residents; in census-anchored years this biases big-city fertility down (unregistered residents in the denominator, their births counted elsewhere).
- **Registration:** births count at the mother's registered residence, and between censuses the registered population drifts from reality (emigrants stay registered, newcomers register late). This may inflate the 2020–25 divergence and the suburban gains; its direction in single fast-growing counties is uncertain.
- **Tempo vs quantum:** period rates mix fewer births with later births; the tempo adjustment used here is rough (all birth orders together, 5-year age groups).
- **Equal weights and spatial dependence:** each county counts once in the correlations (weighted by births they are weaker), and neighbouring counties are not independent, so correlations around 0.1–0.2 should not be over-read.
- **Overdispersion:** county changes vary about 2.5 times more than Poisson chance in both periods' births; tests of single counties allow for this.
- **Border changes:** whole-county splits (Wałbrzych) are harmonised. **Municipality transfers** are flagged, not harmonised: Zielona Góra 2015 (detected: women 15–49 jump >10%), Powiat krasnostawski 2006, while smaller ones (such as Opole 2017 or Rzeszów's repeated annexations) stay below the 10% detection threshold and are neither flagged nor harmonised.
- **Indirect standardisation** applies national age-specific rates to every county; differences in the timing of births within age groups are not captured.
- **Series breaks:** nursery data is stitched from two GUS series (definition change 2022); unemployment exists from 2011, urbanisation from 2010.
- **Ring definition:** suburban rings are land counties *bordering* a metro core; booming outer suburbs one step further out (e.g. Powiat grodziski near Warsaw) count as periphery, so the ring-vs-periphery contrast is a lower bound.
- **Small numbers:** 112 counties had fewer than 300 births in 2025; their single-year values are noisy (flagged: Powiat wschowski 2004, Powiat leski 2024).
