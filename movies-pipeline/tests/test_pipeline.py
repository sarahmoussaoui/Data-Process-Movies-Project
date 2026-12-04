"""Tests for the whole pipeline. They run offline, in a temporary folder, on a small sample."""

from pathlib import Path

import pandas as pd
import pytest
import requests

from movies_pipeline import ingest, pipeline

SAMPLE_ROWS = 3000


@pytest.fixture
def no_internet(monkeypatch):
    def refuse(*args, **kwargs):
        raise requests.ConnectionError("no internet in this test")

    monkeypatch.setattr(requests, "get", refuse)


def data_dir_with_frozen_sample(folder: Path, frozen_raw) -> Path:
    """Write the first rows of each frozen file into folder/frozen. Returns folder."""
    frozen = folder / "frozen"
    frozen.mkdir(parents=True)
    for source, name in ingest.FROZEN_FILES.items():
        frozen_raw[source].head(SAMPLE_ROWS).to_csv(frozen / name, index=False)
    return folder


def test_pipeline_frozen_runs_offline(tmp_path, frozen_raw, no_internet):
    output = pipeline.run("frozen", data_dir_with_frozen_sample(tmp_path, frozen_raw))

    master = pd.read_csv(output)
    assert len(master) > 1000
    assert master["title"].notna().all()
    assert (master["n_sources"] == 3).any()
    assert (tmp_path / "merged" / pipeline.ANALYSIS_NAME).exists()
    assert (tmp_path / "processed" / "tmdb_cleaned.csv").exists()


def test_pipeline_is_idempotent(tmp_path, frozen_raw, no_internet):
    data_dir = data_dir_with_frozen_sample(tmp_path, frozen_raw)

    first = pipeline.run("frozen", data_dir).read_bytes()
    second = pipeline.run("frozen", data_dir).read_bytes()

    assert second == first


def test_pipeline_works_in_path_with_spaces_and_accents(tmp_path, frozen_raw, no_internet):
    folder = tmp_path / "Mes données 2026"
    folder.mkdir()

    output = pipeline.run("frozen", data_dir_with_frozen_sample(folder, frozen_raw))

    assert output.exists()


def test_pipeline_raw_rebuilds_from_collected_data_without_internet(
    tmp_path, frozen_raw, no_internet
):
    data_dir = data_dir_with_frozen_sample(tmp_path, frozen_raw)
    # What a live run would have left in data/raw: here, only 100 of the TMDB movies.
    (data_dir / "raw").mkdir()
    frozen_raw["tmdb"].head(100).to_csv(data_dir / "raw" / ingest.FROZEN_FILES["tmdb"], index=False)

    master = pd.read_csv(pipeline.run("raw", data_dir), low_memory=False)

    assert master["in_tmdb"].sum() <= 100


def test_pipeline_rejects_unknown_source(tmp_path):
    with pytest.raises(ValueError, match="Unknown source"):
        pipeline.run("somewhere", tmp_path)


def test_main_exits_with_code_1_and_saves_nothing_when_data_is_invalid(
    tmp_path, frozen_raw, monkeypatch
):
    data_dir = data_dir_with_frozen_sample(tmp_path, frozen_raw)
    tmdb_file = data_dir / "frozen" / ingest.FROZEN_FILES["tmdb"]
    tmdb = pd.read_csv(tmdb_file)
    tmdb.loc[0, "vote_average"] = 11.0  # impossible: TMDB ratings go from 0 to 10
    tmdb.to_csv(tmdb_file, index=False)

    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setattr("sys.argv", ["pipeline", "--source", "frozen"])

    with pytest.raises(SystemExit) as exit_info:
        pipeline.main()

    assert exit_info.value.code == 1
    assert not (data_dir / "merged").exists()
    assert not (data_dir / "processed").exists()
