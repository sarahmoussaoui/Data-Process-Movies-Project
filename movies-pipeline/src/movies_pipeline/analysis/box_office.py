"""Box-office indicators (The Numbers, with TMDB and Rotten Tomatoes).

Every function takes the analysis table (one row per movie, see README) and returns a
table. Box-office figures exist only for the movies of The Numbers: the 100
highest-grossing movies of each release year.
"""

import pandas as pd

from movies_pipeline.analysis.common import explode_genres, summarize

ENGAGEMENT_COLUMNS = [
    "worldwide_box_office",
    "popularity",
    "critic_reviews_count",
    "audience_rating_count",
]

RATING_COLUMNS = [
    "vote_average",
    "critic_score_percentage",
    "audience_score_percentage",
    "vote_count",
]

NUMBERS_GROUP = "Numbers Top 800"
OTHER_GROUP = "Other TMDB films"


def engagement_outliers(df: pd.DataFrame) -> pd.DataFrame:
    """Number and share (in %) of extreme values in popularity and numbers of reviews.

    Population: movies that have the three values.
    Formula: a value is extreme when it lies more than 1.5 x IQR below the first
    quartile or above the third quartile (IQR = third quartile - first quartile).
    """
    data = df[ENGAGEMENT_COLUMNS[1:]].dropna()
    rows = []
    for column in data.columns:
        q1, q3 = data[column].quantile(0.25), data[column].quantile(0.75)
        spread = q3 - q1
        extreme = (data[column] < q1 - 1.5 * spread) | (data[column] > q3 + 1.5 * spread)
        share = 100 * extreme.mean() if len(data) else float("nan")
        rows.append({"variable": column, "n_outliers": int(extreme.sum()), "share": share})
    return pd.DataFrame(rows).set_index("variable")


def engagement_correlation_matrix(df: pd.DataFrame) -> pd.DataFrame:
    """Spearman correlation between box office, popularity and numbers of reviews.

    Population: movies found in the three sources (n_sources == 3).
    Formula: Spearman rank correlation, chosen because these columns have many extreme values.
    """
    in_all_sources = df[df["n_sources"] == 3]
    return in_all_sources[ENGAGEMENT_COLUMNS].corr(method="spearman")


def correlation_with_box_office(df: pd.DataFrame, min_films: int = 3) -> pd.DataFrame:
    """Correlation of each rating with the worldwide box office.

    Population: for each rating, the movies that have both the rating and a box office.
    Returns one row per rating: number of movies, Pearson and Spearman correlations.
    With fewer than min_films movies the correlations are left empty.
    """
    rows = []
    for column in RATING_COLUMNS:
        data = df[[column, "worldwide_box_office"]].apply(pd.to_numeric, errors="coerce").dropna()
        enough = len(data) >= min_films
        x, y = data[column], data["worldwide_box_office"]
        rows.append(
            {
                "variable": column,
                "n_films": len(data),
                "pearson": x.corr(y) if enough else float("nan"),
                "spearman": x.corr(y, method="spearman") if enough else float("nan"),
            }
        )
    return pd.DataFrame(rows).set_index("variable")


def add_international_share(df: pd.DataFrame) -> pd.DataFrame:
    """Add international_share = 100 - domestic_share (in %). The input is not modified."""
    out = df.copy()
    out["international_share"] = 100 - pd.to_numeric(out["domestic_share"], errors="coerce")
    return out


def internationally_driven_films(df: pd.DataFrame, threshold: float = 50) -> pd.DataFrame:
    """Movies that made more than threshold % of their box office outside the domestic market.

    Population: movies with a domestic share. Sorted by decreasing international share.
    """
    data = add_international_share(df)
    selected = data[data["international_share"] > threshold]
    return selected.sort_values("international_share", ascending=False, kind="stable")


def international_share_by_language(df: pd.DataFrame, threshold: float = 50) -> pd.DataFrame:
    """Number of internationally driven movies per original language, with their mean and
    median international share (in %).

    Population: internationally_driven_films(df, threshold) that have a language.
    """
    films = internationally_driven_films(df, threshold)
    return summarize(films, by="original_language", value="international_share")


def international_share_by_genre(df: pd.DataFrame, threshold: float = 50) -> pd.DataFrame:
    """Same as international_share_by_language, per genre.

    A movie with several genres counts once in each of them.
    """
    films = explode_genres(internationally_driven_films(df, threshold))
    return summarize(films, by="genre", value="international_share")


def domestic_share_by_year(df: pd.DataFrame) -> pd.DataFrame:
    """Number of movies, mean and median domestic share (in %) per release year.

    Population: movies with a year and a domestic share.
    """
    data = df.assign(domestic_share=pd.to_numeric(df["domestic_share"], errors="coerce"))
    return summarize(data, by="year", value="domestic_share").sort_index()


def label_numbers_group(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the TMDB movies and add a "group" column: in The Numbers ranking, or not.

    Population: movies found in TMDB.
    """
    in_tmdb = df[df["in_tmdb"]].copy()
    in_tmdb["group"] = OTHER_GROUP
    in_tmdb.loc[in_tmdb["in_numbers"], "group"] = NUMBERS_GROUP
    return in_tmdb


def numbers_group_profile(df: pd.DataFrame) -> pd.DataFrame:
    """Compare the TMDB movies of The Numbers ranking with the other TMDB movies.

    Returns one row per group: number of movies, median popularity, median number of votes.
    """
    return (
        label_numbers_group(df)
        .groupby("group")
        .agg(
            n_films=("title", "size"),
            median_popularity=("popularity", "median"),
            median_vote_count=("vote_count", "median"),
        )
    )
