"""Tests for the ten analysis plots (synthetic data, no display)."""

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from src import plots

CAUSAL_WORDS = ("cause", "effect", "drive", "impact")
rng = np.random.default_rng(0)
VOIVS = ["Małopolskie", "Mazowieckie", "Śląskie"]
AREAS = ["Metro core", "Suburban ring", "Other city", "Periphery"]


@pytest.fixture
def metrics_named():
    rows = []
    for i in range(40):
        for year in (2014, 2025):
            sfr = rng.normal(1.0, 0.10 if year == 2014 else 0.15)
            rows.append({
                "county_id": f"c{i}", "year": year, "voivodeship": VOIVS[i % 3], "name": f"Powiat {i}",
                "label": f"Powiat {i} ({VOIVS[i % 3]})", "area_type": AREAS[i % 4],
                "county_type": "city" if i % 4 in (0, 2) else "land",
                "gfr": sfr * (40 if year == 2014 else 28), "sfr": sfr,
                "wage_index": rng.normal(95, 12), "unemployment": rng.normal(6, 2),
                "nursery_places_per_100": rng.normal(15, 5), "dwellings_per_1000": rng.normal(5, 2),
                "net_migration": rng.normal(0, 3), "urban_share": rng.uniform(20, 100),
            })
    return pd.DataFrame(rows)


@pytest.fixture
def national():
    years = list(range(2002, 2026))
    tfr = np.concatenate([np.linspace(1.24, 1.48, 16), np.linspace(1.46, 1.08, 8)])
    births = np.concatenate([np.linspace(350_000, 402_000, 16), np.linspace(395_000, 238_000, 8)])
    return pd.DataFrame({"year": years, "births": births, "gfr": tfr * 27, "tfr": tfr})


@pytest.fixture
def voiv_by_year():
    return pd.DataFrame([{"voivodeship": v, "year": y, "gfr": 40 - (y - 2002) * 0.3 + k, "sfr": 0.95 + 0.05 * k}
                         for k, v in enumerate(VOIVS) for y in range(2002, 2026)])


@pytest.fixture
def areas():
    rows = []
    for k, area in enumerate(AREAS):
        for y in range(2002, 2026):
            births = [50, 30, 40, 200][k] * 1000 * (1 + 0.01 * k * (y - 2002))
            rows.append({"area_type": area, "year": y, "births": births,
                         "sfr": [0.9, 1.1, 0.95, 1.0][k] + (0.002 * (y - 2002) if area == "Suburban ring" else 0)})
    return pd.DataFrame(rows)


@pytest.fixture
def validation():
    rows = []
    for year in (2002, 2020, 2025):
        tfr = rng.uniform(0.9, 1.4, 20)
        rows += [{"subregion_id": f"s{i}", "year": year, "tfr": t, "sfr": t / 1.1 + rng.normal(0, 0.01),
                  "gfr": t * 25 + rng.normal(0, 2)} for i, t in enumerate(tfr)]
    return pd.DataFrame(rows)


@pytest.fixture
def decomposition():
    return pd.DataFrame({"group": ["Poland", "Suburban ring"], "births_change_pct": [-33.0, -27.0],
                         "share_women": [10.0, -5.0], "share_age_structure": [28.0, 38.0],
                         "share_fertility": [62.0, 67.0]})


@pytest.fixture
def correlations():
    return pd.DataFrame({"raw": [0.43, -0.37, 0.0], "controlled": [0.44, -0.45, 0.07]},
                        index=["New dwellings /1000", "Unemployment %", "Wage index"])


def square(code, x0, y0):
    ring = [[x0, y0], [x0 + 1, y0], [x0 + 1, y0 + 1], [x0, y0 + 1], [x0, y0]]
    return {"type": "Feature", "properties": {"terc": code}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


@pytest.fixture
def geojson():
    return {"type": "FeatureCollection", "features": [square("1201", 0, 0), square("1202", 1, 0), square("1203", 2, 0)]}


@pytest.fixture
def all_figures(metrics_named, national, voiv_by_year, areas, validation, decomposition, correlations, geojson):
    values = pd.DataFrame({"teryt": ["1201", "1202"], "value": [0.9, 1.2]})
    return {
        "distribution": plots.plot_distribution(metrics_named, (2014, 2025)),
        "by_voivodeship": plots.plot_by_voivodeship(metrics_named, 2025),
        "area_types": plots.plot_area_type_trends(areas, break_years=[2020]),
        "national_trend": plots.plot_national_trend(national, break_years=[2010, 2020]),
        "voiv_small_multiples": plots.plot_voiv_small_multiples(voiv_by_year),
        "relationship": plots.plot_relationship(metrics_named, 2025, x="dwellings_per_1000"),
        "associations": plots.plot_associations(correlations, 2025),
        "validation": plots.plot_validation(validation),
        "decomposition": plots.plot_births_decomposition(decomposition, 2020, 2025),
        "map": plots.plot_county_map(geojson, values, "SFR (Poland = 1)", "Test map", center=1.0),
    }


def _titles(fig: Figure) -> list[str]:
    texts = [ax.get_title() for ax in fig.axes]
    if fig._suptitle is not None:
        texts.append(fig._suptitle.get_text())
    return [t for t in texts if t]


def test_ten_titled_figures(all_figures):
    assert len(all_figures) == 10
    for name, fig in all_figures.items():
        assert isinstance(fig, Figure), name
        assert _titles(fig), f"{name} has no title"


def test_no_causal_words(all_figures):
    for name, fig in all_figures.items():
        for title in _titles(fig):
            assert not any(w in title.lower() for w in CAUSAL_WORDS), (name, title)


def test_save_all_writes_png(tmp_path, all_figures):
    plots.save_all(all_figures, tmp_path)
    assert sorted(p.stem for p in tmp_path.glob("*.png")) == sorted(all_figures)


def test_distribution_title_states_the_spread_change(metrics_named):
    fig = plots.plot_distribution(metrics_named, (2014, 2025))
    title = fig._suptitle.get_text().replace("\n", " ")
    assert "widened" in title and "CV" in title
    assert fig.axes[0].get_ylabel() == "Density"
    assert len(fig.axes) == 2 and fig.axes[1].lines                    # CV over time


def test_by_voivodeship_marks_poland_and_names_extremes(metrics_named):
    fig = plots.plot_by_voivodeship(metrics_named, 2025)
    ax = fig.axes[0]
    assert any(len(line.get_xdata()) and line.get_xdata()[0] == 1.0 for line in ax.lines)   # Poland = 1
    labels = [t.get_text() for t in ax.texts]
    assert len(labels) == 4 and all(text for text in labels)


def test_area_type_trends_title_states_metropolitan_share(areas):
    fig = plots.plot_area_type_trends(areas, break_years=[2020])
    assert "share of births" in fig._suptitle.get_text().replace("\n", " ")
    assert len(fig.axes) == 2
    assert "suburban ring" in fig.axes[1].get_title().lower()    # SFR panel names the highest type
    assert fig.axes[0].get_legend() is not None


def test_area_type_trends_title_for_one_area(areas):
    fig = plots.plot_area_type_trends(areas[areas["area_type"] == "Periphery"])
    assert fig._suptitle is None and "Metro" not in fig.axes[0].get_title()


def test_national_trend_title_states_change_since_peak(national):
    title = plots.plot_national_trend(national)._suptitle.get_text().replace("\n", " ")
    assert "since 2017" in title and "1.48" in title and "1.08" in title


def test_national_trend_marks_breaks_and_events(national):
    fig = plots.plot_national_trend(national, break_years=[2010, 2020], break_label="census rebasing",
                                    events={2016: "500+", 2020: "COVID-19"})
    texts = [t.get_text() for ax in fig.axes for t in ax.texts]
    assert "500+" in texts and "COVID-19" in texts
    assert len([line for line in fig.axes[1].lines if line.get_linestyle() == "--"]) == 2


def test_trend_uses_integer_year_ticks(national):
    fig = plots.plot_national_trend(national[national["year"].between(2020, 2021)])
    assert all(float(t).is_integer() for t in fig.axes[1].get_xticks() if 2019 <= t <= 2022)


def test_small_multiples_title_names_movers(voiv_by_year):
    trending = voiv_by_year.assign(sfr=voiv_by_year["sfr"] + (voiv_by_year["year"] - 2002) * 0.004
                                   * voiv_by_year["voivodeship"].map(
                                       {"Małopolskie": -1, "Mazowieckie": 1, "Śląskie": 0}))
    title = plots.plot_voiv_small_multiples(trending)._suptitle.get_text().replace("\n", " ")
    assert "largest fall Małopolskie" in title and "largest rise Mazowieckie" in title


def test_small_multiples_single_voivodeship_title(voiv_by_year):
    one = voiv_by_year[voiv_by_year["voivodeship"] == "Śląskie"]
    title = plots.plot_voiv_small_multiples(one)._suptitle.get_text().replace("\n", " ")
    assert title.startswith("Śląskie") and "lowest" not in title


def test_small_multiples_relative_to_poland(voiv_by_year):
    fig = plots.plot_voiv_small_multiples(voiv_by_year)
    reference = fig.axes[0].lines[0]
    assert set(reference.get_ydata()) == {1.0}
    titles = [ax.get_title() for ax in fig.axes if ax.get_title()]
    assert titles == sorted(VOIVS, key=plots.polish_sort_key)


def test_relationship_uses_sfr_and_area_colours(metrics_named):
    fig = plots.plot_relationship(metrics_named, 2025, x="dwellings_per_1000")
    ax = fig.axes[0]
    assert "age-standardised" in ax.get_ylabel().lower()
    legend = [t.get_text() for t in ax.get_legend().get_texts()]
    assert set(AREAS) <= set(legend)
    title = ax.get_title().replace("\n", " ")
    assert "r = " in title and "within area types" in title


def test_relationship_drops_nan_rows(metrics_named):
    df = metrics_named.copy()
    df.loc[df.sample(frac=0.25, random_state=1).index, "sfr"] = np.nan
    fig = plots.plot_relationship(df, 2025, x="dwellings_per_1000")
    n_valid = df[df["year"] == 2025].dropna(subset=["sfr", "dwellings_per_1000"]).shape[0]
    n_points = sum(len(c.get_offsets()) for c in fig.axes[0].collections if hasattr(c, "get_offsets"))
    assert n_points == n_valid


def test_associations_plot_has_both_measures(correlations):
    ax = plots.plot_associations(correlations, 2025).axes[0]
    assert [t.get_text() for t in ax.get_legend().get_texts()] == ["raw", "controlled"]


def test_validation_shows_scatter_and_rho_over_time(validation):
    fig = plots.plot_validation(validation)
    assert len(fig.axes) == 2
    assert len(fig.axes[1].lines) >= 2                  # GFR and SFR ρ lines


def test_decomposition_in_percentage_points(decomposition):
    ax = plots.plot_births_decomposition(decomposition, 2020, 2025).axes[0]
    widths = {}
    for patch in ax.patches:
        y = round(patch.get_y(), 3)
        widths[y] = widths.get(y, 0) + patch.get_width()
    assert sorted(round(w, 6) for w in widths.values()) == [-33.0, -27.0]   # bars add up to the change
    assert "percentage points" in ax.get_xlabel()


def test_county_map_colours_counties_with_values(geojson):
    values = pd.DataFrame({"teryt": ["1201", "1202"], "value": [0.9, 1.2]})
    fig = plots.plot_county_map(geojson, values, "SFR", "Map", center=1.0)
    ax = fig.axes[0]
    collection = ax.collections[0]
    assert len(collection.get_paths()) == 3              # all counties drawn (one grey)


def test_polish_sort_puts_s_words_before_s_acute():
    names = ["Powiat świdnicki", "Powiat szydłowiecki", "Powiat sztumski", "Powiat łowicki", "Powiat lubański"]
    assert sorted(names, key=plots.polish_sort_key) == [
        "Powiat lubański", "Powiat łowicki", "Powiat sztumski", "Powiat szydłowiecki", "Powiat świdnicki"]


def test_area_type_share_can_use_poland_total(areas):
    total = areas.groupby("year")["births"].sum() * 2          # the selection is half of Poland
    fig = plots.plot_area_type_trends(areas, total_births=total)
    shares = [line.get_ydata()[0] for line in fig.axes[0].lines if line.get_linestyle() == "-"]
    assert sum(shares) == pytest.approx(50.0)


def test_event_labels_avoid_the_line(national):
    fig = plots.plot_national_trend(national, events={2024: "800+"})
    ax = fig.axes[1]
    label = next(t for t in ax.texts if t.get_text() == "800+")
    low, high = ax.get_ylim()
    value = float(national.set_index("year").loc[2024, "tfr"])
    # the label sits at the axis end farther away from the data point
    assert abs(label.xy[1] - value) >= (high - low) / 2 - 1e-9



def test_national_trend_census_lines_on_rate_panel(national):
    fig = plots.plot_national_trend(national, break_years=[2010, 2020], break_label="census rebasing")
    assert fig.axes[0].get_legend() is None
    assert [t.get_text() for t in fig.axes[1].get_legend().get_texts()] == ["census rebasing"]
    assert "−" in fig._suptitle.get_text()                    # proper minus sign


def test_by_voivodeship_sorted_by_pooled_value():
    rows = []
    for v, births in (("A", 10.0), ("B", 30.0)):
        for i in range(5):
            # A: county medians high but tiny counties; B: big county pulls pooled value up
            rows.append({"voivodeship": v, "name": f"Powiat {v}{i}", "year": 2025, "sfr": 1.2 if v == "A" else 0.9,
                         "births": births * (10 if (v == "B" and i == 0) else 1), "expected_births": births})
    df = pd.DataFrame(rows)
    df.loc[(df["voivodeship"] == "B") & (df["name"] == "Powiat B0"), "sfr"] = 2.0
    ax = plots.plot_by_voivodeship(df, 2025).axes[0]
    order = [t.get_text() for t in ax.get_yticklabels()]
    assert order[0] == "B"                                     # pooled B = 390/150 = 2.6 > A = 1.0


def test_decomposition_title_states_fertility_share(decomposition):
    title = plots.plot_births_decomposition(decomposition, 2020, 2025)._suptitle.get_text().replace("\n", " ")
    assert "lower fertility" in title.lower() and "%" in title


def test_associations_title_names_strongest(correlations):
    title = plots.plot_associations(correlations, 2025).axes[0].get_title().replace("\n", " ")
    assert "New dwellings (+)" in title and "unemployment (−)" in title


def test_map_colour_limits(geojson):
    values = pd.DataFrame({"teryt": ["1201", "1202"], "value": [0.4, 1.2]})
    fig = plots.plot_county_map(geojson, values, "SFR", "Map", center=1.0, limits=(0.7, 1.3))
    norm = fig.axes[0].collections[0].norm
    assert (norm.vmin, norm.vmax) == (0.7, 1.3)


def test_associations_title_uses_threshold_and_names_all_strong(correlations):
    weak = correlations.assign(raw=0.05, controlled=[0.12] + [0.02] * (len(correlations) - 1))
    assert "no association reaches" in plots.plot_associations(weak, 2010).axes[0].get_title().replace("\n", " ")


def test_associations_band_follows_n(correlations):
    ax = plots.plot_associations(correlations, 2025, n=29).axes[0]
    assert "n = 29" in ax.get_xlabel() and "0.36" in ax.get_xlabel()


def test_area_type_trends_one_area_draws_only_fertility(areas):
    fig = plots.plot_area_type_trends(areas[areas["area_type"] == "Periphery"], break_years=[2020])
    assert len(fig.axes) == 1 and "highest" not in fig.axes[0].get_title().replace("\n", " ")


def test_area_type_titles_use_plural_and_break_year(areas):
    fig = plots.plot_area_type_trends(areas, break_years=[2010])
    title = fig.axes[1].get_title().replace("\n", " ")
    assert "citys" not in title and "peripherys" not in title and "2010" in title


def test_break_lines_sit_between_years(national):
    fig = plots.plot_national_trend(national, break_years=[2020])
    dashed = [line for line in fig.axes[1].lines if line.get_linestyle() == "--"]
    assert dashed[0].get_xdata()[0] == 2019.5


def test_small_multiples_trivial_change_says_so(voiv_by_year):
    flat = voiv_by_year.assign(sfr=1.0)
    title = plots.plot_voiv_small_multiples(flat)._suptitle.get_text().replace("\n", " ")
    assert "barely moved" in title


def test_relationship_labels_outliers(metrics_named):
    ax = plots.plot_relationship(metrics_named, 2025).axes[0]
    assert len(ax.texts) >= 1


def test_distribution_uses_common_bins(metrics_named):
    ax = plots.plot_distribution(metrics_named, (2014, 2025)).axes[0]
    widths = {round(p.get_width(), 9) for p in ax.patches if p.get_width() > 0}
    assert len(widths) == 1


def test_small_multiples_never_calls_a_fall_a_rise(voiv_by_year):
    falling = voiv_by_year.assign(sfr=voiv_by_year["sfr"] - (voiv_by_year["year"] - 2002) * 0.004
                                  * voiv_by_year["voivodeship"].map({"Małopolskie": 1, "Mazowieckie": 3, "Śląskie": 2}))
    title = plots.plot_voiv_small_multiples(falling)._suptitle.get_text().replace("\n", " ")
    assert "rise" not in title and "smallest fall Małopolskie" in title


def test_small_multiples_quote_the_census_base_step(voiv_by_year):
    trending = voiv_by_year.assign(sfr=voiv_by_year["sfr"] + (voiv_by_year["year"] - 2002) * 0.004
                                   * voiv_by_year["voivodeship"].map(
                                       {"Małopolskie": -1, "Mazowieckie": 1, "Śląskie": 0}))
    title = plots.plot_voiv_small_multiples(trending)._suptitle.get_text().replace("\n", " ")
    assert title.count("→") >= 4                    # 2002 → 2020 → 2025 for the two movers


def test_relationship_names_groups_when_sign_differs(metrics_named):
    df = metrics_named.copy()
    metro = df["area_type"] == "Metro core"
    df.loc[metro, "sfr"] = 2 - df.loc[metro, "dwellings_per_1000"] / 10           # negative inside metro cores
    df.loc[~metro, "sfr"] = df.loc[~metro, "dwellings_per_1000"] / 10             # positive elsewhere
    title = plots.plot_relationship(df, 2025).axes[0].get_title().replace("\n", " ")
    assert "metro cores" in title and "-0.00" not in title


def test_decomposition_title_compares_areas(decomposition):
    two_areas = pd.concat([decomposition, decomposition.iloc[[1]].assign(group="Periphery", share_women=-15.0,
                                                                           births_change_pct=-35.0)])
    title = plots.plot_births_decomposition(two_areas, 2020, 2025)._suptitle.get_text().replace("\n", " ")
    assert "lost fewest births" in title and "women" in title


def test_map_draws_region_outlines(geojson):
    values = pd.DataFrame({"teryt": ["1201", "1202"], "value": [0.9, 1.2]})
    fig = plots.plot_county_map(geojson, values, "SFR", "Map", center=1.0, outlines=True)
    assert len(fig.axes[0].collections) == 2


def test_year_ticks_start_inside_the_data(national):
    fig = plots.plot_national_trend(national)
    ticks = [t for t in fig.axes[1].get_xticks() if fig.axes[1].get_xlim()[0] <= t <= fig.axes[1].get_xlim()[1]]
    assert min(ticks) >= 2002 and max(ticks) == 2025


def test_voivodeship_extremes_show_births():
    df = pd.DataFrame({"voivodeship": ["A"] * 5, "name": [f"Powiat {i}" for i in range(5)], "year": 2025,
                       "sfr": [0.5, 0.9, 1.0, 1.1, 1.5], "births": [90, 300, 400, 500, 1600],
                       "expected_births": [180, 333, 400, 455, 1067]})
    texts = [t.get_text() for t in plots.plot_by_voivodeship(df, 2025).axes[0].texts]
    assert any("90 births" in t for t in texts)


def test_distribution_uses_fewer_bins_for_few_counties(metrics_named):
    few = metrics_named[metrics_named["county_id"].isin([f"c{i}" for i in range(20)])]
    ax = plots.plot_distribution(few, (2014, 2025)).axes[0]
    assert len([p for p in ax.patches if p.get_height() > 0]) <= 2 * 10


def test_distribution_calls_a_tiny_change_unchanged(metrics_named):
    same = metrics_named.copy()
    same.loc[same["year"] == 2025, "sfr"] = same.loc[same["year"] == 2014, "sfr"].to_numpy() * 1.001
    title = plots.plot_distribution(same, (2014, 2025))._suptitle.get_text().replace("\n", " ")
    assert "unchanged" in title and "drifted apart" not in title


def test_small_multiples_two_panels_stay_readable(voiv_by_year):
    two = voiv_by_year[voiv_by_year["voivodeship"].isin(["Małopolskie", "Śląskie"])]
    fig = plots.plot_voiv_small_multiples(two)
    assert fig.get_figwidth() >= 8
    assert all(len(line) <= 110 for line in fig._suptitle.get_text().splitlines())


def test_area_types_two_types_without_total_show_no_mirror_share_panel(areas):
    two = areas[areas["area_type"].isin(["Periphery", "Suburban ring"])]
    fig = plots.plot_area_type_trends(two, break_years=[2010])
    assert len(fig.axes) == 1 and "→" in fig.axes[0].get_title()   # the panel title carries the message


def test_relationship_weak_groups_do_not_count_as_sign_difference(metrics_named):
    title = plots.plot_relationship(metrics_named, 2025).axes[0].get_title()   # random data: weak everywhere
    assert "sign differs" not in title


def test_long_titles_are_wrapped(correlations):
    long = correlations.rename(index=lambda v: v + " with a very long descriptive label for testing")
    ax = plots.plot_associations(long, 2025).axes[0]
    assert all(len(line) <= 110 for line in ax.get_title().splitlines())


def test_area_types_without_share_panel_have_a_legend_and_no_repeated_title(areas):
    two = areas[areas["area_type"].isin(["Periphery", "Suburban ring"])]
    fig = plots.plot_area_type_trends(two, break_years=[2010])
    assert fig.axes[0].get_legend() is not None
    assert fig._suptitle is None or fig._suptitle.get_text() != fig.axes[0].get_title()


def test_relationship_within_values_carry_sign_and_n(metrics_named):
    df = metrics_named.copy()
    metro = df["area_type"] == "Metro core"
    df.loc[metro, "sfr"] = 2 - df.loc[metro, "dwellings_per_1000"] / 10
    df.loc[~metro, "sfr"] = df.loc[~metro, "dwellings_per_1000"] / 10
    title = plots.plot_relationship(df, 2025).axes[0].get_title().replace("\n", " ")
    assert "n = 10" in title and "+1.00" in title


def test_event_label_moves_off_a_census_line(national):
    fig = plots.plot_national_trend(national, break_years=[2020], events={2020: "COVID-19"})
    label = next(t for t in fig.axes[1].texts if t.get_text() == "COVID-19")
    assert label.get_ha() == "left"                       # right of its own line, away from the 2019.5 break


def test_decomposition_title_leads_with_fertility_and_names_the_least_fall(decomposition):
    two_areas = pd.concat([decomposition, decomposition.iloc[[1]].assign(group="Periphery", share_women=-15.0,
                                                                           births_change_pct=-35.0)])
    title = plots.plot_births_decomposition(two_areas, 2020, 2025)._suptitle.get_text().replace("\n", " ")
    assert title.index("lower fertility") < title.index("suburban rings")


def test_map_colourbar_shows_the_limits(geojson):
    values = pd.DataFrame({"teryt": ["1201", "1202"], "value": [0.9, 1.2]})
    fig = plots.plot_county_map(geojson, values, "SFR", "Map", center=1.0, limits=(0.7, 1.3))
    ticks = fig.axes[1].get_xticks()
    assert min(abs(t - 1.3) for t in ticks) < 1e-9 and min(abs(t - 0.7) for t in ticks) < 1e-9


def test_relationship_title_has_no_double_signs(metrics_named):
    df = metrics_named.copy()
    df["sfr"] = df["dwellings_per_1000"] / 10 + rng.normal(0, 0.01, len(df))     # positive in every group
    title = plots.plot_relationship(df, 2025).axes[0].get_title()
    assert "++" not in title and "+−" not in title and "+-" not in title
