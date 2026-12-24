"""Everything the tabs share, computed once per rerun: years, comparison windows, the county selection
and the Poland-wide facts (which never depend on the filters)."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from dashboard import data
from dashboard.helpers import area_totals, pooled_sfr, window_label
from dashboard.settings import AREAS, CENSUS_BASE, MIN_AREA_COUNTIES, MIN_BIRTHS, PEAK


@dataclass(frozen=True)
class Context:
    # source
    tables: dict[str, pd.DataFrame]
    db_path: str
    db_modified: float
    metrics: pd.DataFrame                 # one row per county and year, all counties
    national: pd.DataFrame
    nat: pd.DataFrame                     # national, indexed by year
    official: pd.Series                   # GUS TFR by year (own estimate where GUS has none)
    # years
    years: list[int]
    start: int                            # fertility peak (2017)
    base: int                             # first year on the current census base (2020)
    last: int
    w0: list[int]                         # comparison windows, e.g. 2020–22 and 2023–25
    w1: list[int]
    w0_label: str
    w1_label: str
    # the selection (sidebar filters)
    voivs: list[str]
    areas: list[str]
    filtered: pd.DataFrame
    is_filtered: bool
    selection: str
    selected_ids: set[str]
    n_counties: int
    counties_in_area: pd.Series
    shown_areas: list[str]                # area types with 3+ counties or 10%+ of the selection's births
    hidden_areas: list[str]
    # Poland-wide facts (never filtered)
    names_by_id: pd.Series
    sfr_w0: pd.Series
    sfr_w1: pd.Series
    tfr_change: pd.Series                 # % change of the age-standardised TFR, w0 → w1, per county
    n_fell: int
    n_total: int
    w1_births: pd.Series
    stable_change: pd.Series              # tfr_change of counties with 300+ births a year
    below_poland: dict[int, float]
    voiv_last: pd.Series
    area_last: pd.Series
    poland_parts: pd.DataFrame            # births decomposition base → last for Poland and area types

    def decompose(self, county_ids, start: int, end: int) -> pd.DataFrame:
        """Births decomposition for these counties (cached)."""
        return data.decomposition(self.db_path, self.db_modified, tuple(sorted(county_ids)), start, end)

    def unusual_jumps(self) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        return data.unusual_jumps(self.db_path, self.db_modified)

    def county_name(self, county_id: str) -> str:
        """County label; without the voivodeship when only one voivodeship is selected (it would repeat)."""
        label = self.names_by_id[county_id]
        if len(self.voivs) == 1:
            label = label.replace(f", {self.voivs[0]})", ")").replace(f" ({self.voivs[0]})", "")
        return label

    @property
    def poland_tfr_change(self) -> float:
        """% change of Poland's TFR between the two comparison windows."""
        return (self.official[self.w1].mean() / self.official[self.w0].mean() - 1) * 100


def comparison_windows(years: list[int], base: int, last: int) -> tuple[list[int], list[int]]:
    """Three years from the census base and the last three years; single years if they would overlap."""
    w0 = [y for y in range(base, base + 3) if y in years]
    w1 = [y for y in range(last - 2, last + 1) if y in years]
    return ([base], [last]) if set(w0) & set(w1) else (w0, w1)


def build_context(db_path: str, db_modified: float, voivs: list[str], areas: list[str]) -> Context:
    """Load the tables and compute the shared values for the selected voivodeships and area types."""
    tables = data.load_tables(db_path, db_modified)
    metrics, national = tables["metrics"], tables["national"]
    nat = national.set_index("year")
    years = sorted(int(y) for y in national["year"].unique())
    last = years[-1]
    start = PEAK if PEAK in years else years[0]
    base = CENSUS_BASE if CENSUS_BASE in years else start
    official = nat["official_tfr"].fillna(nat["tfr"]) if "official_tfr" in nat else nat["tfr"]
    w0, w1 = comparison_windows(years, base, last)

    # the selection
    filtered = metrics
    if voivs:
        filtered = filtered[filtered["voivodeship"].isin(voivs)]
    if areas:
        filtered = filtered[filtered["area_type"].isin(areas)]
    is_filtered = bool(voivs or areas)
    counties_in_area = filtered.drop_duplicates("county_id")["area_type"].value_counts()
    births_in_area = filtered[filtered["year"] == last].groupby("area_type")["births"].sum()
    births_share = births_in_area / births_in_area.sum() if len(births_in_area) else births_in_area
    shown_areas = [a for a in AREAS if counties_in_area.get(a, 0) >= MIN_AREA_COUNTIES
                   or births_share.get(a, 0) >= 0.10]

    # Poland-wide facts
    sfr_w0, sfr_w1 = pooled_sfr(metrics, "county_id", w0), pooled_sfr(metrics, "county_id", w1)
    tfr_change = (sfr_w1 * official[w1].mean()) / (sfr_w0 * official[w0].mean()) * 100 - 100
    w1_births = metrics[metrics["year"].isin(w1)].groupby("county_id")["births"].mean()
    stable = w1_births.reindex(tfr_change.index) >= MIN_BIRTHS
    poland_parts = data.decomposition(db_path, db_modified, tuple(sorted(metrics["county_id"].unique())), base, last)

    return Context(
        tables=tables, db_path=db_path, db_modified=db_modified, metrics=metrics, national=national, nat=nat,
        official=official, years=years, start=start, base=base, last=last, w0=w0, w1=w1,
        w0_label=window_label(w0), w1_label=window_label(w1),
        voivs=voivs, areas=areas, filtered=filtered, is_filtered=is_filtered,
        selection=(" · ".join(x for x in [", ".join(voivs), ", ".join(areas)] if x)
                   if is_filtered else f"all {metrics['county_id'].nunique()} counties"),
        selected_ids=set(filtered["county_id"]), n_counties=filtered["county_id"].nunique(),
        counties_in_area=counties_in_area, shown_areas=shown_areas,
        hidden_areas=[f"{a.lower()} ({counties_in_area[a]})" for a in AREAS
                      if counties_in_area.get(a, 0) > 0 and a not in shown_areas],
        names_by_id=metrics.drop_duplicates("county_id").set_index("county_id")["county"],
        sfr_w0=sfr_w0, sfr_w1=sfr_w1, tfr_change=tfr_change,
        n_fell=int((tfr_change < 0).sum()), n_total=int(tfr_change.notna().sum()),
        w1_births=w1_births, stable_change=tfr_change[stable].sort_values(),
        below_poland={y: float((metrics.loc[metrics["year"] == y, "sfr"] < 1).mean() * 100) for y in (base, last)},
        voiv_last=pooled_sfr(metrics[metrics["year"] == last], "voivodeship", [last]).sort_values(ascending=False),
        area_last=(area_totals(metrics).query("year == @last").set_index("area_type")["sfr"]
                   .sort_values(ascending=False)),
        poland_parts=poland_parts.set_index("group"),
    )
