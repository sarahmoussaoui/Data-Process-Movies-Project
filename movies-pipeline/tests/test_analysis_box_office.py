"""Tests for the box-office indicators, on a small table where every result can be checked by hand."""

import math

import pandas as pd
import pytest

from movies_pipeline.analysis import box_office


@pytest.fixture
def films():
    """Six movies. A to D are in The Numbers; A to C are in the three sources."""
    return pd.DataFrame(
        {
            "title": ["A", "B", "C", "D", "E", "F"],
            "year": [2020, 2020, 2021, 2021, 2021, 2021],
            "in_tmdb": [True, True, True, True, True, False],
            "in_numbers": [True, True, True, True, False, False],
            "n_sources": [3, 3, 3, 2, 1, 1],
            "popularity": [10.0, 20.0, 30.0, 40.0, 1.0, None],
            "vote_average": [6.0, 7.0, 8.0, 5.0, 4.0, None],
            "vote_count": [100, 200, 300, 400, 0, None],
            "worldwide_box_office": [100.0, 200.0, 300.0, 400.0, None, None],
            "domestic_share": [80.0, 40.0, 10.0, 0.0, None, None],
            "critic_score_percentage": [50.0, 60.0, 70.0, None, None, 90.0],
            "audience_score_percentage": [70.0, 60.0, 50.0, None, None, 80.0],
            "critic_reviews_count": [10.0, 20.0, 30.0, None, None, 5.0],
            "audience_rating_count": [50.0, 100.0, 250.0, None, None, 50.0],
            "original_language": ["English", "English", "Korean", None, None, "French"],
            "genre": ["Action, Drama", "Drama", "Action", None, None, "Comedy"],
        }
    )


def test_correlation_with_box_office_uses_the_movies_that_have_both_values(films):
    result = box_office.correlation_with_box_office(films)

    assert result.loc["vote_count", "n_films"] == 4
    assert result.loc["vote_count", "pearson"] == pytest.approx(1.0)
    assert result.loc["critic_score_percentage", "n_films"] == 3
    assert result.loc["audience_score_percentage", "spearman"] == pytest.approx(-1.0)


def test_correlation_with_box_office_is_empty_with_too_few_movies(films):
    result = box_office.correlation_with_box_office(films.head(2))

    assert result["n_films"].tolist() == [2, 2, 2, 2]
    assert result["pearson"].isna().all()
    assert result["spearman"].isna().all()


def test_engagement_correlation_matrix_uses_movies_found_in_the_three_sources(films):
    matrix = box_office.engagement_correlation_matrix(films)

    assert matrix.shape == (4, 4)
    assert matrix.loc["worldwide_box_office", "popularity"] == pytest.approx(1.0)
    # D would break the perfect correlation, but it is only in two sources.


def test_engagement_outliers_counts_extreme_values():
    films = pd.DataFrame(
        {
            "popularity": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 100.0],
            "critic_reviews_count": [5.0] * 8,
            "audience_rating_count": [5.0] * 8,
            "worldwide_box_office": [1.0] * 8,
        }
    )

    result = box_office.engagement_outliers(films)

    assert result.loc["popularity", "n_outliers"] == 1
    assert result.loc["popularity", "share"] == pytest.approx(12.5)
    assert result.loc["critic_reviews_count", "n_outliers"] == 0


def test_engagement_outliers_accepts_an_empty_table(films):
    result = box_office.engagement_outliers(films.head(0))

    assert result["n_outliers"].tolist() == [0, 0, 0]
    assert all(math.isnan(share) for share in result["share"])


def test_international_share_is_the_complement_of_the_domestic_share(films):
    result = box_office.add_international_share(films)

    assert result["international_share"].tolist()[:4] == [20.0, 60.0, 90.0, 100.0]
    assert result["international_share"].isna().tolist()[4:] == [True, True]
    assert "international_share" not in films.columns


def test_internationally_driven_films_are_above_the_threshold_most_international_first(films):
    assert box_office.internationally_driven_films(films)["title"].tolist() == ["D", "C", "B"]
    assert box_office.internationally_driven_films(films, threshold=95)["title"].tolist() == ["D"]
    assert box_office.internationally_driven_films(films, threshold=100).empty


def test_international_share_by_language(films):
    result = box_office.international_share_by_language(films)

    # B (English, 60) and C (Korean, 90); D has no language.
    assert result["n_films"].to_dict() == {"English": 1, "Korean": 1}
    assert result.loc["Korean", "mean"] == 90.0


def test_international_share_by_genre_counts_a_movie_in_each_of_its_genres(films):
    result = box_office.international_share_by_genre(films, threshold=10)

    # A (Action, Drama: 20), B (Drama: 60), C (Action: 90)
    assert result["n_films"].to_dict() == {"Action": 2, "Drama": 2}
    assert result.loc["Action", "mean"] == 55.0
    assert result.loc["Drama", "median"] == 40.0


def test_domestic_share_by_year(films):
    result = box_office.domestic_share_by_year(films)

    assert result.index.tolist() == [2020, 2021]
    assert result.loc[2020].tolist() == [2, 60.0, 60.0]
    assert result.loc[2021].tolist() == [2, 5.0, 5.0]


def test_numbers_group_profile_compares_ranked_movies_with_the_other_tmdb_movies(films):
    result = box_office.numbers_group_profile(films)

    # F is not in TMDB, so it belongs to neither group.
    assert result["n_films"].to_dict() == {"Numbers Top 800": 4, "Other TMDB films": 1}
    assert result.loc["Numbers Top 800", "median_popularity"] == 25.0
    assert result.loc["Other TMDB films", "median_vote_count"] == 0
