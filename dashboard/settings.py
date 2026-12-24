"""Constants of the dashboard: thresholds, labels and the definitions table."""

from src import plots

PEAK = 2017                                       # peak of fertility (TFR) before the decline
CENSUS_BASE = 2020                                # first year on the 2021-census population base
MIN_COUNTIES = 15                                 # below this, statistics are noise
MIN_AREA_COUNTIES = 3                             # an area-type group needs at least this many counties
MIN_BIRTHS = 300                                  # rankings: counties with fewer births a year are noise
MIN_DECOMPOSITION_BIRTHS = 2000                   # a births decomposition is stable from about this size
STRONG_R = 0.3                                    # |r| worth a sentence
VARIABLES = {  # explanatory variables -> full name
    "dwellings_per_1000": "New dwellings per 1000 people",
    "net_migration": "Net migration per 1000 people",
    "unemployment": "Registered unemployment (%)",
    "wage_index": "Average wage (Poland = 100)",
    "nursery_places_per_100": "Nursery places per 100 children under 3",
    "urban_share": "Urban population (%)",
}
SOURCES = {"births": "Births", "women_15_49": "Women 15–49", "population": "Population",
           "wage_index": "Average wage", "unemployment": "Unemployment", "nursery_places_per_100": "Nursery places",
           "dwellings_per_1000": "New dwellings", "net_migration": "Net migration", "urban_share": "Urban share"}
AREAS = plots.AREA_ORDER
PLURAL = plots.PLURAL

DEFINITION_ROWS = [
    ("**SFR** (age-standardised fertility)",
     "Births ÷ births *expected* if the county's women, by 5-year age group, had Poland's birth rates that year. "
     "1.10 = 10% more births than Poland's rates would give, whatever the age structure."),
    ("**TFR**",
     "Total fertility rate: children per woman at the year's rates (2.1 = replacement level, keeps a population "
     "stable in the long run without migration). Official values from GUS. A county's *age-standardised TFR* = "
     "SFR × Poland's TFR."),
    ("**GFR**",
     "General fertility rate: births per 1000 women aged 15–49. Simple, but depends on the women's ages within "
     "15–49 (see Data quality)."),
    ("**Area type**",
     "*Metro core*: city county of one of the 18 regional capitals (plus Gdynia and Sopot). *Suburban ring*: land "
     "county bordering a metro core. *Other city*. *Periphery*: other land counties. (Katowice's neighbours are "
     "mostly city counties, so they count as *Other city*.)"),
    ("**Faster decline**",
     "The county's pooled SFR (fertility relative to Poland) fell by more than 10% between 2020–22 and 2023–25, in "
     "a county with at least 300 births a year (in smaller ones such a fall is within chance). Three counties "
     "qualify."),
    ("**Census effect**",
     "Extra % change of women 15–49 in 2020, when GUS re-based population on the 2021 census, beyond the usual "
     "yearly trend."),
]
DEFINITIONS = "| Term | Meaning |\n|---|---|\n" + "\n".join(f"| {term} | {text} |" for term, text in DEFINITION_ROWS)
