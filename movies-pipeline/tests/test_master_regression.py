"""Regression test: the new code reproduces the master table of the original project.

It runs on the frozen copy in data/frozen. The expected numbers below are those of the
original project; update them only when the frozen copy itself is replaced.
"""

import pandas as pd
import pytest

from movies_pipeline.cleaning.rotten_tomatoes import clean_rotten_tomatoes
from movies_pipeline.cleaning.the_numbers import clean_the_numbers
from movies_pipeline.cleaning.tmdb import clean_tmdb
from movies_pipeline.config import load_config
from movies_pipeline.matching.master import build_analysis_table, build_master

EXPECTED_ROWS = 78_546

# (in_tmdb, in_numbers, in_rotten) -> number of movies
EXPECTED_SOURCE_COMBINATIONS = {
    (False, False, True): 1635,
    (False, True, False): 193,
    (False, True, True): 4,
    (True, False, False): 74626,
    (True, False, True): 1485,
    (True, True, False): 416,
    (True, True, True): 187,
}


@pytest.fixture(scope="module")
def master():
    raw_files = load_config().paths.raw_files
    tmdb = clean_tmdb(pd.read_csv(raw_files["tmdb"]))
    numbers = clean_the_numbers(pd.read_csv(raw_files["the_numbers"]))
    rotten = clean_rotten_tomatoes(pd.read_csv(raw_files["rotten_tomatoes"]))
    return build_master(tmdb, numbers, rotten)


def test_master_has_the_same_size_as_the_original(master):
    assert len(master) == EXPECTED_ROWS


def test_master_has_the_same_source_combinations_as_the_original(master):
    combinations = master.groupby(["in_tmdb", "in_numbers", "in_rotten"]).size().to_dict()
    assert combinations == EXPECTED_SOURCE_COMBINATIONS


def test_master_has_no_duplicate_movie(master):
    comparable = master[master["title_normalized"] != ""]
    assert not comparable.duplicated(subset=["title_normalized", "year"]).any()


def test_analysis_table_has_one_row_per_master_row(master):
    table = build_analysis_table(master)
    assert len(table) == EXPECTED_ROWS
    assert table.shape[1] == 27
