"""Tests for the collection of new data. The three live sources are replaced by fakes."""

from dataclasses import replace

import pandas as pd
import pytest

from movies_pipeline import ingest, pipeline
from movies_pipeline.config import load_config
from movies_pipeline.sources.http import SourceError
from movies_pipeline.sources.rotten_tomatoes import ATTEMPT_COLUMNS

SAMPLE_ROWS = 3000
NEW_TMDB_ID = 99_999_999
NEW_TITLE = "A Brand New Test Film"

# ---------------------------------------------------------
# merge_with_existing
# ---------------------------------------------------------


def test_merge_keeps_the_new_version_of_a_row_and_adds_unseen_rows():
    existing = pd.DataFrame({"id": [1, 2], "votes": [10, 20]})
    new = pd.DataFrame({"id": [2, 3], "votes": [25, 30]})

    merged = ingest.merge_with_existing(existing, new, key="id")

    assert merged.to_dict("records") == [
        {"id": 1, "votes": 10},
        {"id": 2, "votes": 25},
        {"id": 3, "votes": 30},
    ]


def test_merge_twice_gives_the_same_result_as_once():
    existing = pd.DataFrame({"id": [1, 2], "votes": [10, 20]})
    new = pd.DataFrame({"id": [2, 3], "votes": [25, 30]})

    once = ingest.merge_with_existing(existing, new, key="id")
    twice = ingest.merge_with_existing(once, new, key="id")

    pd.testing.assert_frame_equal(twice, once)


def test_merge_keeps_every_row_without_key():
    existing = pd.DataFrame({"Title": ["Old A", "Old B"]})  # rows collected before the key existed
    new = pd.DataFrame({"Title": ["New"], "slug": ["new"]})

    merged = ingest.merge_with_existing(existing, new, key="slug")

    assert merged["Title"].tolist() == ["Old A", "Old B", "New"]


def test_merge_with_nothing_new_returns_the_existing_rows():
    existing = pd.DataFrame({"id": [1, 2], "votes": [10, 20]})

    merged = ingest.merge_with_existing(existing, pd.DataFrame(), key="id")

    pd.testing.assert_frame_equal(merged, existing)


# ---------------------------------------------------------
# --source api, with fake sources
# ---------------------------------------------------------


@pytest.fixture
def data_dir(tmp_path, frozen_raw):
    """A data folder holding a small sample of the frozen copy."""
    frozen = tmp_path / "frozen"
    frozen.mkdir()
    for source, name in ingest.FROZEN_FILES.items():
        frozen_raw[source].head(SAMPLE_ROWS).to_csv(frozen / name, index=False)
    return tmp_path


@pytest.fixture
def fake_sources(monkeypatch, frozen_raw):
    """Replace the three collectors.

    TMDB sends one known movie with more votes and one new movie; The Numbers sends its
    lists with one box office updated and one movie gone; Rotten Tomatoes finds the page
    of the new movie.
    """
    known_tmdb = frozen_raw["tmdb"].iloc[0]
    numbers_lists = frozen_raw["the_numbers"].copy()
    known_numbers = numbers_lists.iloc[0]
    gone_from_numbers = numbers_lists.iloc[-1]
    numbers_lists.loc[0, "worldwide_box_office"] = "$9,999,999,999"
    numbers_lists = numbers_lists.iloc[:-1]
    rotten_page = frozen_raw["rotten_tomatoes"].dropna(subset=["Critics score", "Audience score"])
    rotten_page = rotten_page[rotten_page["Release Date (Theaters)"].str.contains("2019", na=False)]

    def fake_fetch_tmdb(start_year, end_year, api_key, settings, max_pages=None):
        updated = {**known_tmdb.to_dict(), "vote_count": 999_999, "genre_ids": [12, 878, 28]}
        added = {
            **updated,
            "tmdb_id": NEW_TMDB_ID,
            "title": NEW_TITLE,
            "original_title": NEW_TITLE,
            "release_date": "2019-05-05",
        }
        return pd.DataFrame([updated, added])

    def fake_fetch_the_numbers(start_year, end_year, settings, known_titles=None):
        assert known_numbers["url"] in known_titles  # pages already visited are passed on
        return numbers_lists.copy()

    def fake_fetch_rotten_tomatoes(candidates, settings, max_requests=None):
        asked = candidates[candidates["tmdb_id"] == NEW_TMDB_ID]
        if asked.empty:  # already collected, or looked up recently
            return pd.DataFrame(), pd.DataFrame(columns=ATTEMPT_COLUMNS)
        page = {
            **rotten_page.iloc[0].dropna().to_dict(),
            "Title": NEW_TITLE,
            "rt_slug": "a_brand_new_test_film",
            "tmdb_id": NEW_TMDB_ID,
        }
        attempt = {
            "tmdb_id": NEW_TMDB_ID,
            "rt_slug": "a_brand_new_test_film",
            "status": "found",
            "checked_on": "2026-12-04",
        }
        return pd.DataFrame([page]), pd.DataFrame([attempt])

    monkeypatch.setattr(ingest, "read_api_key", lambda env_name: "KEY")
    monkeypatch.setattr(ingest, "fetch_tmdb", fake_fetch_tmdb)
    monkeypatch.setattr(ingest, "fetch_the_numbers", fake_fetch_the_numbers)
    monkeypatch.setattr(ingest, "fetch_rotten_tomatoes", fake_fetch_rotten_tomatoes)
    return {"tmdb_id": int(known_tmdb["tmdb_id"]), "gone_url": gone_from_numbers["url"]}


def test_api_run_adds_new_movies_and_updates_known_ones(data_dir, fake_sources):
    master = pd.read_csv(pipeline.run("api", data_dir), low_memory=False)

    new_movie = master[master["tmdb_tmdb_id"] == NEW_TMDB_ID].iloc[0]
    assert new_movie["in_tmdb"] and new_movie["in_rotten"]

    updated = master[master["tmdb_tmdb_id"] == fake_sources["tmdb_id"]].iloc[0]
    assert updated["tmdb_vote_count"] == 999_999
    assert master["numbers_worldwide_box_office"].max() == 9_999_999_999


def test_api_run_saves_what_was_collected_for_the_next_run(data_dir, fake_sources):
    pipeline.run("api", data_dir)

    raw, attempts = ingest.load_collected(data_dir)
    assert (data_dir / "raw" / ingest.ATTEMPTS_FILE).exists()
    assert raw["tmdb"]["tmdb_id"].eq(NEW_TMDB_ID).sum() == 1
    assert raw["rotten_tomatoes"]["Title"].notna().all()  # no empty row is kept
    assert attempts["tmdb_id"].tolist() == [NEW_TMDB_ID]


def test_api_run_makes_the_numbers_table_mirror_the_site(data_dir, fake_sources, frozen_raw):
    pipeline.run("api", data_dir)

    raw, _ = ingest.load_collected(data_dir)
    assert len(raw["the_numbers"]) == len(frozen_raw["the_numbers"]) - 1
    assert fake_sources["gone_url"] not in set(raw["the_numbers"]["url"])


def test_api_run_only_contacts_the_sources_listed_in_live_sources(
    data_dir, fake_sources, monkeypatch, frozen_raw
):
    def must_not_be_called(*args, **kwargs):
        raise AssertionError("this source is not in live_sources")

    monkeypatch.setattr(ingest, "fetch_the_numbers", must_not_be_called)
    monkeypatch.setattr(ingest, "fetch_rotten_tomatoes", must_not_be_called)
    config = replace(load_config(), live_sources=["tmdb"])

    pipeline.run("api", data_dir, config)

    raw, attempts = ingest.load_collected(data_dir)
    assert raw["tmdb"]["tmdb_id"].eq(NEW_TMDB_ID).sum() == 1  # TMDB was refreshed
    assert len(raw["the_numbers"]) == len(frozen_raw["the_numbers"])  # kept as it was
    assert attempts.empty


def test_api_run_keeps_the_previous_numbers_table_when_the_site_refuses(
    data_dir, fake_sources, monkeypatch, frozen_raw
):
    def refuse(*args, **kwargs):
        raise SourceError("https://numbers.example.com answered HTTP 403", 403)

    monkeypatch.setattr(ingest, "fetch_the_numbers", refuse)

    master = pd.read_csv(pipeline.run("api", data_dir), low_memory=False)

    raw, _ = ingest.load_collected(data_dir)
    assert len(raw["the_numbers"]) == len(frozen_raw["the_numbers"])
    assert master["tmdb_tmdb_id"].eq(NEW_TMDB_ID).any()  # the rest of the run went on


def test_api_run_adds_one_line_to_the_collection_log(data_dir, fake_sources):
    from datetime import UTC, datetime

    from movies_pipeline import monitoring

    pipeline.run("api", data_dir, now=datetime(2026, 12, 10, 5, 17, tzinfo=UTC))
    pipeline.run("api", data_dir, now=datetime(2026, 12, 11, 5, 17, tzinfo=UTC))

    log = monitoring.read_log(data_dir)
    assert len(log) == 2
    assert log["tmdb_status"].tolist() == ["ok", "ok"]
    assert log["tmdb_downloaded"].tolist() == [2, 2]
    assert log["rotten_tomatoes_found"].tolist() == [1, 0]  # found the first day, known the second
    assert (log["master_rows"] > 1000).all()


def test_runs_from_the_frozen_copy_or_from_raw_are_not_logged(data_dir, fake_sources):
    from movies_pipeline import monitoring

    pipeline.run("frozen", data_dir)
    pipeline.run("api", data_dir)
    pipeline.run("raw", data_dir)

    assert len(monitoring.read_log(data_dir)) == 1


def test_api_run_is_idempotent(data_dir, fake_sources):
    first = pipeline.run("api", data_dir).read_bytes()
    first_raw = (data_dir / "raw" / ingest.FROZEN_FILES["tmdb"]).read_bytes()

    second = pipeline.run("api", data_dir).read_bytes()
    second_raw = (data_dir / "raw" / ingest.FROZEN_FILES["tmdb"]).read_bytes()

    assert second == first
    assert second_raw == first_raw


def test_api_run_leaves_the_frozen_copy_untouched(data_dir, fake_sources):
    before = {
        name: (data_dir / "frozen" / name).read_bytes() for name in ingest.FROZEN_FILES.values()
    }

    pipeline.run("api", data_dir)

    after = {
        name: (data_dir / "frozen" / name).read_bytes() for name in ingest.FROZEN_FILES.values()
    }
    assert after == before
