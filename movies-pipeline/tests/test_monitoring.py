"""Tests for the monitoring: collection log, freshness, completeness, drift, blocking checks."""

import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from movies_pipeline import monitoring
from movies_pipeline.matching.master import build_analysis_table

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


# ---------------------------------------------------------
# Drift
# ---------------------------------------------------------


def drift_table(shift: float = 0.0, rows: int = 400) -> pd.DataFrame:
    """An invented table with the watched columns; shift moves the critic scores only."""
    rng = np.random.default_rng(0)
    table = pd.DataFrame({column: rng.normal(50, 10, rows) for column in monitoring.DRIFT_COLUMNS})
    table["critic_score_percentage"] += shift
    return table


def test_drift_report_flags_only_the_column_that_moved(tmp_path):
    page = tmp_path / "reports" / "monitoring.html"

    drift = monitoring.drift_report(drift_table(), drift_table(shift=20), page)

    assert set(drift) == set(monitoring.DRIFT_COLUMNS)
    assert drift["critic_score_percentage"]["drifted"]
    assert drift["critic_score_percentage"]["score"] > drift["critic_score_percentage"]["threshold"]
    assert not drift["vote_average"]["drifted"]
    assert drift["vote_average"]["score"] == 0.0
    assert page.exists()


def test_kpi_values_keep_only_the_release_years_asked():
    table = pd.DataFrame(
        {
            "year": [2018, 2020, 2021, 2022],
            "worldwide_box_office": [9000.0, 100.0, 200.0, 300.0],
            "vote_count": [1, 10, 20, 30],
            "vote_average": [5.0, 6.0, 7.0, 8.0],
            "popularity": [1.0, 2.0, 3.0, 4.0],
            "in_tmdb": True,
            "in_rotten": False,
            "critic_score_percentage": None,
            "audience_score_percentage": None,
            "critic_reviews_count": None,
            "audience_rating_count": None,
        }
    )

    values = monitoring.kpi_values(table, 2019, 2026)

    assert values["median_worldwide_box_office"] == 200.0  # the 2018 film is left out
    assert values["votes_box_office_correlation"] == 1.0
    assert values["median_gap"] is None  # no film with both scores: no value, not 0


# ---------------------------------------------------------
# The whole monitoring, and the checks that stop the workflow
# ---------------------------------------------------------


def test_run_writes_the_summary_and_the_page(tmp_path, frozen_master):
    table = build_analysis_table(frozen_master)
    (tmp_path / "merged").mkdir()
    table.to_csv(tmp_path / "merged" / "df_for_analysis.csv", index=False)
    record = log_of(("2026-12-11 05:17", {})).iloc[0].to_dict()
    monitoring.append_run(tmp_path, {**record, "run_at": "2026-12-11T05:17:00+00:00"})
    reports = tmp_path / "reports"

    summary = monitoring.run(tmp_path, reports, now=NOW, reference=table)

    assert summary == json.loads((reports / "monitoring.json").read_text(encoding="utf-8"))
    assert monitoring.read_summary(reports) == summary
    assert (reports / "monitoring.html").exists()
    assert summary["freshness"]["age_hours"] == 6.7
    assert summary["completeness"]["ok"]
    assert set(summary["sources"]) == {"tmdb", "the_numbers", "rotten_tomatoes"}
    # The table is compared with itself: no drift, and the same indicators on both sides.
    assert not any(column["drifted"] for column in summary["drift"].values())
    assert all(kpi["reference"] == kpi["current"] for kpi in summary["kpis"].values())
    assert monitoring.failed_checks(summary) == []


def test_read_summary_is_none_when_the_monitoring_never_ran(tmp_path):
    assert monitoring.read_summary(tmp_path) is None


def summary_of(log: pd.DataFrame, drifted: bool = False) -> dict:
    """The part of the summary that failed_checks reads, for an invented log."""
    by_source = monitoring.source_freshness(log, NOW, 72)
    return {
        "max_age_hours": 72.0,
        "freshness": monitoring.freshness(log, NOW, 72),
        "sources": {
            source: {
                "last_answer": by_source.loc[source, "last_answer"],
                "age_hours": by_source.loc[source, "age_hours"],
                "ok": bool(by_source.loc[source, "ok"]),
            }
            for source in monitoring.SOURCES
        },
        "completeness": monitoring.completeness(log),
        "drift": {"popularity": {"score": 0.5, "threshold": 0.1, "drifted": drifted}},
    }


def test_no_check_fails_on_a_healthy_run():
    assert monitoring.failed_checks(summary_of(log_of(("2026-12-11 05:17", {})))) == []


def test_drift_alone_does_not_stop_the_workflow():
    summary = summary_of(log_of(("2026-12-11 05:17", {})), drifted=True)

    assert monitoring.failed_checks(summary) == []


def test_stale_data_gives_one_message():
    problems = monitoring.failed_checks(summary_of(log_of(("2026-12-02 05:17", {}))))

    assert len(problems) == 1
    assert problems[0].startswith("data is stale")


def test_an_empty_log_fails_the_check():
    problems = monitoring.failed_checks(summary_of(pd.DataFrame(columns=["run_at"])))

    assert problems == ["no live collection has been recorded"]


def test_a_site_that_stopped_answering_fails_the_check_even_if_the_pipeline_runs():
    refused = {"the_numbers_status": "refused", "the_numbers_downloaded": 0}
    log = log_of(
        ("2026-12-05 05:17", {}),
        ("2026-12-09 05:17", refused),
        ("2026-12-10 05:17", refused),
        ("2026-12-11 05:17", refused),
    )

    problems = monitoring.failed_checks(summary_of(log))

    assert len(problems) == 1
    assert problems[0].startswith("The Numbers has not answered for")


def test_a_scraper_that_answers_with_no_row_fails_the_check():
    log = log_of(("2026-12-11 05:17", {"the_numbers_downloaded": 0}))

    problems = monitoring.failed_checks(summary_of(log))

    assert len(problems) == 1
    assert problems[0].startswith("The Numbers answered with no row")
