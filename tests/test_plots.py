"""Tests for the eight analysis plots (synthetic data, no display)."""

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


@pytest.fixture
def metrics_named():
    rows = []
    for i in range(30):
        for year in (2014, 2024):
            rows.append(
                {
                    "county_id": f"c{i}", "year": year, "voivodeship": VOIVS[i % 3],
                    "county_type": "city" if i % 4 == 0 else "land",
                    "type": ["Resilient", "Struggling", "Fast decline"][i % 3],
                    "gfr": rng.normal(40 if year == 2014 else 32, 5),
                    "wage_index": rng.normal(95, 12), "unemployment": rng.normal(6, 2),
                    "nursery_places_per_100": rng.normal(15, 5), "dwellings_per_1000": rng.normal(5, 2),
                    "net_migration": rng.normal(0, 3), "urban_share": rng.uniform(20, 100),
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture
def national():
    years = list(range(2002, 2025))
    return pd.DataFrame({"year": years, "births": np.linspace(380_000, 250_000, 23),
                         "gfr": np.linspace(38, 33, 23)})


@pytest.fixture
def voiv_by_year():
    return pd.DataFrame(
        [{"voivodeship": v, "year": y, "gfr": 40 - (y - 2002) * 0.3 + k}
         for k, v in enumerate(VOIVS) for y in range(2002, 2025)]
    )


@pytest.fixture
def validation():
    gfr = rng.uniform(28, 45, 20)
    return pd.DataFrame({"subregion_id": [f"s{i}" for i in range(20)], "gfr": gfr, "tfr": gfr / 30})


@pytest.fixture
def all_figures(metrics_named, national, voiv_by_year, validation):
    return {
        "distribution": plots.plot_gfr_distribution(metrics_named),
        "by_voivodeship": plots.plot_gfr_by_voivodeship(metrics_named, 2024),
        "city_vs_land": plots.plot_city_vs_land(metrics_named, 2024),
        "national_trend": plots.plot_national_trend(national, break_years=[2010]),
        "voiv_small_multiples": plots.plot_voiv_small_multiples(voiv_by_year),
        "wage_vs_gfr": plots.plot_wage_vs_gfr(metrics_named, 2024),
        "correlation": plots.plot_correlation_heatmap(metrics_named, 2024),
        "tfr_validation": plots.plot_tfr_validation(validation, rho=0.91),
    }


def _titles(fig: Figure) -> list[str]:
    texts = [ax.get_title() for ax in fig.axes]
    if fig._suptitle is not None:
        texts.append(fig._suptitle.get_text())
    return [t for t in texts if t]


def test_every_plot_returns_titled_figure(all_figures):
    assert len(all_figures) == 8
    for name, fig in all_figures.items():
        assert isinstance(fig, Figure), name
        assert fig.axes, name
        assert _titles(fig), f"{name} has no title"


def test_no_causal_words(all_figures):
    for name, fig in all_figures.items():
        for title in _titles(fig):
            assert not any(w in title.lower() for w in CAUSAL_WORDS), (name, title)


def test_plots_tolerate_nan(metrics_named):
    df = metrics_named.copy()
    df.loc[df.sample(frac=0.25, random_state=1).index, "gfr"] = np.nan
    fig = plots.plot_wage_vs_gfr(df, 2024)
    n_valid = df[(df["year"] == 2024)].dropna(subset=["gfr", "wage_index"]).shape[0]
    n_points = sum(len(c.get_offsets()) for c in fig.axes[0].collections if hasattr(c, "get_offsets"))
    assert n_points == n_valid   # NaN rows dropped, never plotted as zeros
    plots.plot_gfr_distribution(df)
    plots.plot_correlation_heatmap(df, 2024)


def test_save_all_writes_png(tmp_path, all_figures):
    plots.save_all(all_figures, tmp_path)
    assert sorted(p.stem for p in tmp_path.glob("*.png")) == sorted(all_figures)


def test_heatmap_has_no_generic_axis_labels(metrics_named):
    df = metrics_named.copy()
    df.columns.name = "variable"          # as produced by pivot_table in the pipeline
    ax = plots.plot_correlation_heatmap(df, 2024).axes[0]
    assert ax.get_xlabel() == "" and ax.get_ylabel() == ""


def test_small_multiples_sorted_alphabetically_polish_aware():
    names = ["Łódzkie", "Lubuskie", "Śląskie", "Opolskie", "Świętokrzyskie", "Zachodniopomorskie"]
    df = pd.DataFrame([{"voivodeship": v, "year": y, "gfr": 30.0} for v in names for y in (2002, 2003)])
    fig = plots.plot_voiv_small_multiples(df)
    titles = [ax.get_title() for ax in fig.axes if ax.get_title()]
    assert titles == ["Lubuskie", "Łódzkie", "Opolskie", "Śląskie", "Świętokrzyskie", "Zachodniopomorskie"]


def test_small_multiples_title_follows_data_years(voiv_by_year):
    fig = plots.plot_voiv_small_multiples(voiv_by_year[voiv_by_year["year"].between(2010, 2015)])
    assert "2010–2015" in fig._suptitle.get_text()


def test_national_trend_marks_breaks_with_label(national):
    fig = plots.plot_national_trend(national, break_years=[2010, 2020], break_label="census rebasing")
    texts = [t.get_text() for t in fig.axes[0].texts]
    assert texts.count("census rebasing") == 2
    assert "2002–2024" in fig._suptitle.get_text()


def test_distribution_ylabel_is_density(metrics_named):
    assert plots.plot_gfr_distribution(metrics_named).axes[0].get_ylabel() == "Density"


def test_national_trend_shows_policy_events(national):
    fig = plots.plot_national_trend(national, events={2016: "500+", 2020: "COVID-19"})
    texts = [t.get_text() for ax in fig.axes for t in ax.texts]
    assert "500+" in texts and "COVID-19" in texts


def test_trend_plots_use_integer_year_ticks(national):
    fig = plots.plot_national_trend(national[national["year"].between(2020, 2021)])
    ticks = [t for t in fig.axes[1].get_xticks() if 2019 <= t <= 2022]
    assert all(float(t).is_integer() for t in ticks)


def test_births_decomposition_plot():
    df = pd.DataFrame({"group": ["Poland", "Suburban ring"], "births_change_pct": [-37.0, -27.0],
                       "share_women": [15.0, -5.0], "share_age_structure": [28.0, 20.0],
                       "share_fertility": [57.0, 85.0]})
    fig = plots.plot_births_decomposition(df, 2017, 2025)
    assert "2017" in fig.axes[0].get_title() and "2025" in fig.axes[0].get_title()
    assert len(fig.axes[0].patches) == 6          # 3 parts × 2 groups


def test_small_multiples_reference_line_is_national_gfr(voiv_by_year, national):
    fig = plots.plot_voiv_small_multiples(voiv_by_year, national)
    grey = fig.axes[0].lines[0]                     # first line drawn = reference
    assert list(grey.get_ydata()) == list(national.set_index("year").loc[grey.get_xdata(), "gfr"])
    assert "Poland" in fig._suptitle.get_text()


def test_validation_plot_can_show_standardised_measure(validation):
    df = validation.assign(sfr=validation["gfr"] / 30)
    fig = plots.plot_tfr_validation(df, rho=0.97, y="sfr")
    assert "age-standardised" in fig.axes[0].get_title()


def test_polish_sort_puts_s_words_before_s_acute():
    names = ["Powiat świdnicki", "Powiat szydłowiecki", "Powiat sztumski", "Powiat łowicki", "Powiat lubański"]
    assert sorted(names, key=plots.polish_sort_key) == [
        "Powiat lubański", "Powiat łowicki", "Powiat sztumski", "Powiat szydłowiecki", "Powiat świdnicki"]



def test_scatter_legend_only_lists_present_types(metrics_named):
    cities = metrics_named[metrics_named["county_type"] == "city"]
    fig = plots.plot_wage_vs_gfr(cities, 2024)
    labels = [t.get_text() for t in fig.axes[0].get_legend().get_texts()]
    assert "land counties" not in labels
