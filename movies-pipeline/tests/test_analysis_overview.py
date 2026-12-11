"""Tests for the overview indicators and the filters of the application."""

import pandas as pd
import pytest

from movies_pipeline.analysis import overview


@pytest.fixture
def films():
    return pd.DataFrame(
        {
            "title": ["A", "B", "C", "D"],
            "year": [2019, 2020, 2020, 1995],
            "genre": ["Action, Drama", "Drama", None, "Comedy"],
            "in_tmdb": [True, True, True, False],
            "in_numbers": [True, False, False, False],
            "in_rotten": [True, True, False, True],
            "n_sources": [3, 2, 1, 1],
        }
    )


def test_filter_movies_without_filter_keeps_everything(films):
    assert len(overview.filter_movies(films)) == 4


def test_filter_movies_by_period_includes_both_years(films):
    assert overview.filter_movies(films, 2019, 2020)["title"].tolist() == ["A", "B", "C"]
    assert overview.filter_movies(films, 2020, 2020)["title"].tolist() == ["B", "C"]


def test_filter_movies_by_genre_keeps_movies_with_one_of_the_genres(films):
    assert overview.filter_movies(films, genres=["Drama"])["title"].tolist() == ["A", "B"]
    assert overview.filter_movies(films, genres=["Action", "Comedy"])["title"].tolist() == [
        "A",
        "D",
    ]


def test_filter_movies_by_source(films):
    assert overview.filter_movies(films, found_in="Rotten Tomatoes")["title"].tolist() == [
        "A",
        "B",
        "D",
    ]
    assert overview.filter_movies(films, found_in="All three sources")["title"].tolist() == ["A"]
    with pytest.raises(ValueError, match="Unknown source"):
        overview.filter_movies(films, found_in="IMDb")


def test_filter_movies_can_leave_nothing(films):
    assert overview.filter_movies(films, 2030, 2031).empty


def test_source_counts(films):
    assert overview.source_counts(films).to_dict() == {
        "movies": 4,
        "in_tmdb": 3,
        "in_numbers": 1,
        "in_rotten": 3,
        "in_all_sources": 1,
    }


def test_movies_per_year_is_in_chronological_order(films):
    assert overview.movies_per_year(films).to_dict() == {1995: 1, 2019: 1, 2020: 2}


def test_movies_per_genre_counts_a_movie_in_each_of_its_genres(films):
    assert overview.movies_per_genre(films).to_dict() == {"Drama": 2, "Action": 1, "Comedy": 1}
    assert overview.movies_per_genre(films, top=1).to_dict() == {"Drama": 2}


def test_list_genres(films):
    assert overview.list_genres(films) == ["Action", "Comedy", "Drama"]


def test_overview_indicators_accept_an_empty_table(films):
    empty = films.head(0)

    assert overview.source_counts(empty)["movies"] == 0
    assert overview.movies_per_year(empty).empty
    assert overview.movies_per_genre(empty).empty
