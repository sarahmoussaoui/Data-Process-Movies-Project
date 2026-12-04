"""Tests for the three source-cleaning modules."""

import pandas as pd
import pytest

from movies_pipeline.cleaning.rotten_tomatoes import clean_rotten_tomatoes
from movies_pipeline.cleaning.the_numbers import clean_the_numbers
from movies_pipeline.cleaning.tmdb import clean_tmdb

# ---------------------------------------------------------
# TMDB
# ---------------------------------------------------------


def test_clean_tmdb():
    raw = pd.DataFrame(
        {
            "tmdb_id": [1, 2, 3],
            "title": ["Movie A", "Movie A", "Movie B"],
            "original_title": ["Movie A", "Movie A", "Movie B"],
            "release_date": ["2020-01-01", "2020-01-01", "2021-05-10"],
            "genre_ids": ["[28, 12]", "[28, 12]", "[18]"],
            "popularity": [10.0, 20.0, 5.0],
            "vote_average": [7.0, 8.0, 6.0],
            "vote_count": [100, 200, 50],
            "original_language": ["en", "en", "fr"],
        }
    )

    clean = clean_tmdb(raw)

    # Duplicate title/year: keep the one with the highest vote count
    assert len(clean) == 2
    assert clean.loc[0, "tmdb_id"] == 2

    # Check genre parsing and year extraction
    assert clean.loc[0, "genre_ids"] == [28, 12]
    assert clean.loc[0, "release_year"] == 2020

    # Check final schema
    assert "adult" not in clean.columns
    assert len(clean.columns) == 10


def test_clean_tmdb_does_not_modify_raw():
    raw = pd.DataFrame(
        {
            "tmdb_id": [1],
            "title": ["Movie A"],
            "original_title": ["Movie A"],
            "release_date": ["2020-01-01"],
            "genre_ids": ["[28]"],
            "popularity": [10.0],
            "vote_average": [7.0],
            "vote_count": [100],
            "original_language": ["en"],
        }
    )

    original = raw.copy(deep=True)

    clean_tmdb(raw)

    pd.testing.assert_frame_equal(raw, original)


# ---------------------------------------------------------
# THE NUMBERS
# ---------------------------------------------------------


def test_clean_the_numbers():
    raw = pd.DataFrame(
        {
            "rank": [1, 2],
            "title": ["Movie A", "Movie B"],
            "title_url": ["Movie A (2020)", "Movie B (2021)"],
            "url": ["https://example.com/a", "https://example.com/b"],
            "domestic_box_office": ["$100,000", "$200,000"],
            "international_box_office": ["$50,000", "$80,000"],
            "worldwide_box_office": ["$150,000", "$280,000"],
            "domestic_share": ["66.7%", "71.4%"],
        }
    )

    clean = clean_the_numbers(raw)

    assert len(clean) == 2
    assert clean.loc[0, "title"] == "Movie A"
    assert clean.loc[0, "year"] == 2020
    assert clean.loc[0, "worldwide_box_office"] == 150000
    assert clean.loc[0, "domestic_share"] == pytest.approx(66.7)

    assert clean["year"].dtype == "int64"
    assert len(clean.columns) == 8


def test_clean_the_numbers_keeps_the_latest_figures_of_a_movie_collected_twice():
    # The site renamed the page of "Movie A": same movie, two addresses.
    raw = pd.DataFrame(
        {
            "rank": [1, 2, 1],
            "title": ["Movie A", "Movie B", "Movie A"],
            "title_url": ["Movie A (2020)", "Movie B (2020)", "Movie A! (2020)"],
            "url": ["https://example.com/old-a", "https://example.com/b", "https://example.com/a"],
            "domestic_box_office": ["$100,000", "$200,000", "$120,000"],
            "international_box_office": ["$50,000", "$80,000", "$60,000"],
            "worldwide_box_office": ["$150,000", "$280,000", "$180,000"],
            "domestic_share": ["66.7%", "71.4%", "66.7%"],
        }
    )

    clean = clean_the_numbers(raw)

    assert clean["title"].tolist() == ["Movie B", "Movie A!"]
    assert clean["worldwide_box_office"].tolist() == [280000, 180000]


def test_clean_the_numbers_does_not_modify_raw():
    raw = pd.DataFrame(
        {
            "rank": [1],
            "title": ["Movie A"],
            "title_url": ["Movie A (2020)"],
            "url": ["https://example.com/a"],
            "domestic_box_office": ["$100,000"],
            "international_box_office": ["$50,000"],
            "worldwide_box_office": ["$150,000"],
            "domestic_share": ["66.7%"],
        }
    )

    original = raw.copy(deep=True)

    clean_the_numbers(raw)

    pd.testing.assert_frame_equal(raw, original)


# ---------------------------------------------------------
# ROTTEN TOMATOES
# ---------------------------------------------------------


def test_clean_rotten_tomatoes():
    raw = pd.DataFrame(
        {
            "Title": ["Movie A", "Movie B"],
            "Audience score": ["90%", "80%"],
            "Critics reviews": ["100 Reviews", "50 Reviews"],
            "Critics score": ["95%", "85%"],
            "Audience reviews": [
                "1,000+ Verified Ratings",
                "Fewer than 50 Ratings",
            ],
            "Release Date (Theaters)": [
                "Apr 26, 2019, Wide",
                "Jul 10, 2020, Limited",
            ],
            "Genre": ["Action", "Drama"],
            "Director": ["Director A", "Director B"],
            "Original Language": ["English", "French"],
            "Runtime": ["2h 10m", "1h 30m"],
            "Summary": ["Summary A", "Summary B"],
        }
    )

    clean = clean_rotten_tomatoes(raw)

    assert len(clean) == 2

    # Scores and review counts
    assert clean.loc[0, "critic_score_percentage"] == 95
    assert clean.loc[0, "audience_score_percentage"] == 90
    assert clean.loc[0, "critic_reviews_count"] == 100

    # Audience review information
    assert clean.loc[0, "is_audience_rating_verified"]
    assert clean.loc[0, "audience_rating_count"] == 1000
    assert not clean.loc[1, "is_audience_rating_verified"]
    assert clean.loc[1, "audience_rating_count"] == 50

    # Release date
    assert clean.loc[0, "release_date_theaters_year"] == 2019
    assert clean.loc[0, "release_date_theaters_month"] == 4
    assert clean.loc[0, "release_date_theaters_day"] == 26

    # Runtime
    assert clean.loc[0, "runtime_hour"] == 2
    assert clean.loc[0, "runtime_minutes"] == 10

    assert len(clean.columns) == 15


def test_clean_rotten_tomatoes_keeps_one_row_per_normalized_title_and_year():
    row = {
        "Audience score": "90%",
        "Critics reviews": "100 Reviews",
        "Critics score": "95%",
        "Audience reviews": "1,000+ Verified Ratings",
        "Release Date (Theaters)": "Oct 4, 2019, Wide",
        "Genre": "Drama",
        "Director": "Director A",
        "Original Language": "English",
        "Runtime": "2h 2m",
        "Summary": "Summary",
    }
    raw = pd.DataFrame(
        [
            {"Title": "Joker", **row},
            {"Title": "JOKER", **row},
            {"Title": "Joker", **row, "Release Date (Theaters)": "Feb 27, 1989"},
        ]
    )

    clean = clean_rotten_tomatoes(raw)

    assert clean["title"].tolist() == ["Joker", "Joker"]
    assert clean["release_date_theaters_year"].tolist() == [2019, 1989]


def test_clean_rotten_tomatoes_does_not_modify_raw():
    raw = pd.DataFrame(
        {
            "Title": ["Movie A"],
            "Audience score": ["90%"],
            "Critics reviews": ["100 Reviews"],
            "Critics score": ["95%"],
            "Audience reviews": ["1,000+ Verified Ratings"],
            "Release Date (Theaters)": ["Apr 26, 2019, Wide"],
            "Genre": ["Action"],
            "Director": ["Director A"],
            "Original Language": ["English"],
            "Runtime": ["2h 10m"],
            "Summary": ["Summary A"],
        }
    )

    original = raw.copy(deep=True)

    clean_rotten_tomatoes(raw)

    pd.testing.assert_frame_equal(raw, original)


# ---------------------------------------------------------
# VALIDATION
# ---------------------------------------------------------


def test_tmdb_rejects_missing_columns():
    raw = pd.DataFrame({"title": ["Movie A"]})

    with pytest.raises(ValueError):
        clean_tmdb(raw)


def test_the_numbers_rejects_missing_columns():
    raw = pd.DataFrame({"title": ["Movie A"]})

    with pytest.raises(ValueError):
        clean_the_numbers(raw)


def test_rotten_tomatoes_rejects_missing_columns():
    raw = pd.DataFrame({"Title": ["Movie A"]})

    with pytest.raises(ValueError):
        clean_rotten_tomatoes(raw)
