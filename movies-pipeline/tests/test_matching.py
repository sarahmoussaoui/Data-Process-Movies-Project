"""Tests for title normalization, one-to-one matching and the master table."""

import pandas as pd

from movies_pipeline.matching.master import (
    build_analysis_table,
    build_master,
    match_one_to_one,
)
from movies_pipeline.matching.normalize import normalize_title

# ---------------------------------------------------------
# normalize_title
# ---------------------------------------------------------


def test_normalize_title_removes_accents_case_and_punctuation():
    assert normalize_title("Amélie") == "amelie"
    assert normalize_title("The Avengers: Endgame!") == "the avengers endgame"
    assert normalize_title("  Spider-Man:   Far From Home ") == "spiderman far from home"


def test_normalize_title_keeps_digits():
    assert normalize_title("1917") == "1917"
    assert normalize_title("Toy Story 3") != normalize_title("Toy Story 4")


def test_normalize_title_without_latin_characters_is_empty():
    assert normalize_title("기생충") == ""


# ---------------------------------------------------------
# match_one_to_one
# ---------------------------------------------------------


def match(left, right, threshold=100):
    """left, right: lists of (normalized title, year)."""
    left = pd.DataFrame(left, columns=["title", "year"])
    right = pd.DataFrame(right, columns=["title", "year"])
    return match_one_to_one(left["title"], left["year"], right["title"], right["year"], threshold)


def test_match_requires_the_same_year():
    pairs = match([("dune", 2021)], [("dune", 2022)])
    assert len(pairs) == 0


def test_match_is_one_to_one():
    pairs = match([("alone", 2020), ("alone", 2020)], [("alone", 2020)])
    assert len(pairs) == 1


def test_match_ignores_empty_titles_and_missing_years():
    pairs = match([("", 2020), ("dune", None)], [("", 2020), ("dune", 2021)])
    assert len(pairs) == 0


def test_match_threshold_100_rejects_close_titles():
    assert len(match([("the bride", 2026)], [("the bridge", 2026)], threshold=100)) == 0
    assert len(match([("the bride", 2026)], [("the bridge", 2026)], threshold=80)) == 1


# ---------------------------------------------------------
# build_master
# ---------------------------------------------------------


def small_sources():
    tmdb = pd.DataFrame(
        {
            "tmdb_id": [1, 2, 3],
            "title": ["Dune", "Amélie 2", "Only TMDB"],
            "original_title": ["Dune", "Amélie 2", "Only TMDB"],
            "release_date": ["2021-09-15", "2022-01-01", "2023-01-01"],
            "release_year": [2021, 2022, 2023],
            "genre_ids": [[878], [35], [18]],
            "popularity": [90.0, 5.0, 1.0],
            "vote_average": [7.8, 6.0, 5.0],
            "vote_count": [1000, 10, 0],
            "original_language": ["en", "fr", "en"],
        }
    )
    numbers = pd.DataFrame(
        {
            "rank": [1, 2],
            "title": ["Dune", "Only Numbers"],
            "year": [2021, 2021],
            "domestic_box_office": [100, 10],
            "international_box_office": [300, 5],
            "worldwide_box_office": [400, 15],
            "domestic_share": [25.0, 66.7],
            "url": ["https://example.com/dune", "https://example.com/only"],
        }
    )
    rotten = pd.DataFrame(
        {
            "title": ["DUNE", "Amelie 2", "Only Numbers", "Only Rotten"],
            "genre": ["Sci-Fi", "Comedy", "Drama", "Drama"],
            "critic_score_percentage": [83, 70, 50, 40],
            "audience_score_percentage": [90, 60, 55, 45],
            "release_date_theaters_year": [2021, 2022, 2021, 2020],
            "release_date_theaters_month": [10, 1, 5, 3],
            "release_date_theaters_day": [22, 1, 5, 3],
        }
    )
    return tmdb, numbers, rotten


def test_build_master_keeps_every_movie_exactly_once():
    master = build_master(*small_sources())

    # 3 TMDB + 1 Numbers-only + 1 Rotten-only
    assert len(master) == 5
    assert master["in_tmdb"].sum() == 3
    assert master["in_numbers"].sum() == 2
    assert master["in_rotten"].sum() == 4
    assert master["master_id"].is_unique


def test_build_master_flags_the_sources_of_each_movie():
    master = build_master(*small_sources()).set_index("title")

    assert master.loc["Dune", "n_sources"] == 3
    assert master.loc["Amélie 2", "n_sources"] == 2  # matched to "Amelie 2" on Rotten Tomatoes
    assert master.loc["Only Numbers", "n_sources"] == 2  # Numbers row matched to Rotten in step 2
    assert master.loc["Only TMDB", "n_sources"] == 1
    assert master.loc["Only Rotten", "n_sources"] == 1
    assert master.loc["Dune", "numbers_worldwide_box_office"] == 400
    assert master.loc["Dune", "rotten_critic_score_percentage"] == 83


def test_build_master_does_not_modify_its_inputs():
    tmdb, numbers, rotten = small_sources()
    originals = [frame.copy(deep=True) for frame in (tmdb, numbers, rotten)]

    build_master(tmdb, numbers, rotten)

    for frame, original in zip((tmdb, numbers, rotten), originals, strict=True):
        pd.testing.assert_frame_equal(frame, original)


def test_build_analysis_table_removes_prefixes_and_technical_columns():
    table = build_analysis_table(build_master(*small_sources()))

    assert "master_id" not in table.columns
    assert not any(column.startswith(("tmdb_", "numbers_", "rotten_")) for column in table.columns)
    assert {"title", "year", "n_sources", "worldwide_box_office", "vote_average"} <= set(
        table.columns
    )
