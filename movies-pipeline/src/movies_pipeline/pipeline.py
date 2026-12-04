"""Run the whole pipeline with one command:

python -m movies_pipeline.pipeline --source frozen

ingest -> validate -> clean -> merge -> validate -> save
"""

import argparse
import logging
import sys
from pathlib import Path

import pandera.errors

from movies_pipeline import ingest, validate
from movies_pipeline.cleaning.rotten_tomatoes import clean_rotten_tomatoes
from movies_pipeline.cleaning.the_numbers import clean_the_numbers
from movies_pipeline.cleaning.tmdb import clean_tmdb
from movies_pipeline.config import load_config
from movies_pipeline.matching.master import DEFAULT_THRESHOLD, build_analysis_table, build_master

logger = logging.getLogger("movies_pipeline")

CLEANERS = {
    "tmdb": clean_tmdb,
    "the_numbers": clean_the_numbers,
    "rotten_tomatoes": clean_rotten_tomatoes,
}

MASTER_NAME = "master_dataset.csv"
ANALYSIS_NAME = "df_for_analysis.csv"


def run(source: str, data_dir: Path, threshold: float = DEFAULT_THRESHOLD) -> Path:
    """Ingest, validate, clean, merge, validate again, save. Returns the path of the master file."""
    data_dir = Path(data_dir)

    # 1. Ingest
    if source == "frozen":
        raw = ingest.load_frozen(data_dir)
    else:
        raise ValueError(f"Unknown source {source!r}: use 'frozen'")
    logger.info(
        "ingest: %d TMDB rows, %d The Numbers rows, %d Rotten Tomatoes rows (source=%s)",
        len(raw["tmdb"]),
        len(raw["the_numbers"]),
        len(raw["rotten_tomatoes"]),
        source,
    )

    # 2. Validate the raw data
    for name, table in raw.items():
        validate.validate_raw(table, name)
    logger.info("validate: the three raw sources are valid")

    # 3. Clean each source
    cleaned = {name: CLEANERS[name](table) for name, table in raw.items()}
    logger.info(
        "clean: %d TMDB rows, %d The Numbers rows, %d Rotten Tomatoes rows",
        len(cleaned["tmdb"]),
        len(cleaned["the_numbers"]),
        len(cleaned["rotten_tomatoes"]),
    )

    # 4. Merge the three sources
    master = build_master(
        cleaned["tmdb"], cleaned["the_numbers"], cleaned["rotten_tomatoes"], threshold=threshold
    )
    logger.info(
        "merge: %d movies, %d found in two sources, %d found in all three",
        len(master),
        (master["n_sources"] == 2).sum(),
        (master["n_sources"] == 3).sum(),
    )

    # 5. Validate the master table
    validate.validate_master(master)
    logger.info("validate: the master table is valid")

    # 6. Save. Nothing is written before this point, so a failed run leaves no partial output.
    processed_dir = data_dir / "processed"
    merged_dir = data_dir / "merged"
    processed_dir.mkdir(parents=True, exist_ok=True)
    merged_dir.mkdir(parents=True, exist_ok=True)

    for name, table in cleaned.items():
        table.to_csv(processed_dir / f"{name}_cleaned.csv", index=False)
    master_path = merged_dir / MASTER_NAME
    master.to_csv(master_path, index=False)
    build_analysis_table(master).to_csv(merged_dir / ANALYSIS_NAME, index=False)
    logger.info("save: %d rows written to %s", len(master), master_path)

    return master_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the master movie table.")
    parser.add_argument("--source", choices=["frozen"], default="frozen")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = load_config()
    try:
        run(args.source, config.data_dir, threshold=config.similarity_threshold)
    except pandera.errors.SchemaErrors as error:
        problems = error.failure_cases[["column", "check", "failure_case"]]
        logger.error(
            "validation failed, nothing was saved. %d problem(s), first ones:\n%s",
            len(problems),
            problems.head(10).to_string(index=False),
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
