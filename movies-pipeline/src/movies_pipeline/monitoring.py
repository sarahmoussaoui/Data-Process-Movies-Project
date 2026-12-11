"""Watch the data: is it fresh, is every source still answering, has it drifted?

python -m movies_pipeline.monitoring           write reports/monitoring.html and .json
python -m movies_pipeline.monitoring --check   same, and exit with code 1 if a check fails

Every live run (--source api) adds one line to data/raw/collection_log.csv: when it ran,
what each source answered and how many rows it gave. The checks below read that log.
A website that changes or blocks automated visits raises no error in the analysis: the
tables still load, but they silently stop moving. These checks are what makes it visible.
"""

import argparse
import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from movies_pipeline import ingest, kpis
from movies_pipeline.analysis.common import ANALYSIS_FILE
from movies_pipeline.cleaning.rotten_tomatoes import clean_rotten_tomatoes
from movies_pipeline.cleaning.the_numbers import clean_the_numbers
from movies_pipeline.cleaning.tmdb import clean_tmdb
from movies_pipeline.config import PROJECT_ROOT, Config, load_config
from movies_pipeline.matching.master import build_analysis_table, build_master

logger = logging.getLogger("movies_pipeline")

REPORTS_DIR = PROJECT_ROOT / "reports"
SUMMARY_FILE = "monitoring.json"  # short summary, committed
PAGE_FILE = "monitoring.html"  # full Evidently page, not committed

# Columns behind the key indicators: these are the ones watched for drift.
DRIFT_COLUMNS = [
    "popularity",
    "vote_average",
    "vote_count",
    "worldwide_box_office",
    "domestic_share",
    "critic_score_percentage",
    "audience_score_percentage",
]
# A distance between the two distributions, in standard deviations of the reference:
# larger = more drift. Evidently flags a column above 0.1.
DRIFT_METHOD = "wasserstein"

KPIS = {
    "median_worldwide_box_office": kpis.median_worldwide_box_office,
    "votes_box_office_correlation": kpis.votes_box_office_correlation,
    "critics_audience_agreement": kpis.critics_audience_agreement,
    "median_gap": kpis.median_gap,
    "large_gap_share": kpis.large_gap_share,
}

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


# ---------------------------------------------------------
# Drift: has the table moved away from the reference copy?
# ---------------------------------------------------------


def reference_table(data_dir: Path, config: Config) -> pd.DataFrame:
    """The analysis table rebuilt from the frozen copy: the reference of the drift check.

    The frozen copy is dated and never changes, and the figures of the project were first
    validated on it. Comparing today's table with it asks: are the indicators still
    computed on data that looks like the data they were validated on?
    """
    raw = ingest.load_frozen(data_dir)
    master = build_master(
        clean_tmdb(raw["tmdb"]),
        clean_the_numbers(raw["the_numbers"]),
        clean_rotten_tomatoes(raw["rotten_tomatoes"]),
        threshold=config.similarity_threshold,
    )
    return build_analysis_table(master)


def drift_report(reference: pd.DataFrame, current: pd.DataFrame, html_path: Path) -> dict:
    """Run Evidently on the watched columns, save the HTML page, return drift per column."""
    # Imported here because Evidently takes several seconds to load, and this module is
    # also imported by the pipeline and the application, which do not need it.
    from evidently import Report
    from evidently.presets import DataDriftPreset, DataSummaryPreset

    # The method is chosen explicitly. Left alone, Evidently picks a test according to the
    # number of rows, and the meaning of the score changes with it (a p-value is "drift
    # when small", a distance is "drift when large").
    report = Report(
        [DataDriftPreset(columns=DRIFT_COLUMNS, method=DRIFT_METHOD), DataSummaryPreset()]
    )
    snapshot = report.run(current[DRIFT_COLUMNS], reference[DRIFT_COLUMNS])
    html_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot.save_html(str(html_path))

    drifted = {}
    for metric in snapshot.dict()["metrics"]:
        settings = metric.get("config", {})
        if str(settings.get("type", "")).endswith("ValueDrift"):
            value, threshold = float(metric["value"]), float(settings["threshold"])
            drifted[settings["column"]] = {
                "score": round(value, 4),
                "threshold": threshold,
                "drifted": value > threshold,
            }
    return drifted


def _number(value) -> float | None:
    """A plain number for the JSON summary; None when there is no value."""
    return None if pd.isna(value) else float(value)


def kpi_values(table: pd.DataFrame, start_year: int, end_year: int) -> dict:
    """The key indicators on the movies released between the two years. None = no value."""
    movies = table[table["year"].between(start_year, end_year)]
    values = {}
    for name, kpi in KPIS.items():
        value = kpi(movies)
        values[name] = None if pd.isna(value) else round(value, 4)
    return values


# ---------------------------------------------------------
# The whole monitoring, as one command
# ---------------------------------------------------------


def run(
    data_dir: Path | None = None,
    reports_dir: Path = REPORTS_DIR,
    now: datetime | None = None,
    reference: pd.DataFrame | None = None,
    config: Config | None = None,
) -> dict:
    """Compute every check, write reports/monitoring.html and reports/monitoring.json.

    reference is the table the current one is compared with (rebuilt from the frozen copy
    when not given).
    """
    config = config or load_config()
    data_dir = Path(data_dir) if data_dir is not None else config.data_dir
    reports_dir = Path(reports_dir)
    now = now or datetime.now(UTC)
    limit = float(config.monitoring["max_age_hours"])

    log = read_log(data_dir)
    current = pd.read_csv(data_dir / "merged" / ANALYSIS_FILE, low_memory=False)
    if reference is None:
        reference = reference_table(data_dir, config)

    # Only the sources a live run contacts are expected to answer.
    by_source = source_freshness(log, now, limit)
    sources = {
        source: {
            "last_answer": by_source.loc[source, "last_answer"],
            "age_hours": _number(by_source.loc[source, "age_hours"]),
            "ok": bool(by_source.loc[source, "ok"]),
        }
        for source in SOURCES
        if source in config.live_sources
    }
    missing = missing_values(current)["missing_share"]
    reference_kpis = kpi_values(reference, config.start_year, config.end_year)
    current_kpis = kpi_values(current, config.start_year, config.end_year)

    summary = {
        "generated_at": now.astimezone(UTC).isoformat(timespec="seconds"),
        "max_age_hours": limit,
        "freshness": freshness(log, now, limit),
        "sources": sources,
        "completeness": completeness(log),
        "missing_share_pct": {column: float(share) for column, share in missing.items()},
        "reference": {"what": "frozen copy (data/frozen)", "movies": len(reference)},
        "current": {"what": "analysis table (data/merged)", "movies": len(current)},
        "drift": drift_report(reference, current, reports_dir / PAGE_FILE),
        "kpis": {
            name: {"reference": reference_kpis[name], "current": current_kpis[name]}
            for name in KPIS
        },
    }
    (reports_dir / SUMMARY_FILE).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def read_summary(reports_dir: Path = REPORTS_DIR) -> dict | None:
    """The last monitoring summary, or None when the monitoring never ran."""
    path = Path(reports_dir) / SUMMARY_FILE
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def failed_checks(summary: dict) -> list[str]:
    """The checks that must stop the scheduled workflow. Drift is reported, not blocking."""
    problems = []
    fresh, limit = summary["freshness"], summary["max_age_hours"]
    if fresh["last_run"] is None:
        problems.append("no live collection has been recorded")
    elif not fresh["ok"]:
        problems.append(
            f"data is stale: the last collection is {fresh['age_hours']} h old (limit {limit:g} h)"
        )
    else:
        # A source can stop answering while the pipeline keeps running on its old data.
        for source, state in summary["sources"].items():
            if state["ok"]:
                continue
            name = SOURCE_NAMES[source]
            if state["last_answer"] is None:
                problems.append(f"{name} has never answered")
            else:
                problems.append(
                    f"{name} has not answered for {state['age_hours']} h (limit {limit:g} h)"
                )
    for source in summary["completeness"]["empty"]:
        problems.append(f"{SOURCE_NAMES[source]} answered with no row: its page may have changed")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor the collected data.")
    parser.add_argument("--check", action="store_true", help="exit with code 1 if a check fails")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    summary = run()
    logger.info("freshness: %s", summary["freshness"])
    for source, state in summary["sources"].items():
        logger.info("source %s: %s", source, state)
    logger.info("completeness: %s", summary["completeness"])
    for column, result in summary["drift"].items():
        logger.info("drift %s: %s", column, result)
    for name, values in summary["kpis"].items():
        logger.info("kpi %s: %s", name, values)

    problems = failed_checks(summary)
    for problem in problems:
        logger.error("CHECK FAILED: %s", problem)
    if args.check and problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
