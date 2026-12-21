-- Schema of the project database (SQLite).
-- Analysis units are counties AFTER territorial harmonisation; raw values keep
-- their original unit and reach a county through unit_map.

PRAGMA foreign_keys = ON;

CREATE TABLE voivodeships (
    voiv_id  TEXT PRIMARY KEY,
    name     TEXT NOT NULL
);

CREATE TABLE counties (
    county_id    TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    voiv_id      TEXT NOT NULL REFERENCES voivodeships(voiv_id),
    county_type  TEXT NOT NULL CHECK (county_type IN ('city', 'land')),
    subregion_id TEXT,
    teryt        TEXT,                   -- 4-digit code used by the map
    area_type    TEXT CHECK (area_type IN ('Metro core', 'Suburban ring', 'Other city', 'Periphery')),
    rebasing_effect REAL                 -- extra % change of women 15-49 at the 2020 census rebasing
);

CREATE TABLE unit_map (
    original_unit_id TEXT PRIMARY KEY,   -- unit as published by GUS
    original_name    TEXT,
    county_id        TEXT NOT NULL REFERENCES counties(county_id),
    reason           TEXT NOT NULL,      -- 'unchanged' or 'split YYYY: ...'
    change_year      INTEGER             -- year of the territorial change (NULL if unchanged)
);

CREATE TABLE variables (
    variable_id  INTEGER PRIMARY KEY,    -- BDL variable id
    short_name   TEXT NOT NULL UNIQUE,
    description  TEXT,
    unit         TEXT,
    theme        TEXT
);

CREATE TABLE flags (
    flag_id      INTEGER PRIMARY KEY,    -- BDL attrId
    symbol       TEXT,
    description  TEXT,
    policy       TEXT NOT NULL           -- how the pipeline treats it (config.FLAG_POLICY)
);

CREATE TABLE observations (              -- raw values, long format
    original_unit_id TEXT    NOT NULL REFERENCES unit_map(original_unit_id),
    variable_id      INTEGER NOT NULL REFERENCES variables(variable_id),
    year             INTEGER NOT NULL,
    value            REAL,               -- NULL when missing
    flag_id          INTEGER NOT NULL REFERENCES flags(flag_id),
    PRIMARY KEY (original_unit_id, variable_id, year)
);

CREATE TABLE county_metrics (            -- derived, wide: one row per county-year
    county_id              TEXT    NOT NULL REFERENCES counties(county_id),
    year                   INTEGER NOT NULL,
    births                 REAL,
    women_15_49            REAL,
    population             REAL,
    gfr                    REAL,
    crude_birth_rate       REAL,
    wage_index             REAL,
    unemployment           REAL,
    nursery_places_per_100 REAL,
    dwellings_per_1000     REAL,
    net_migration          REAL,
    urban_share            REAL,
    expected_births        REAL,         -- births if the county had national age-specific rates
    sfr                    REAL,         -- standardised fertility ratio = births / expected_births
    tfr_std                REAL,         -- age-standardised TFR = sfr x national TFR
    PRIMARY KEY (county_id, year)
);

CREATE TABLE county_women_age (          -- women by 5-year age group (long format)
    county_id TEXT    NOT NULL REFERENCES counties(county_id),
    year      INTEGER NOT NULL,
    age_group TEXT    NOT NULL,          -- women_15_19 ... women_45_49
    women     REAL,
    PRIMARY KEY (county_id, year, age_group)
);

CREATE TABLE national_asfr (             -- national age-specific fertility rates (births per woman)
    year      INTEGER NOT NULL,
    age_group TEXT    NOT NULL,
    asfr      REAL    NOT NULL,
    PRIMARY KEY (year, age_group)
);

CREATE TABLE county_typology (
    county_id     TEXT NOT NULL REFERENCES counties(county_id),
    period        TEXT NOT NULL,
    type          TEXT NOT NULL,
    quality_grade TEXT CHECK (quality_grade IN ('A', 'B', 'C')),
    PRIMARY KEY (county_id, period)
);

CREATE TABLE official_tfr (              -- GUS total fertility rate: 73 subregions + 'PL' (Poland)
    subregion_id TEXT    NOT NULL,
    year         INTEGER NOT NULL,
    tfr          REAL,
    PRIMARY KEY (subregion_id, year)
);
