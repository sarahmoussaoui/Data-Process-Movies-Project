"""Fixtures shared by several test files."""

import pandas as pd
import pytest

from movies_pipeline.cleaning.rotten_tomatoes import clean_rotten_tomatoes
from movies_pipeline.cleaning.the_numbers import clean_the_numbers
from movies_pipeline.cleaning.tmdb import clean_tmdb
from movies_pipeline.config import load_config
from movies_pipeline.matching.master import build_master


@pytest.fixture(scope="session")
def frozen_raw():
    """The three raw tables of the frozen copy, read once for the whole test session."""
    raw_files = load_config().paths.raw_files
    return {source: pd.read_csv(path) for source, path in raw_files.items()}


@pytest.fixture(scope="session")
def frozen_master(frozen_raw):
    """The master table built from the frozen copy. Tests must not modify it: use .copy()."""
    return build_master(
        clean_tmdb(frozen_raw["tmdb"]),
        clean_the_numbers(frozen_raw["the_numbers"]),
        clean_rotten_tomatoes(frozen_raw["rotten_tomatoes"]),
    )
