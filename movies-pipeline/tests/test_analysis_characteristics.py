"""Tests for the film-characteristics indicators, on a small table checked by hand."""

import pandas as pd
import pytest

from movies_pipeline.analysis import characteristics


@pytest.fixture
def films():
    return pd.DataFrame(
        {
            "title": ["A", "B", "C", "D", "E"],
            "year": [2019, 2019, 2020, 2021, 1995],
            "genre": ["Action, Drama", "Drama", "Action", None, "Drama"],
            "director": ["Ann Lee, Bo Kim", "Ann Lee", "Cy Roy", None, "Ann Lee"],
            "vote_average": [8.0, 6.0, 4.0, 9.0, 7.0],
            "vote_count": [500, 300, 900, 100, 50],
            "popularity": [10.0, 20.0, 30.0, 40.0, 5.0],
            "worldwide_box_office": [100.0, 300.0, 600.0, None, None],
            "domestic_share": [80.0, 40.0, 10.0, None, None],
            "audience_score_percentage": [90.0, 70.0, 50.0, None, 60.0],
            "release_date_theaters_month": [6, 6, 12, None, 3],
            "runtime_hour": [2, 1, 1, None, 3],
            "runtime_minutes": [0, 30, 40, None, 0],
        }
    )


def test_add_duration_converts_hours_and_minutes_to_minutes(films):
    result = characteristics.add_duration(films)

    assert result["duration"].tolist()[:3] == [120, 90, 100]
    assert pd.isna(result.loc[3, "duration"])
    assert "duration" not in films.columns


def test_explode_directors_gives_one_row_per_director(films):
    result = characteristics.explode_directors(films)

    assert result["director"].tolist() == ["Ann Lee", "Bo Kim", "Ann Lee", "Cy Roy", "Ann Lee"]


def test_popularity_box_office_correlation(films):
    result = characteristics.popularity_box_office_correlation(films)

    assert result["n_films"] == 3  # D and E have no box office
    assert result["spearman"] == pytest.approx(1.0)


def test_popularity_box_office_correlation_is_empty_with_too_few_movies(films):
    result = characteristics.popularity_box_office_correlation(films.head(2))

    assert result["n_films"] == 2
    assert pd.isna(result["pearson"])


def test_vote_average_by_genre_puts_the_best_rated_genre_first(films):
    result = characteristics.vote_average_by_genre(films)

    # Drama: A 8, B 6, E 7 -> mean 7. Action: A 8, C 4 -> mean 6.
    assert result.index.tolist() == ["Drama", "Action"]
    assert result.loc["Drama"].tolist() == [3, 7.0, 7.0]
    assert result.loc["Action", "mean"] == 6.0


def test_box_office_and_audience_by_genre(films):
    result = characteristics.box_office_and_audience_by_genre(films)

    # Action: box office 100 and 600 -> 350. Drama: 100 and 300 -> 200 (E has none).
    assert result.index.tolist() == ["Action", "Drama"]
    assert result.loc["Drama", "n_films"] == 3
    assert result.loc["Drama", "median_box_office"] == 200.0
    assert result.loc["Drama", "median_audience_score"] == 70.0


def test_box_office_by_release_month(films):
    result = characteristics.box_office_by_release_month(films)

    assert result.index.tolist() == [12, 6]  # highest mean first; March has no box office
    assert result.loc[6].tolist() == [2, 200.0, 200.0]


def test_most_domestic_films(films):
    result = characteristics.most_domestic_films(films, n=2)

    assert result["title"].tolist() == ["A", "B"]


def test_durations_in_period_filters_on_the_release_year(films):
    durations = characteristics.durations_in_period(films, 2019, 2026)

    assert durations.tolist() == [120, 90, 100]  # E is from 1995, D has no duration


def test_duration_by_year(films):
    result = characteristics.duration_by_year(films, 2019, 2026)

    assert result.index.tolist() == [2019, 2020]
    assert result.loc[2019].tolist() == [2, 105.0, 105.0]


def test_duration_by_genre_puts_the_longest_genre_first(films):
    result = characteristics.duration_by_genre(films)

    # Drama: 120, 90, 180 -> mean 130. Action: 120, 100 -> mean 110.
    assert result.index.tolist() == ["Drama", "Action"]
    assert result.loc["Drama", "median"] == 120.0


def test_films_per_year_by_genre_has_a_row_for_every_year(films):
    result = characteristics.films_per_year_by_genre(films, 2019, 2021, top=1)

    assert result.columns.tolist() == ["Action"]  # Action and Drama both have 2: first seen wins
    assert result.index.tolist() == [2019, 2020, 2021]
    assert result["Action"].tolist() == [1, 1, 0]


def test_films_per_year_by_genre_counts_a_movie_in_each_of_its_genres(films):
    result = characteristics.films_per_year_by_genre(films, 2019, 2021, top=5)

    assert result.loc[2019].to_dict() == {"Action": 1, "Drama": 2}


def test_most_voted_films(films):
    assert characteristics.most_voted_films(films, n=2)["title"].tolist() == ["C", "A"]


def test_most_frequent_directors_counts_the_credit_as_written(films):
    result = characteristics.most_frequent_directors(films, n=1)

    assert result.to_dict() == {"Ann Lee": 2}  # "Ann Lee, Bo Kim" is a different credit


def test_box_office_by_director_counts_a_movie_for_each_of_its_directors(films):
    result = characteristics.box_office_by_director(films)

    # Cy Roy: 600. Ann Lee: A 100 + B 300 = 400. Bo Kim: A 100.
    assert result["total_box_office"].to_dict() == {
        "Cy Roy": 600.0,
        "Ann Lee": 400.0,
        "Bo Kim": 100.0,
    }
    assert result.loc["Ann Lee", "n_films"] == 2
