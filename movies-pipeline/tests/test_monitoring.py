"""Tests for the monitoring: collection log, freshness, completeness, missing values."""

from datetime import UTC, datetime

import pandas as pd

from movies_pipeline import monitoring

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def log_of(*runs):
    """Build a collection log. Each run: (when, {column: value}); every source answers by default."""
    rows = []
    for when, changes in runs:
        row = {
            "run_at": pd.Timestamp(when, tz="UTC"),
            "tmdb_status": "ok",
            "tmdb_downloaded": 4000,
            "the_numbers_status": "ok",
            "the_numbers_downloaded": 800,
            "rotten_tomatoes_status": "ok",
            "rotten_tomatoes_looked_up": 130,
            "rotten_tomatoes_found": 128,
        }
        rows.append({**row, **changes})
    return pd.DataFrame(rows)


# ---------------------------------------------------------
# The log
# ---------------------------------------------------------


def test_the_log_keeps_one_line_per_run_oldest_first(tmp_path):
    monitoring.append_run(tmp_path, {"run_at": "2026-12-11T05:17:00+00:00", "master_rows": 20})
    monitoring.append_run(tmp_path, {"run_at": "2026-12-10T05:17:00+00:00", "master_rows": 10})

    log = monitoring.read_log(tmp_path)

    assert log["master_rows"].tolist() == [10, 20]
    assert str(log["run_at"].dt.tz) == "UTC"


def test_read_log_is_empty_when_no_live_run_was_recorded(tmp_path):
    assert monitoring.read_log(tmp_path).empty


def test_run_record_summarises_one_run():
    collected = {
        "tmdb": {"status": "ok", "downloaded": 4000},
        "the_numbers": {"status": "refused", "downloaded": 0},
        "rotten_tomatoes": {"status": "ok", "looked_up": 130, "found": 128},
    }
    cleaned = {
        "tmdb": pd.DataFrame({"a": range(5)}),
        "the_numbers": pd.DataFrame({"a": range(3)}),
        "rotten_tomatoes": pd.DataFrame({"a": range(2)}),
    }
    master = pd.DataFrame({"n_sources": [1, 3, 3, 2]})

    record = monitoring.run_record(collected, cleaned, master, NOW)

    assert record["run_at"] == "2026-12-11T12:00:00+00:00"
    assert record["the_numbers_status"] == "refused"
    assert record["rotten_tomatoes_found"] == 128
    assert record["tmdb_rows"] == 5
    assert record["master_rows"] == 4
    assert record["movies_in_all_sources"] == 2


# ---------------------------------------------------------
# Freshness
# ---------------------------------------------------------


def test_freshness_ok_when_the_last_run_is_recent():
    result = monitoring.freshness(log_of(("2026-12-11 00:00", {})), now=NOW, limit=72)

    assert result["age_hours"] == 12.0
    assert result["ok"]


def test_freshness_fails_when_the_last_run_is_nine_days_old():
    result = monitoring.freshness(log_of(("2026-12-02 12:00", {})), now=NOW, limit=72)

    assert result["age_hours"] == 216.0
    assert not result["ok"]


def test_freshness_fails_when_there_is_no_run_at_all():
    result = monitoring.freshness(monitoring.read_log("nowhere"), now=NOW, limit=72)

    assert result == {"last_run": None, "age_hours": None, "ok": False}


def test_source_freshness_notices_a_site_that_stopped_answering():
    # The pipeline ran this morning, but The Numbers has refused for five days.
    log = log_of(
        ("2026-12-06 06:00", {}),
        ("2026-12-10 06:00", {"the_numbers_status": "refused"}),
        ("2026-12-11 06:00", {"the_numbers_status": "refused"}),
    )

    result = monitoring.source_freshness(log, now=NOW, limit=72)

    assert result["ok"].to_dict() == {"tmdb": True, "the_numbers": False, "rotten_tomatoes": True}
    assert result.loc["the_numbers", "age_hours"] == 126.0
    assert result.loc["tmdb", "age_hours"] == 6.0


def test_source_freshness_of_a_source_that_never_answered():
    log = log_of(("2026-12-11 06:00", {"rotten_tomatoes_status": "skipped"}))

    result = monitoring.source_freshness(log, now=NOW, limit=72)

    assert result.loc["rotten_tomatoes", "last_answer"] is None
    assert not result.loc["rotten_tomatoes", "ok"]


# ---------------------------------------------------------
# Completeness
# ---------------------------------------------------------


def test_completeness_reports_what_the_last_run_downloaded():
    result = monitoring.completeness(
        log_of(("2026-12-10", {"tmdb_downloaded": 1}), ("2026-12-11", {}))
    )

    assert result == {
        "tmdb": 4000,
        "the_numbers": 800,
        "rotten_tomatoes": 128,
        "empty": [],
        "ok": True,
    }


def test_completeness_fails_when_a_scraper_answers_with_no_row():
    result = monitoring.completeness(log_of(("2026-12-11", {"the_numbers_downloaded": 0})))

    assert result["empty"] == ["the_numbers"]
    assert not result["ok"]


def test_completeness_accepts_rotten_tomatoes_with_nothing_left_to_look_up():
    log = log_of(("2026-12-11", {"rotten_tomatoes_looked_up": 0, "rotten_tomatoes_found": 0}))

    assert monitoring.completeness(log)["ok"]


def test_completeness_does_not_blame_a_source_that_was_refused():
    # A refusal is a freshness problem, reported by source_freshness, not an empty answer.
    log = log_of(("2026-12-11", {"the_numbers_status": "refused", "the_numbers_downloaded": 0}))

    assert monitoring.completeness(log)["ok"]


# ---------------------------------------------------------
# Missing values
# ---------------------------------------------------------


def test_missing_values_are_measured_among_the_movies_of_the_source(frozen_master):
    from movies_pipeline.matching.master import build_analysis_table

    result = monitoring.missing_values(build_analysis_table(frozen_master))

    # 800 movies are in The Numbers: the box office is measured on them, not on 78,546 rows.
    assert result.loc["worldwide_box_office", "movies"] == 800
    assert result.loc["worldwide_box_office", "missing_share"] == 0.0
    assert result.loc["critic_score_percentage", "source"] == "Rotten Tomatoes"
    assert (result["missing_share"] <= 100).all()


def test_missing_values_counts_the_gaps():
    table = pd.DataFrame(
        {
            "in_tmdb": [True, True, False],
            "in_numbers": [False, False, False],
            "in_rotten": [True, True, True],
            **{
                column: [None, 1, 1]
                for _, columns in monitoring.SOURCE_COLUMNS.values()
                for column in columns
            },
        }
    )

    result = monitoring.missing_values(table)

    assert result.loc["vote_average", ["movies", "missing", "missing_share"]].tolist() == [
        2,
        1,
        50.0,
    ]
    assert result.loc["genre", "missing_share"] == 33.33
    assert pd.isna(result.loc["rank", "missing_share"])  # no movie of The Numbers: no share
