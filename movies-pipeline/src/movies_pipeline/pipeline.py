"""Orchestrate the movie data cleaning pipeline."""

import logging

import pandas as pd

from movies_pipeline.cleaning.rotten_tomatoes import clean_rotten_tomatoes
from movies_pipeline.cleaning.the_numbers import clean_the_numbers
from movies_pipeline.cleaning.tmdb import clean_tmdb
from movies_pipeline.config import load_config

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)


def process_source(name, raw_path, output_path, cleaning_function):
    """Read, clean, validate and save one source."""

    logger.info("Starting %s processing", name)

    # 1. Read raw data
    if not raw_path.exists():
        raise FileNotFoundError(f"Raw file not found: {raw_path}")

    raw_df = pd.read_csv(raw_path)
    logger.info("%s: loaded %s raw rows", name, len(raw_df))

    # 2. Clean data
    cleaned_df = cleaning_function(raw_df)
    logger.info("%s: %s rows after cleaning", name, len(cleaned_df))

    # 3. Basic validation
    if cleaned_df.empty:
        raise ValueError(f"{name}: cleaned dataset is empty")

    if not cleaned_df.columns.is_unique:
        raise ValueError(f"{name}: duplicate column names detected")

    # 4. Save cleaned data
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cleaned_df.to_csv(output_path, index=False)

    logger.info("%s: saved to %s", name, output_path)

    return cleaned_df


def run_pipeline():
    """Execute the cleaning pipeline for all sources."""

    logger.info("Starting movie data pipeline")

    config = load_config()

    sources = [
        (
            "TMDB",
            "tmdb",
            clean_tmdb,
        ),
        (
            "The Numbers",
            "the_numbers",
            clean_the_numbers,
        ),
        (
            "Rotten Tomatoes",
            "rotten_tomatoes",
            clean_rotten_tomatoes,
        ),
    ]

    results = {}

    for name, source_key, cleaning_function in sources:
        raw_path = config.paths.raw_files[source_key]
        output_path = config.paths.processed_files[source_key]

        results[source_key] = process_source(
            name=name,
            raw_path=raw_path,
            output_path=output_path,
            cleaning_function=cleaning_function,
        )

    logger.info("All sources processed successfully")

    return results


if __name__ == "__main__":
    run_pipeline()
