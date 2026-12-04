"""Regression test: the new code reproduces the master table of the original project.

It runs on the frozen copy in data/frozen (see conftest.py). The expected numbers below are
those of the original project; update them only when the frozen copy itself is replaced.
"""

from movies_pipeline.matching.master import build_analysis_table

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


def test_master_has_the_same_size_as_the_original(frozen_master):
    assert len(frozen_master) == EXPECTED_ROWS


def test_master_has_the_same_source_combinations_as_the_original(frozen_master):
    combinations = frozen_master.groupby(["in_tmdb", "in_numbers", "in_rotten"]).size().to_dict()
    assert combinations == EXPECTED_SOURCE_COMBINATIONS


def test_master_has_no_duplicate_movie(frozen_master):
    comparable = frozen_master[frozen_master["title_normalized"] != ""]
    assert not comparable.duplicated(subset=["title_normalized", "year"]).any()


def test_analysis_table_has_one_row_per_master_row(frozen_master):
    table = build_analysis_table(frozen_master)
    assert len(table) == EXPECTED_ROWS
    assert table.shape[1] == 27
