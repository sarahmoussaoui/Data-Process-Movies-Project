"""Step 1 of the pipeline: get the raw data of the three sources.

Two ways:
- load_frozen: read the dated copy stored with the project (no internet needed);
- collect: ask the live sources for new data and add it to what was collected before.
"""

import io
import logging
from pathlib import Path

import pandas as pd

from movies_pipeline import validate
from movies_pipeline.cleaning.rotten_tomatoes import clean_rotten_tomatoes
from movies_pipeline.cleaning.tmdb import clean_tmdb
from movies_pipeline.config import Config
from movies_pipeline.sources.http import SourceError
from movies_pipeline.sources.rotten_tomatoes import (
    ATTEMPT_COLUMNS,
    fetch_rotten_tomatoes,
    select_candidates,
)
from movies_pipeline.sources.the_numbers import fetch_the_numbers
from movies_pipeline.sources.tmdb import fetch_tmdb, read_api_key

logger = logging.getLogger("movies_pipeline")

# Dated copy of what was collected from the three sources. It is committed to Git, so the
# rest of the project always runs, even when a site is down or blocks automated access.
FROZEN_FILES = {
    "tmdb": "tmdb_raw_2019_2026.csv",
    "the_numbers": "the_numbers_worldwide_all_years.csv",
    "rotten_tomatoes": "rotten_tomatoes_raw.csv",
}

# Rotten Tomatoes look-ups already made (found or not), so they are not repeated.
ATTEMPTS_FILE = "rotten_tomatoes_attempts.csv"


def load_frozen(data_dir: Path) -> dict[str, pd.DataFrame]:
    """Read the frozen copy. Works without internet."""
    frozen = Path(data_dir) / "frozen"
    return {
        source: pd.read_csv(frozen / name, low_memory=False)
        for source, name in FROZEN_FILES.items()
    }


def load_collected(data_dir: Path) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Read what was collected so far: data/raw when it exists, otherwise the frozen copy.

    Returns the three raw tables and the table of Rotten Tomatoes look-ups.
    """
    data_dir = Path(data_dir)
    raw = {}
    for source, name in FROZEN_FILES.items():
        collected = data_dir / "raw" / name
        path = collected if collected.exists() else data_dir / "frozen" / name
        raw[source] = pd.read_csv(path, low_memory=False)

    attempts_path = data_dir / "raw" / ATTEMPTS_FILE
    if attempts_path.exists():
        attempts = pd.read_csv(attempts_path)
    else:
        attempts = pd.DataFrame(columns=ATTEMPT_COLUMNS)
    return raw, attempts


def save_collected(data_dir: Path, raw: dict[str, pd.DataFrame], attempts: pd.DataFrame) -> None:
    """Write the raw tables and the look-ups to data/raw, for the next run."""
    raw_dir = Path(data_dir) / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    for source, name in FROZEN_FILES.items():
        raw[source].to_csv(raw_dir / name, index=False)
    attempts.to_csv(raw_dir / ATTEMPTS_FILE, index=False)


def as_read_from_csv(table: pd.DataFrame) -> pd.DataFrame:
    """Give freshly downloaded rows the same types as rows read from a CSV file.

    For example a list of genre ids becomes the text "[28, 12]", as in the stored files.
    """
    if table.empty:
        return table
    return pd.read_csv(io.StringIO(table.to_csv(index=False)), low_memory=False)


def merge_with_existing(existing: pd.DataFrame, new: pd.DataFrame, key: str) -> pd.DataFrame:
    """Add the new rows to the existing ones. Running it twice changes nothing more.

    When a row with the same key is on both sides, the new one wins (a vote count or a
    box-office figure may have been updated since). Rows without a key are all kept.
    The order is stable: existing rows keep their place, unseen rows go to the end.
    """
    if new.empty:
        return existing.reset_index(drop=True)

    combined = pd.concat([existing, new], ignore_index=True)
    if key not in existing.columns:
        return combined

    has_key = combined[key].notna()
    keyed = combined[has_key]
    first_seen = keyed.drop_duplicates(subset=key, keep="first")[key]
    latest = keyed.drop_duplicates(subset=key, keep="last").set_index(key)
    merged = latest.loc[first_seen].reset_index()

    return pd.concat([combined[~has_key], merged], ignore_index=True)[combined.columns]


def collect(
    data_dir: Path,
    config: Config,
    tmdb_pages: int | None = None,
    rt_requests: int | None = None,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, dict[str, dict]]:
    """Ask the live sources for new data and add it to what was collected before.

    Returns the three raw tables, the table of Rotten Tomatoes look-ups, and a summary of
    what happened for each source: its status ("ok", "refused" or "skipped") and how many
    rows were downloaded. The summary goes to the collection log (see monitoring.py).

    Only the sources listed in live_sources (config.toml) are contacted; the others keep
    their last collected data. Nothing is written here: the caller saves the result once
    it has been validated. tmdb_pages and rt_requests reduce the amount collected.

    TMDB is an API with a key: if it fails, the run fails. The two other sources are
    websites that can refuse automated visits: if one does, a warning is logged, its
    previous data is kept and the run goes on.
    """
    raw, attempts = load_collected(data_dir)
    settings = config.sources
    live = config.live_sources
    collected = {
        "tmdb": {"status": "skipped", "downloaded": 0},
        "the_numbers": {"status": "skipped", "downloaded": 0},
        "rotten_tomatoes": {"status": "skipped", "looked_up": 0, "found": 0},
    }

    # TMDB: every movie listed again replaces its previous version (votes, popularity).
    if "tmdb" in live:
        new = fetch_tmdb(
            config.start_year,
            config.end_year,
            read_api_key(settings["tmdb"]["api_key_env"]),
            settings["tmdb"],
            max_pages=tmdb_pages,
        )
        raw["tmdb"] = merge_with_existing(raw["tmdb"], as_read_from_csv(new), key="tmdb_id")
        collected["tmdb"] = {"status": "ok", "downloaded": len(new)}
        logger.info("collect: %d TMDB rows downloaded, %d in total", len(new), len(raw["tmdb"]))

    # The Numbers is a ranking (the 100 highest-grossing movies of each year), so the lists
    # just downloaded replace the previous ones: a movie that left the ranking leaves the
    # table too. The previous table is only used to avoid visiting known movie pages again.
    if "the_numbers" in live:
        known_titles = dict(
            zip(raw["the_numbers"]["url"], raw["the_numbers"]["title_url"], strict=True)
        )
        previous = len(raw["the_numbers"])
        try:
            new = fetch_the_numbers(
                config.start_year,
                config.end_year,
                settings["the_numbers"],
                known_titles=known_titles,
            )
        except SourceError as error:
            collected["the_numbers"]["status"] = "refused"
            logger.warning("collect: The Numbers not refreshed, previous data kept (%s)", error)
        else:
            raw["the_numbers"] = as_read_from_csv(new)
            collected["the_numbers"] = {"status": "ok", "downloaded": len(new)}
            logger.info("collect: %d The Numbers rows downloaded (%d before)", len(new), previous)

    # Rotten Tomatoes: look up the most voted TMDB movies that are still missing.
    # The choice needs the cleaned TMDB table, so the TMDB data is checked first.
    # (A refusal from the site is handled inside fetch_rotten_tomatoes: it stops early.)
    if "rotten_tomatoes" in live:
        validate.validate_raw(raw["tmdb"], "tmdb")
        rotten = raw["rotten_tomatoes"].dropna(how="all")  # old runs saved empty rows
        candidates = select_candidates(
            clean_tmdb(raw["tmdb"]),
            clean_rotten_tomatoes(rotten),
            attempts,
            settings["rotten_tomatoes"],
        )
        new, new_attempts = fetch_rotten_tomatoes(
            candidates, settings["rotten_tomatoes"], max_requests=rt_requests
        )
        raw["rotten_tomatoes"] = merge_with_existing(rotten, as_read_from_csv(new), key="rt_slug")
        attempts = merge_with_existing(attempts, new_attempts, key="tmdb_id")
        collected["rotten_tomatoes"] = {
            "status": "refused" if new_attempts.attrs.get("refused") else "ok",
            "looked_up": len(new_attempts),
            "found": len(new),
        }
        logger.info(
            "collect: %d Rotten Tomatoes pages found, %d rows in total, %d movies still to look up",
            len(new),
            len(raw["rotten_tomatoes"]),
            len(candidates) - len(new_attempts),
        )

    return raw, attempts, collected
