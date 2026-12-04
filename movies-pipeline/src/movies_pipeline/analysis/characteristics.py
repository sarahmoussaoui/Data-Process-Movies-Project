"""Indicators about the movies themselves: genres, durations, directors, release months.

Every function takes the analysis table (one row per movie, see README) and returns a
table. Genres, directors, durations and release months come from Rotten Tomatoes, so
these indicators only cover the movies found there.
"""

import pandas as pd

from movies_pipeline.analysis.common import explode_genres, summarize


def add_duration(df: pd.DataFrame) -> pd.DataFrame:
    """Add duration, in minutes: runtime_hour x 60 + runtime_minutes. The input is not modified."""
    out = df.copy()
    out["duration"] = out["runtime_hour"] * 60 + out["runtime_minutes"]
    return out


def explode_directors(df: pd.DataFrame) -> pd.DataFrame:
    """Return one row per movie and per director (a movie can have several, separated by commas)."""
    out = df.dropna(subset=["director"]).copy()
    out["director"] = out["director"].str.split(",")
    out = out.explode("director")
    out["director"] = out["director"].str.strip()
    return out[out["director"] != ""]


# ---------------------------------------------------------
# Ratings and box office
# ---------------------------------------------------------


def popularity_box_office_correlation(df: pd.DataFrame) -> pd.Series:
    """Correlation between TMDB popularity and worldwide box office.

    Population: movies that have both values. Empty with fewer than 3 movies.
    """
    data = df[["popularity", "worldwide_box_office"]].apply(pd.to_numeric, errors="coerce").dropna()
    enough = len(data) >= 3
    x, y = data["popularity"], data["worldwide_box_office"]
    return pd.Series(
        {
            "n_films": len(data),
            "pearson": x.corr(y) if enough else float("nan"),
            "spearman": x.corr(y, method="spearman") if enough else float("nan"),
        }
    )


def vote_average_by_genre(df: pd.DataFrame) -> pd.DataFrame:
    """Number of movies, mean and median TMDB rating (0 to 10) per genre, best mean first.

    Population: movies with a genre and a TMDB rating; a movie counts once in each genre.
    """
    result = summarize(explode_genres(df), by="genre", value="vote_average")
    return result.sort_values("mean", ascending=False, kind="stable")


def box_office_and_audience_by_genre(df: pd.DataFrame) -> pd.DataFrame:
    """Per genre: number of movies, median audience score, median worldwide box office.

    Sorted by decreasing median box office. n_films counts every movie of the genre;
    each median uses the movies that have the value (few movies have a box office).
    """
    return (
        explode_genres(df)
        .groupby("genre")
        .agg(
            n_films=("title", "count"),
            median_audience_score=("audience_score_percentage", "median"),
            median_box_office=("worldwide_box_office", "median"),
        )
        .sort_values("median_box_office", ascending=False, kind="stable")
    )


def box_office_by_release_month(df: pd.DataFrame) -> pd.DataFrame:
    """Number of movies, mean and median worldwide box office per month of theatrical release.

    Population: movies with a release month and a box office. Highest mean first.
    """
    result = summarize(df, by="release_date_theaters_month", value="worldwide_box_office")
    return result.sort_values("mean", ascending=False, kind="stable")


def most_domestic_films(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """The n movies with the largest share of box office made in the domestic market."""
    data = df.dropna(subset=["domestic_share"])
    return data.nlargest(n, "domestic_share")[["title", "year", "domestic_share"]]


# ---------------------------------------------------------
# Durations
# ---------------------------------------------------------


def durations_in_period(df: pd.DataFrame, start_year: int, end_year: int) -> pd.Series:
    """Durations (in minutes) of the movies released from start_year to end_year."""
    data = add_duration(df)
    in_period = data["year"].between(start_year, end_year) & data["duration"].notna()
    return data.loc[in_period, "duration"]


def duration_by_year(df: pd.DataFrame, start_year: int, end_year: int) -> pd.DataFrame:
    """Number of movies, mean and median duration (in minutes) per release year."""
    data = add_duration(df)
    data = data[data["year"].between(start_year, end_year)]
    return summarize(data, by="year", value="duration").sort_index()


def duration_by_genre(df: pd.DataFrame) -> pd.DataFrame:
    """Number of movies, mean and median duration (in minutes) per genre, longest mean first."""
    result = summarize(explode_genres(add_duration(df)), by="genre", value="duration")
    return result.sort_values("mean", ascending=False, kind="stable")


# ---------------------------------------------------------
# Genres over time
# ---------------------------------------------------------


def films_per_year_by_genre(
    df: pd.DataFrame, start_year: int, end_year: int, top: int = 9
) -> pd.DataFrame:
    """Number of movies per release year (rows) for the most frequent genres (columns).

    Population: movies with a genre released from start_year to end_year. The top genres
    are the most frequent ones over the whole period, most frequent first. Every year of
    the period has a row; a year without movie in a genre counts 0.
    """
    data = explode_genres(df.dropna(subset=["year"]))
    data = data[data["year"].between(start_year, end_year)]
    counts = data.groupby(["year", "genre"]).size().unstack("genre", fill_value=0)
    top_genres = counts.sum().sort_values(ascending=False, kind="stable").head(top).index
    years = pd.RangeIndex(start_year, end_year + 1, name="year")
    return counts[top_genres].reindex(years, fill_value=0)


# ---------------------------------------------------------
# Rankings
# ---------------------------------------------------------


def most_voted_films(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """The n movies with the most TMDB votes."""
    return df.nlargest(n, "vote_count")[["title", "year", "vote_count"]]


def most_frequent_directors(df: pd.DataFrame, n: int = 10) -> pd.Series:
    """The n directors (or teams of directors, as credited) with the most movies."""
    return df["director"].value_counts().head(n).rename("n_films")


def box_office_by_director(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """The n directors whose movies made the highest total worldwide box office.

    Population: movies with a director and a box office. A movie with several directors
    counts fully for each of them.
    """
    data = df.assign(
        worldwide_box_office=pd.to_numeric(df["worldwide_box_office"], errors="coerce")
    ).dropna(subset=["worldwide_box_office"])
    return (
        explode_directors(data)
        .groupby("director")
        .agg(n_films=("title", "count"), total_box_office=("worldwide_box_office", "sum"))
        .sort_values("total_box_office", ascending=False, kind="stable")
        .head(n)
    )
