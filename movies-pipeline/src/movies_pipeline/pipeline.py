"""Run the whole pipeline with one command:

python -m movies_pipeline.pipeline --source frozen
python -m movies_pipeline.pipeline --source api
python -m movies_pipeline.pipeline --source raw

ingest -> validate -> clean -> merge -> validate -> save
"""

import argparse
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandera.errors

from movies_pipeline import ingest, monitoring, validate
from movies_pipeline.cleaning.rotten_tomatoes import clean_rotten_tomatoes
from movies_pipeline.cleaning.the_numbers import clean_the_numbers
from movies_pipeline.cleaning.tmdb import clean_tmdb
from movies_pipeline.config import Config, load_config
from movies_pipeline.matching.master import build_analysis_table, build_master
from movies_pipeline.sources.http import SourceError

logger = logging.getLogger("movies_pipeline")

CLEANERS = {
    "tmdb": clean_tmdb,
    "the_numbers": clean_the_numbers,
    "rotten_tomatoes": clean_rotten_tomatoes,
}

MASTER_NAME = "master_dataset.csv"
ANALYSIS_NAME = "df_for_analysis.csv"


def run(
    source: str,
    data_dir: Path,
    config: Config | None = None,
    tmdb_pages: int | None = None,
    rt_requests: int | None = None,
    now: datetime | None = None,
) -> Path:
    """Ingest, validate, clean, merge, validate again, save. Returns the path of the master file.

    source "frozen" reads the dated copy in data/frozen.
    source "api" asks the live sources for new data and adds it to what is in data/raw.
    source "raw" reads what the live runs collected in data/raw, without contacting any site.
    now is the time written in the collection log (the current time when not given).
    """
    data_dir = Path(data_dir)
    config = config or load_config()

    # 1. Ingest
    collected = None
    if source == "frozen":
        raw, attempts = ingest.load_frozen(data_dir), None
    elif source == "api":
        raw, attempts, collected = ingest.collect(data_dir, config, tmdb_pages, rt_requests)
    elif source == "raw":
        raw, attempts = ingest.load_collected(data_dir)
    else:
        raise ValueError(f"Unknown source {source!r}: use 'frozen', 'api' or 'raw'")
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
    if source == "api":
        # Valid raw data is kept even if a later stage fails: it took time to collect.
        ingest.save_collected(data_dir, raw, attempts)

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
        cleaned["tmdb"],
        cleaned["the_numbers"],
        cleaned["rotten_tomatoes"],
        threshold=config.similarity_threshold,
    )
    logger.info(
        "merge: %d movies, %d found in two sources, %d found in all three",
        len(master),
        (master["n_sources"] == 2).sum(),
        (master["n_sources"] == 3).sum(),
    )

    # 5. Validate the master table
    duplicates = validate.duplicated_movies(master)
    if not duplicates.empty:
        logger.error(
            "merge: %d rows share a title and a year with another row, first ones:\n%s",
            len(duplicates),
            duplicates.head(20).to_string(index=False),
        )
    validate.validate_master(master)
    logger.info("validate: the master table is valid")

    # 6. Save. No output table is written before this point, so a failed run leaves the
    #    previous tables untouched.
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

    # A live run that reached this point is recorded: the monitoring reads this log.
    if collected is not None:
        monitoring.append_run(
            data_dir, monitoring.run_record(collected, cleaned, master, now or datetime.now(UTC))
        )

    return master_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the master movie table.")
    parser.add_argument("--source", choices=["frozen", "api", "raw"], default="frozen")
    parser.add_argument(
        "--tmdb-pages",
        type=int,
        default=None,
        help="TMDB pages to read per year when --source api (default: the value in config.toml)",
    )
    parser.add_argument(
        "--rt-requests",
        type=int,
        default=None,
        help="Rotten Tomatoes requests when --source api (default: the value in config.toml)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = load_config()
    try:
        run(args.source, config.data_dir, config, args.tmdb_pages, args.rt_requests)
    except pandera.errors.SchemaErrors as error:
        problems = error.failure_cases[["column", "check", "failure_case"]]
        logger.error(
            "validation failed, no output table was written. %d problem(s), first ones:\n%s",
            len(problems),
            problems.head(10).to_string(index=False),
        )
        sys.exit(1)
    except SourceError as error:
        logger.error("collection failed, no output table was written: %s", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
