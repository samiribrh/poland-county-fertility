"""Small helpers shared by the dashboard tabs: names, pooled rates, text and rendering."""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from src import plots


def short_name(name: str) -> str:
    """'City with powiat status Capital City Warszawa' → 'Warszawa (city)'; 'Powiat kartuski' → 'kartuski'."""
    if name.startswith("City with powiat status "):
        return name.removeprefix("City with powiat status ").removeprefix("Capital City ") + " (city)"
    return name.removeprefix("Powiat ")


def pooled_sfr(df: pd.DataFrame, by: str, window: list[int]) -> pd.Series:
    """SFR of each group over a window of years: total births / total expected births (never a mean of rates)."""
    sums = df[df["year"].isin(window)].groupby(by)[["births", "expected_births"]].sum()
    return sums["births"] / sums["expected_births"]


def area_totals(df: pd.DataFrame) -> pd.DataFrame:
    """Births and pooled SFR by area type and year for the given counties."""
    sums = df.groupby(["area_type", "year"])[["births", "expected_births"]].sum().reset_index()
    sums["sfr"] = sums["births"] / sums["expected_births"]
    return sums


def weighted_corr(x: pd.Series, y: pd.Series, w: pd.Series) -> float:
    """Pearson correlation with weights (here: births, so large counties count more)."""
    mx, my = np.average(x, weights=w), np.average(y, weights=w)
    cov = np.average((x - mx) * (y - my), weights=w)
    return float(cov / np.sqrt(np.average((x - mx) ** 2, weights=w) * np.average((y - my) ** 2, weights=w)))


def window_label(window: list[int]) -> str:
    return f"{window[0]}–{str(window[-1])[-2:]}" if len(window) > 1 else str(window[0])


def listing(items: list[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def draw(plot_function, *args, **kwargs) -> None:
    """Build and render a Matplotlib figure while holding the shared plotting lock.

    pyplot keeps global state; Streamlit serves sessions in parallel threads, so without the lock two
    reruns can mix their figure settings (wrong sizes, giant fonts).
    """
    with plots.LOCK:
        fig = plot_function(*args, **kwargs)
        # 100 px per figure inch: every chart keeps the same font size instead of being stretched to the column
        st.pyplot(fig, clear_figure=True, width=int(fig.get_figwidth() * 100))
        plt.close(fig)


def table(df: pd.DataFrame, formats: dict[str, str] | None = None, **kwargs) -> None:
    """Dataframe with given number formats; long text columns get room."""
    formats = formats or {}
    columns = {}
    for c in df.columns:
        if c in formats:
            columns[c] = st.column_config.NumberColumn(c, format=formats[c])
        elif not pd.api.types.is_numeric_dtype(df[c]):
            columns[c] = st.column_config.TextColumn(c, width="medium")
    st.dataframe(df, column_config=columns, width="stretch", **kwargs)
