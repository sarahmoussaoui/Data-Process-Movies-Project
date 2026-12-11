"""Indicators that describe the table as a whole, and the filters of the application."""

import pandas as pd

from movies_pipeline.analysis.common import explode_genres

SOURCE_FLAGS = {
    "TMDB": "in_tmdb",
    "The Numbers": "in_numbers",
    "Rotten Tomatoes": "in_rotten",
}
ALL_SOURCES = "All three sources"


def filter_movies(
    df: pd.DataFrame,
    start_year: int | None = None,
    end_year: int | None = None,
    genres: list[str] | None = None,
    found_in: str | None = None,
) -> pd.DataFrame:
    """Keep the movies that match every filter given. A filter left empty keeps everything.

    start_year, end_year: release years, both included.
    genres: a movie is kept when it has at least one of these genres (movies without genre
    are then left out).
    found_in: "TMDB", "The Numbers", "Rotten Tomatoes" or "All three sources".
    """
    out = df
    if start_year is not None:
        out = out[out["year"] >= start_year]
    if end_year is not None:
        out = out[out["year"] <= end_year]
    if genres:
        wanted = set(genres)
        has_genre = (
            out["genre"]
            .fillna("")
            .map(lambda text: bool(wanted & {part.strip() for part in text.split(",")}))
        )
        out = out[has_genre.astype(bool)]
    if found_in == ALL_SOURCES:
        out = out[out["n_sources"] == 3]
    elif found_in in SOURCE_FLAGS:
        out = out[out[SOURCE_FLAGS[found_in]]]
    elif found_in is not None:
        raise ValueError(f"Unknown source {found_in!r}")
    return out


def source_counts(df: pd.DataFrame) -> pd.Series:
    """Number of movies in the table, in each source, and found in the three sources."""
    return pd.Series(
        {
            "movies": len(df),
            "in_tmdb": int(df["in_tmdb"].sum()),
            "in_numbers": int(df["in_numbers"].sum()),
            "in_rotten": int(df["in_rotten"].sum()),
            "in_all_sources": int((df["n_sources"] == 3).sum()),
        }
    )


def movies_per_year(df: pd.DataFrame) -> pd.Series:
    """Number of movies per release year, in chronological order."""
    years = df["year"].dropna().astype(int)
    return years.value_counts().sort_index().rename("movies").rename_axis("year")


def movies_per_genre(df: pd.DataFrame, top: int = 10) -> pd.Series:
    """Number of movies in each of the most frequent genres, most frequent first.

    A movie with several genres counts once in each of them.
    """
    counts = explode_genres(df)["genre"].value_counts()
    return counts.head(top).rename("movies")


def list_genres(df: pd.DataFrame) -> list[str]:
    """Every genre present in the table, in alphabetical order."""
    return sorted(explode_genres(df)["genre"].unique())
