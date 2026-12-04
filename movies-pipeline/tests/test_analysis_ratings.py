"""Tests for the rating indicators, on small tables where every result can be checked by hand."""

import pandas as pd
import pytest

from movies_pipeline.analysis import ratings


def films(**columns):
    """Build an analysis table: every movie is in TMDB and Rotten Tomatoes unless told otherwise."""
    n = len(next(iter(columns.values())))
    base = {
        "title": [f"Film {i}" for i in range(n)],
        "year": [2020] * n,
        "in_tmdb": [True] * n,
        "in_rotten": [True] * n,
        "vote_average": [7.0] * n,
        "vote_count": [100] * n,
        "critic_score_percentage": [50.0] * n,
        "critic_reviews_count": [10.0] * n,
        "audience_score_percentage": [50.0] * n,
        "audience_rating_count": [100.0] * n,
        "is_audience_rating_verified": [False] * n,
        "genre": ["Drama"] * n,
    }
    return pd.DataFrame({**base, **columns})


# ---------------------------------------------------------
# Samples
# ---------------------------------------------------------


def test_rotten_sample_keeps_movies_in_both_sources_with_both_scores():
    table = films(
        in_tmdb=[True, True, False, True],
        in_rotten=[True, True, True, False],
        critic_score_percentage=[40.0, None, 60.0, 70.0],
        audience_score_percentage=[70.0, 80.0, 60.0, 70.0],
    )

    sample = ratings.rotten_sample(table)

    assert sample["title"].tolist() == ["Film 0"]
    assert sample["gap"].tolist() == [30.0]  # audience 70 - critics 40
    assert "gap" not in table.columns


def test_rotten_tmdb_sample_leaves_out_movies_nobody_voted_for():
    table = films(
        vote_count=[0, 10],
        vote_average=[0.0, 6.5],
        audience_score_percentage=[80.0, 80.0],
    )

    sample = ratings.rotten_tmdb_sample(table)

    assert sample["title"].tolist() == ["Film 1"]
    assert sample["tmdb_score_100"].tolist() == [65.0]
    assert sample["tmdb_diff"].tolist() == [15.0]  # 80 - 65


# ---------------------------------------------------------
# 1. Agreement and gap
# ---------------------------------------------------------


def test_score_agreement_is_perfect_when_both_scores_rank_movies_the_same_way():
    sample = ratings.rotten_sample(
        films(
            critic_score_percentage=[10.0, 20.0, 30.0, 90.0],
            audience_score_percentage=[50.0, 60.0, 70.0, 75.0],
        )
    )

    result = ratings.score_agreement(sample)

    assert result["n_films"] == 4
    assert result["spearman"] == pytest.approx(1.0)


def test_score_agreement_is_empty_with_fewer_than_three_movies():
    sample = ratings.rotten_sample(films(critic_score_percentage=[10.0, 20.0]))

    result = ratings.score_agreement(sample)

    assert result["n_films"] == 2
    assert pd.isna(result["pearson"]) and pd.isna(result["spearman"])


def test_gap_summary_gives_shares_in_percent():
    sample = ratings.rotten_sample(
        films(
            critic_score_percentage=[50.0, 50.0, 50.0, 50.0],
            audience_score_percentage=[80.0, 60.0, 50.0, 10.0],  # gaps: +30, +10, 0, -40
        )
    )

    result = ratings.gap_summary(sample, large_gap=20)

    assert result["mean_gap"] == 0.0
    assert result["median_gap"] == 5.0
    assert result["pct_audience_higher"] == 50.0
    assert result["n_large_gap"] == 2
    assert result["pct_large_gap"] == 50.0


def test_gap_summary_accepts_an_empty_sample():
    result = ratings.gap_summary(ratings.rotten_sample(films(title=[])))

    assert result["n_films"] == 0
    assert pd.isna(result["pct_audience_higher"])


def test_gap_by_genre_leaves_out_small_genres_and_sorts_by_median_gap():
    sample = ratings.rotten_sample(
        films(
            genre=["Action", "Action, Horror", "Horror", "Horror", "Musical"],
            critic_score_percentage=[50.0, 40.0, 60.0, 70.0, 50.0],
            audience_score_percentage=[70.0, 50.0, 40.0, 40.0, 90.0],  # gaps: +20 +10 -20 -30 +40
        )
    )

    result = ratings.gap_by_genre(sample, min_films=2)

    # Horror: +10, -20, -30 -> median -20. Action: +20, +10 -> median +15. Musical: 1 film.
    assert result.index.tolist() == ["Horror", "Action"]
    assert result["n_films"].tolist() == [3, 2]
    assert result["median_gap"].tolist() == [-20.0, 15.0]


# ---------------------------------------------------------
# 2. Divisive films
# ---------------------------------------------------------


def test_divisive_films_loved_by_one_side_and_rejected_by_the_other():
    sample = ratings.rotten_sample(
        films(
            critic_score_percentage=[20.0, 40.0, 41.0, 95.0, 70.0],
            audience_score_percentage=[90.0, 70.0, 70.0, 30.0, 41.0],
        )
    )

    audience = ratings.divisive_films(sample, "audience")
    critics = ratings.divisive_films(sample, "critics")

    assert audience["title"].tolist() == ["Film 0", "Film 1"]  # largest disagreement first
    assert critics["title"].tolist() == ["Film 3"]


def test_divisive_films_rejects_an_unknown_side():
    with pytest.raises(ValueError, match="loved_by"):
        ratings.divisive_films(ratings.rotten_sample(films(title=["A"])), "press")


# ---------------------------------------------------------
# 3. Rotten Tomatoes vs TMDB
# ---------------------------------------------------------


def test_tmdb_consistency_when_both_scores_are_the_same():
    sample = ratings.rotten_tmdb_sample(
        films(
            vote_average=[5.0, 6.0, 7.0, 8.0],
            audience_score_percentage=[50.0, 60.0, 70.0, 80.0],
        )
    )

    result = ratings.tmdb_consistency(sample)

    assert result["median_diff"] == 0.0
    assert result["pct_within_10"] == 100.0
    assert result["slope"] == pytest.approx(1.0)
    assert result["intercept"] == pytest.approx(0.0, abs=1e-9)


def test_tmdb_diff_by_votes_puts_each_movie_in_its_bracket():
    sample = ratings.rotten_tmdb_sample(
        films(
            vote_count=[1, 9, 10, 1000, 5000],
            vote_average=[5.0] * 5,
            audience_score_percentage=[70.0, 60.0, 50.0, 55.0, 45.0],
        )
    )

    result = ratings.tmdb_diff_by_votes(sample)

    assert result["n_films"].to_dict() == {"1-9": 2, "10-49": 1, "1000+": 2}
    assert result.loc["1-9", "median_diff"] == 15.0  # +20 and +10
    assert result.loc["1000+", "median_abs_diff"] == 5.0  # +5 and -5
    assert result.loc["1000+", "median_diff"] == 0.0


def test_tmdb_diff_by_year_and_by_genre():
    sample = ratings.rotten_tmdb_sample(
        films(
            year=[2020, 2020, 2021],
            genre=["Drama", "Drama, Comedy", "Comedy"],
            vote_average=[5.0] * 3,
            audience_score_percentage=[60.0, 70.0, 40.0],  # diffs: +10, +20, -10
        )
    )

    by_year = ratings.tmdb_diff_by_year(sample)
    by_genre = ratings.tmdb_diff_by_genre(sample, min_films=2)

    assert by_year["median_diff"].to_dict() == {2020: 15.0, 2021: -10.0}
    assert by_genre["median_diff"].to_dict() == {"Comedy": 5.0, "Drama": 15.0}


# ---------------------------------------------------------
# 4. Number of reviews
# ---------------------------------------------------------


def test_quartile_group_makes_four_groups_of_equal_size_even_with_ties():
    groups = ratings.quartile_group(pd.Series([50, 50, 50, 50, 50, 50, 100, 500]))

    assert groups.value_counts().tolist() == [2, 2, 2, 2]
    assert groups.iloc[-1] == "4 (most)"


def test_agreement_by_reviews_describes_each_group():
    sample = ratings.rotten_sample(
        films(
            critic_reviews_count=[5.0, 6.0, 20.0, 30.0, 50.0, 60.0, 200.0, 300.0],
            critic_score_percentage=[50.0] * 8,
            audience_score_percentage=[90.0, 80.0, 70.0, 70.0, 60.0, 60.0, 50.0, 52.0],
        )
    )

    result = ratings.agreement_by_reviews(sample, "critic_reviews_count")

    assert result["n_films"].tolist() == [2, 2, 2, 2]
    assert result.loc["1 (fewest)", ["min_count", "max_count"]].tolist() == [5.0, 6.0]
    assert result["median_abs_gap"].tolist() == [35.0, 20.0, 10.0, 1.0]


def test_extremeness_by_reviews_counts_scores_close_to_0_or_100():
    sample = ratings.rotten_sample(
        films(
            critic_reviews_count=[5.0, 6.0, 20.0, 30.0, 50.0, 60.0, 200.0, 300.0],
            critic_score_percentage=[100.0, 0.0, 90.0, 50.0, 60.0, 40.0, 55.0, 45.0],
        )
    )

    result = ratings.extremeness_by_reviews(sample, "critic_reviews_count", ratings.CRITIC)

    assert result["pct_extreme"].tolist() == [100.0, 50.0, 0.0, 0.0]
    assert result["median_dist_from_50"].tolist() == [50.0, 20.0, 10.0, 5.0]


def test_reviews_vs_disagreement_is_negative_when_more_reviews_mean_less_disagreement():
    sample = ratings.rotten_sample(
        films(
            critic_reviews_count=[5.0, 50.0, 500.0],
            audience_rating_count=[50.0, 100.0, 500.0],
            critic_score_percentage=[50.0, 50.0, 50.0],
            audience_score_percentage=[90.0, 70.0, 55.0],
        )
    )

    result = ratings.reviews_vs_disagreement(sample)

    assert result.loc["critic_reviews_count", "spearman"] == pytest.approx(-1.0)
    assert result.loc["critic_reviews_count", "n_films"] == 3


# ---------------------------------------------------------
# 5. Verified ratings
# ---------------------------------------------------------


def test_verified_comparison_describes_both_groups():
    table = films(
        is_audience_rating_verified=[True, True, False, False],
        critic_score_percentage=[70.0, 70.0, 70.0, 70.0],
        audience_score_percentage=[90.0, 80.0, 60.0, 50.0],
        audience_rating_count=[500.0, 1000.0, 50.0, 100.0],
    )

    result = ratings.verified_comparison(ratings.rotten_sample(table))

    assert result["n_films"].to_dict() == {"not verified": 2, "verified": 2}
    assert result.loc["verified", "median_audience"] == 85.0
    assert result.loc["verified", "median_gap"] == 15.0
    assert result.loc["not verified", "median_gap"] == -15.0
    assert result.loc["verified", "median_audience_ratings"] == 750.0


def test_verified_tmdb_comparison():
    table = films(
        is_audience_rating_verified=[True, False],
        vote_average=[7.0, 7.0],
        audience_score_percentage=[90.0, 65.0],
    )

    result = ratings.verified_tmdb_comparison(ratings.rotten_tmdb_sample(table))

    assert result["median_tmdb_diff"].to_dict() == {"not verified": -5.0, "verified": 20.0}
