"""Helpers shared by the indicators (KPIs)."""

from pathlib import Path

import pandas as pd

from movies_pipeline.config import load_config

ANALYSIS_FILE = "df_for_analysis.csv"


def load_analysis_table(data_dir: Path | None = None) -> pd.DataFrame:
    """Read the analysis table written by the pipeline (one row per movie)."""
    data_dir = Path(data_dir) if data_dir else load_config().data_dir
    path = data_dir / "merged" / ANALYSIS_FILE
    if not path.exists():
        raise FileNotFoundError(
            f"{path} does not exist. Run the pipeline first: "
            "python -m movies_pipeline.pipeline --source frozen"
        )
    return pd.read_csv(path, low_memory=False)


def explode_genres(df: pd.DataFrame) -> pd.DataFrame:
    """Return one row per movie and per genre.

    The genre column holds several genres separated by commas ("Action, Adventure").
    Movies without genre are left out. A movie with three genres gives three rows,
    so it counts once in each of its genres.
    """
    out = df.dropna(subset=["genre"]).copy()
    out["genre"] = out["genre"].str.split(",")
    out = out.explode("genre")
    out["genre"] = out["genre"].str.strip()
    return out[out["genre"] != ""]


def summarize(df: pd.DataFrame, by: str, value: str) -> pd.DataFrame:
    """Return, for each group, the number of movies and the mean and median of a column.

    Rows where the group or the value is missing are left out. Groups are sorted by
    decreasing number of movies. An empty table gives an empty result.
    """
    data = df.dropna(subset=[by, value])
    return (
        data.groupby(by)[value]
        .agg(n_films="count", mean="mean", median="median")
        .sort_values("n_films", ascending=False, kind="stable")
    )


def top_with_other(counts: pd.Series, n: int) -> pd.Series:
    """Keep the n largest counts and add up the rest under "Other"."""
    counts = counts.sort_values(ascending=False, kind="stable")
    top = counts.head(n).copy()
    rest = counts.iloc[n:].sum()
    if rest > 0:
        top["Other"] = rest
    return top
