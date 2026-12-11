"""Watch the data: is it fresh, is every source still answering, what is missing?

Every live run (--source api) adds one line to data/raw/collection_log.csv: when it ran,
what each source answered and how many rows it gave. The checks below read that log.
A website that changes or blocks automated visits raises no error in the analysis: the
tables still load, but they silently stop moving. These checks are what makes it visible.
"""

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from movies_pipeline.config import load_config

LOG_FILE = "collection_log.csv"
SOURCES = ["tmdb", "the_numbers", "rotten_tomatoes"]
SOURCE_NAMES = {
    "tmdb": "TMDB",
    "the_numbers": "The Numbers",
    "rotten_tomatoes": "Rotten Tomatoes",
}

# Columns of the analysis table that come from one source: name -> (flag, columns).
SOURCE_COLUMNS = {
    "TMDB": ("in_tmdb", ["release_date", "popularity", "vote_average", "vote_count"]),
    "The Numbers": (
        "in_numbers",
        [
            "rank",
            "domestic_box_office",
            "international_box_office",
            "worldwide_box_office",
            "domestic_share",
        ],
    ),
    "Rotten Tomatoes": (
        "in_rotten",
        [
            "genre",
            "director",
            "original_language",
            "summary",
            "critic_reviews_count",
            "critic_score_percentage",
            "audience_score_percentage",
            "is_audience_rating_verified",
            "audience_rating_count",
            "release_date_theaters_month",
            "runtime_hour",
            "runtime_minutes",
        ],
    ),
}


def max_age_hours() -> float:
    """Age, in hours, above which a collection is called stale ([monitoring] in config.toml)."""
    return float(load_config().monitoring["max_age_hours"])


# ---------------------------------------------------------
# The collection log
# ---------------------------------------------------------


def run_record(
    collected: dict[str, dict],
    cleaned: dict[str, pd.DataFrame],
    master: pd.DataFrame,
    now: datetime,
) -> dict:
    """Build the log line of one live run.

    collected is the summary returned by ingest.collect; cleaned and master are the tables
    the run produced.
    """
    return {
        "run_at": now.astimezone(UTC).isoformat(timespec="seconds"),
        "tmdb_status": collected["tmdb"]["status"],
        "tmdb_downloaded": collected["tmdb"]["downloaded"],
        "the_numbers_status": collected["the_numbers"]["status"],
        "the_numbers_downloaded": collected["the_numbers"]["downloaded"],
        "rotten_tomatoes_status": collected["rotten_tomatoes"]["status"],
        "rotten_tomatoes_looked_up": collected["rotten_tomatoes"]["looked_up"],
        "rotten_tomatoes_found": collected["rotten_tomatoes"]["found"],
        "tmdb_rows": len(cleaned["tmdb"]),
        "the_numbers_rows": len(cleaned["the_numbers"]),
        "rotten_tomatoes_rows": len(cleaned["rotten_tomatoes"]),
        "master_rows": len(master),
        "movies_in_all_sources": int((master["n_sources"] == 3).sum()),
    }


def read_log(data_dir: Path) -> pd.DataFrame:
    """Read the collection log, oldest run first. Empty when no live run was recorded yet."""
    path = Path(data_dir) / "raw" / LOG_FILE
    if not path.exists():
        return pd.DataFrame(columns=["run_at"])
    log = pd.read_csv(path)
    log["run_at"] = pd.to_datetime(log["run_at"], utc=True)
    return log.sort_values("run_at").reset_index(drop=True)


def append_run(data_dir: Path, record: dict) -> None:
    """Add one line to the collection log."""
    path = Path(data_dir) / "raw" / LOG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([record]).to_csv(path, mode="a", header=not path.exists(), index=False)


# ---------------------------------------------------------
# Checks
# ---------------------------------------------------------


def _age_hours(moment: pd.Timestamp, now: datetime) -> float:
    return round((pd.Timestamp(now) - moment).total_seconds() / 3600, 1)


def freshness(log: pd.DataFrame, now: datetime | None = None, limit: float | None = None) -> dict:
    """Age of the last recorded live run, in hours. Not ok when older than the limit.

    With an empty log there is no last run: the result is not ok.
    """
    now = now or datetime.now(UTC)
    limit = max_age_hours() if limit is None else limit
    if log.empty:
        return {"last_run": None, "age_hours": None, "ok": False}
    last = log["run_at"].max()
    age = _age_hours(last, now)
    return {"last_run": last.isoformat(timespec="seconds"), "age_hours": age, "ok": age <= limit}


def source_freshness(
    log: pd.DataFrame, now: datetime | None = None, limit: float | None = None
) -> pd.DataFrame:
    """For each source, the last run in which it answered, and the age of that run.

    A source that was refused, or left out of live_sources, does not count as answering:
    its data gets older even though the pipeline keeps running.
    """
    now = now or datetime.now(UTC)
    limit = max_age_hours() if limit is None else limit
    rows = []
    for source in SOURCES:
        answered = log[log[f"{source}_status"] == "ok"] if not log.empty else log
        if answered.empty:
            rows.append({"source": source, "last_answer": None, "age_hours": None, "ok": False})
            continue
        last = answered["run_at"].max()
        age = _age_hours(last, now)
        rows.append(
            {
                "source": source,
                "last_answer": last.isoformat(timespec="seconds"),
                "age_hours": age,
                "ok": age <= limit,
            }
        )
    return pd.DataFrame(rows).set_index("source")


def completeness(log: pd.DataFrame) -> dict:
    """What the last run downloaded from each source, and whether a source came back empty.

    A scraper that returns 0 rows without raising an error is the most likely failure of
    this project (a page whose layout changed). TMDB and The Numbers must give rows every
    time they answer. Rotten Tomatoes may legitimately give none, once every movie has
    been looked up.
    """
    if log.empty:
        return {
            "tmdb": None,
            "the_numbers": None,
            "rotten_tomatoes": None,
            "empty": [],
            "ok": False,
        }
    last = log.iloc[-1]
    empty = [
        source
        for source in ("tmdb", "the_numbers")
        if last[f"{source}_status"] == "ok" and int(last[f"{source}_downloaded"]) == 0
    ]
    return {
        "tmdb": int(last["tmdb_downloaded"]),
        "the_numbers": int(last["the_numbers_downloaded"]),
        "rotten_tomatoes": int(last["rotten_tomatoes_found"]),
        "empty": empty,
        "ok": not empty,
    }


def missing_values(table: pd.DataFrame) -> pd.DataFrame:
    """Share of missing values (in %) of each column, among the movies of its source.

    A box-office column is only expected for the movies found in The Numbers, so it is
    measured on those movies, not on the whole table.
    """
    rows = []
    for source, (flag, columns) in SOURCE_COLUMNS.items():
        movies = table[table[flag]]
        for column in columns:
            missing = int(movies[column].isna().sum())
            rows.append(
                {
                    "column": column,
                    "source": source,
                    "movies": len(movies),
                    "missing": missing,
                    "missing_share": round(100 * missing / len(movies), 2) if len(movies) else None,
                }
            )
    return pd.DataFrame(rows).set_index("column")
