"""Rating indicators: critics vs audience (Rotten Tomatoes), and Rotten Tomatoes vs TMDB.

Vocabulary used by every function:
- gap = audience score - critic score, in points. Positive: the audience rates higher.
- tmdb_diff = Rotten Tomatoes audience score - TMDB average x 10, in points.

Two samples are used:
- rotten_sample: movies found in TMDB and Rotten Tomatoes that have both Rotten scores;
- rotten_tmdb_sample: the same movies with at least one TMDB vote.
"""

import numpy as np
import pandas as pd

from movies_pipeline.analysis.common import explode_genres

CRITIC = "critic_score_percentage"
AUDIENCE = "audience_score_percentage"

NUMERIC_COLUMNS = [
    "year",
    "vote_average",
    "vote_count",
    CRITIC,
    "critic_reviews_count",
    AUDIENCE,
    "audience_rating_count",
]

VOTE_BINS = [0, 9, 49, 199, 999, np.inf]
VOTE_LABELS = ["1-9", "10-49", "50-199", "200-999", "1000+"]
QUARTILE_LABELS = ["1 (fewest)", "2", "3", "4 (most)"]


# ---------------------------------------------------------
# Samples
# ---------------------------------------------------------


def rotten_sample(df: pd.DataFrame) -> pd.DataFrame:
    """Movies found in TMDB and Rotten Tomatoes that have a critic and an audience score.

    Adds gap (audience - critics) and abs_gap (its absolute value: 0 = same score).
    """
    sample = df[df["in_tmdb"] & df["in_rotten"]].copy()
    sample[NUMERIC_COLUMNS] = sample[NUMERIC_COLUMNS].apply(pd.to_numeric, errors="coerce")
    sample = sample.dropna(subset=[CRITIC, AUDIENCE])
    sample["gap"] = sample[AUDIENCE] - sample[CRITIC]
    sample["abs_gap"] = sample["gap"].abs()
    return sample


def rotten_tmdb_sample(df: pd.DataFrame) -> pd.DataFrame:
    """rotten_sample restricted to movies with at least one TMDB vote.

    A TMDB average of 0 with 0 votes means "nobody voted", not "rated 0".
    Adds tmdb_score_100 (TMDB average x 10) and tmdb_diff (audience score - tmdb_score_100).
    """
    sample = rotten_sample(df)
    sample = sample[sample["vote_count"] >= 1].copy()
    sample["tmdb_score_100"] = sample["vote_average"] * 10
    sample["tmdb_diff"] = sample[AUDIENCE] - sample["tmdb_score_100"]
    return sample


def _spearman(data: pd.DataFrame, x: str, y: str) -> float:
    """Spearman correlation, empty when there are fewer than 3 movies."""
    data = data[[x, y]].dropna()
    return data[x].corr(data[y], method="spearman") if len(data) >= 3 else float("nan")


def _percent(condition: pd.Series) -> float:
    """Share of True values, in %. Empty when there is no movie."""
    return 100 * condition.mean() if len(condition) else float("nan")


def quartile_group(series: pd.Series) -> pd.Series:
    """Split the movies into 4 groups of equal size, from the fewest to the most reviews.

    Movies are ranked first, because many of them share the same number of reviews.
    """
    return pd.qcut(series.rank(method="first"), 4, labels=QUARTILE_LABELS)


# ---------------------------------------------------------
# 1. Do critics and audience agree?
# ---------------------------------------------------------


def score_agreement(sample: pd.DataFrame, x: str = CRITIC, y: str = AUDIENCE) -> pd.Series:
    """Number of movies, Pearson and Spearman correlations between two scores."""
    data = sample[[x, y]].dropna()
    enough = len(data) >= 3
    return pd.Series(
        {
            "n_films": len(data),
            "pearson": data[x].corr(data[y]) if enough else float("nan"),
            "spearman": _spearman(data, x, y),
        }
    )


def gap_summary(sample: pd.DataFrame, large_gap: float = 20) -> pd.Series:
    """Summary of the gap between audience and critics.

    Population: rotten_sample. pct_audience_higher is the share of movies with gap > 0;
    a large gap is an absolute gap above large_gap points.
    """
    gap = sample["gap"]
    return pd.Series(
        {
            "n_films": len(gap),
            "mean_gap": gap.mean(),
            "median_gap": gap.median(),
            "pct_audience_higher": _percent(gap > 0),
            "n_large_gap": int((gap.abs() > large_gap).sum()),
            "pct_large_gap": _percent(gap.abs() > large_gap),
        }
    )


def gap_by_genre(sample: pd.DataFrame, min_films: int = 20) -> pd.DataFrame:
    """Gap between audience and critics per genre, sorted by increasing median gap.

    Population: rotten_sample; a movie with several genres counts once in each.
    Genres with fewer than min_films movies are left out. Also gives the Spearman
    correlation between the two scores inside each genre.
    """
    by_genre = explode_genres(sample)
    result = by_genre.groupby("genre").agg(
        n_films=("title", "count"),
        mean_gap=("gap", "mean"),
        median_gap=("gap", "median"),
    )
    result = result[result["n_films"] >= min_films].sort_values("median_gap", kind="stable")
    result["spearman_critic_audience"] = [
        _spearman(by_genre[by_genre["genre"] == genre], CRITIC, AUDIENCE) for genre in result.index
    ]
    return result


# ---------------------------------------------------------
# 2. Movies that divide critics and audience
# ---------------------------------------------------------


def divisive_films(
    sample: pd.DataFrame, loved_by: str, liked: float = 70, rejected: float = 40
) -> pd.DataFrame:
    """Movies loved by one side and rejected by the other, largest disagreement first.

    loved_by is "audience" or "critics". A movie is loved when the score of that side is
    at least liked, and rejected when the score of the other side is at most rejected.
    """
    if loved_by == "audience":
        selected = sample[(sample[AUDIENCE] >= liked) & (sample[CRITIC] <= rejected)]
    elif loved_by == "critics":
        selected = sample[(sample[CRITIC] >= liked) & (sample[AUDIENCE] <= rejected)]
    else:
        raise ValueError(f"loved_by must be 'audience' or 'critics', not {loved_by!r}")
    return selected.sort_values("abs_gap", ascending=False, kind="stable")


# ---------------------------------------------------------
# 3. Rotten Tomatoes audience score vs TMDB average x 10
# ---------------------------------------------------------


def tmdb_consistency(sample: pd.DataFrame) -> pd.Series:
    """How close the Rotten Tomatoes audience score is to the TMDB average x 10.

    Population: rotten_tmdb_sample. If both measured the same thing, the fitted line
    audience = slope x (TMDB x 10) + intercept would have slope 1 and intercept 0.
    """
    diff = sample["tmdb_diff"]
    agreement = score_agreement(sample, AUDIENCE, "tmdb_score_100")
    if len(sample) >= 2:
        slope, intercept = np.polyfit(sample["tmdb_score_100"], sample[AUDIENCE], 1)
    else:
        slope, intercept = float("nan"), float("nan")
    return pd.Series(
        {
            "n_films": len(sample),
            "pearson": agreement["pearson"],
            "spearman": agreement["spearman"],
            "mean_diff": diff.mean(),
            "median_diff": diff.median(),
            "mean_abs_diff": diff.abs().mean(),
            "pct_within_10": _percent(diff.abs() <= 10),
            "pct_within_20": _percent(diff.abs() <= 20),
            "slope": slope,
            "intercept": intercept,
        }
    )


def _diff_summary(groups) -> pd.DataFrame:
    return groups.agg(
        n_films=("title", "count"),
        median_diff=("tmdb_diff", "median"),
        median_abs_diff=("tmdb_diff", lambda values: values.abs().median()),
        std_diff=("tmdb_diff", "std"),
    )


def tmdb_diff_by_votes(sample: pd.DataFrame) -> pd.DataFrame:
    """tmdb_diff by number of TMDB votes (1-9, 10-49, 50-199, 200-999, 1000+).

    An average based on few votes is noisy, so the difference should shrink with votes.
    """
    groups = pd.cut(sample["vote_count"], bins=VOTE_BINS, labels=VOTE_LABELS)
    return _diff_summary(sample.groupby(groups.rename("tmdb_votes_group"), observed=True))


def tmdb_diff_by_year(sample: pd.DataFrame) -> pd.DataFrame:
    """tmdb_diff per release year."""
    return _diff_summary(sample.dropna(subset=["year"]).groupby("year")).sort_index()


def tmdb_diff_by_genre(sample: pd.DataFrame, min_films: int = 20) -> pd.DataFrame:
    """tmdb_diff per genre (at least min_films movies), sorted by increasing median."""
    result = _diff_summary(explode_genres(sample).groupby("genre"))
    return result[result["n_films"] >= min_films].sort_values("median_diff", kind="stable")


# ---------------------------------------------------------
# 4. Does agreement depend on the number of reviews?
# ---------------------------------------------------------


def reviews_vs_disagreement(sample: pd.DataFrame) -> pd.DataFrame:
    """Spearman correlation between the number of reviews and the absolute gap.

    Negative: critics and audience disagree less when there are more reviews.
    """
    rows = []
    for column in ["critic_reviews_count", "audience_rating_count"]:
        data = sample[[column, "abs_gap"]].dropna()
        rows.append(
            {
                "reviews": column,
                "n_films": len(data),
                "spearman": _spearman(data, column, "abs_gap"),
            }
        )
    return pd.DataFrame(rows).set_index("reviews")


def agreement_by_reviews(sample: pd.DataFrame, count_column: str) -> pd.DataFrame:
    """Agreement between critics and audience in 4 groups of movies, by number of reviews.

    For each group: range of the number of reviews, number of movies, median absolute
    gap, and Spearman correlation between the two scores.
    """
    data = sample.dropna(subset=[count_column]).copy()
    data["group"] = quartile_group(data[count_column])
    rows = []
    for name, group in data.groupby("group", observed=True):
        rows.append(
            {
                "group": name,
                "min_count": group[count_column].min(),
                "max_count": group[count_column].max(),
                "n_films": len(group),
                "median_abs_gap": group["abs_gap"].median(),
                "spearman_critic_vs_audience": _spearman(group, CRITIC, AUDIENCE),
            }
        )
    return pd.DataFrame(rows).set_index("group")


def extremeness_by_reviews(
    sample: pd.DataFrame, count_column: str, score_column: str
) -> pd.DataFrame:
    """Is a score based on few reviews more extreme? Same 4 groups as agreement_by_reviews.

    A score is extreme when it is at most 10 or at least 90. Also gives the median
    distance from 50 (the middle of the scale) and the standard deviation of the score.
    """
    data = sample.dropna(subset=[count_column, score_column]).copy()
    data["group"] = quartile_group(data[count_column])
    data["dist_from_50"] = (data[score_column] - 50).abs()
    data["is_extreme"] = (data[score_column] <= 10) | (data[score_column] >= 90)
    return data.groupby("group", observed=True).agg(
        min_count=(count_column, "min"),
        max_count=(count_column, "max"),
        n_films=(score_column, "count"),
        median_dist_from_50=("dist_from_50", "median"),
        std_score=(score_column, "std"),
        pct_extreme=("is_extreme", lambda values: values.mean() * 100),
    )


# ---------------------------------------------------------
# 5. Verified vs not verified audience ratings
# ---------------------------------------------------------


def add_verified_label(sample: pd.DataFrame) -> pd.DataFrame:
    """Add a "verified" column: "verified", "not verified", or empty when unknown."""
    labels = {True: "verified", False: "not verified", "True": "verified", "False": "not verified"}
    out = sample.copy()
    out["verified"] = out["is_audience_rating_verified"].map(labels)
    return out


def verified_comparison(sample: pd.DataFrame) -> pd.DataFrame:
    """Compare movies whose audience ratings are labelled "Verified" with the others.

    Population: rotten_sample with a known label.
    """
    rows = []
    for name, group in add_verified_label(sample).dropna(subset=["verified"]).groupby("verified"):
        rows.append(
            {
                "verified": name,
                "n_films": len(group),
                "median_critic": group[CRITIC].median(),
                "median_audience": group[AUDIENCE].median(),
                "median_gap": group["gap"].median(),
                "median_abs_gap": group["abs_gap"].median(),
                "median_audience_ratings": group["audience_rating_count"].median(),
                "spearman_critic_vs_audience": _spearman(group, CRITIC, AUDIENCE),
            }
        )
    return pd.DataFrame(rows).set_index("verified")


def verified_tmdb_comparison(sample: pd.DataFrame) -> pd.DataFrame:
    """Same comparison for the consistency with TMDB. Population: rotten_tmdb_sample."""
    rows = []
    for name, group in add_verified_label(sample).dropna(subset=["verified"]).groupby("verified"):
        rows.append(
            {
                "verified": name,
                "n_films": len(group),
                "median_tmdb_diff": group["tmdb_diff"].median(),
                "median_abs_tmdb_diff": group["tmdb_diff"].abs().median(),
                "spearman_audience_vs_tmdb": _spearman(group, AUDIENCE, "tmdb_score_100"),
            }
        )
    return pd.DataFrame(rows).set_index("verified")
