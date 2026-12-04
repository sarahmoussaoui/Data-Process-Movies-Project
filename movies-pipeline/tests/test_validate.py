"""Tests for the pandera schemas: valid data is accepted, each kind of problem is rejected."""

import pandas as pd
import pandera.errors
import pytest

from movies_pipeline.validate import duplicated_movies, validate_master, validate_raw

# ---------------------------------------------------------
# Raw schemas
# ---------------------------------------------------------


@pytest.mark.parametrize("source", ["tmdb", "the_numbers", "rotten_tomatoes"])
def test_frozen_raw_data_is_valid(frozen_raw, source):
    validate_raw(frozen_raw[source], source)


def test_raw_tmdb_rejects_an_impossible_rating(frozen_raw):
    raw = frozen_raw["tmdb"].head(50).copy()
    raw.loc[3, "vote_average"] = 11.0

    with pytest.raises(pandera.errors.SchemaErrors):
        validate_raw(raw, "tmdb")


def test_raw_tmdb_rejects_a_missing_column(frozen_raw):
    raw = frozen_raw["tmdb"].head(50).drop(columns=["release_date"])

    with pytest.raises(pandera.errors.SchemaErrors):
        validate_raw(raw, "tmdb")


def test_raw_the_numbers_rejects_a_badly_formatted_amount(frozen_raw):
    raw = frozen_raw["the_numbers"].head(50).copy()
    raw.loc[0, "worldwide_box_office"] = "2.7 billion"

    with pytest.raises(pandera.errors.SchemaErrors):
        validate_raw(raw, "the_numbers")


def test_raw_rotten_tomatoes_rejects_a_scrape_that_found_almost_no_page(frozen_raw):
    raw = frozen_raw["rotten_tomatoes"].head(200).copy()
    raw.loc[10:, "Title"] = pd.NA  # only 10 rows out of 200 keep a title

    with pytest.raises(pandera.errors.SchemaErrors):
        validate_raw(raw, "rotten_tomatoes")


# ---------------------------------------------------------
# Master schema
# ---------------------------------------------------------


def test_frozen_master_is_valid(frozen_master):
    validate_master(frozen_master)


def test_master_rejects_a_duplicated_movie(frozen_master):
    master = pd.concat([frozen_master, frozen_master.head(1)], ignore_index=True)
    master["master_id"] = master.index

    with pytest.raises(pandera.errors.SchemaErrors) as error:
        validate_master(master)

    assert "no duplicate movie" in str(error.value)


def test_duplicated_movies_lists_the_rows_in_conflict(frozen_master):
    assert duplicated_movies(frozen_master).empty

    master = pd.concat([frozen_master, frozen_master.head(1)], ignore_index=True)

    duplicates = duplicated_movies(master)
    assert len(duplicates) == 2
    assert duplicates["title"].nunique() == 1


def test_master_rejects_a_score_out_of_range(frozen_master):
    master = frozen_master.copy()
    row = master["rotten_critic_score_percentage"].first_valid_index()
    master.loc[row, "rotten_critic_score_percentage"] = 150

    with pytest.raises(pandera.errors.SchemaErrors):
        validate_master(master)


def test_master_rejects_an_unknown_column(frozen_master):
    master = frozen_master.assign(surprise=1)

    with pytest.raises(pandera.errors.SchemaErrors):
        validate_master(master)


def test_master_rejects_a_wrong_number_of_sources(frozen_master):
    master = frozen_master.copy()
    master.loc[0, "n_sources"] = 3 if master.loc[0, "n_sources"] != 3 else 1

    with pytest.raises(pandera.errors.SchemaErrors):
        validate_master(master)
