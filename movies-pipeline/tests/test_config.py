"""Tests for the settings loader."""

from movies_pipeline.config import PROJECT_ROOT, load_config


def test_load_config_reads_the_project_settings(monkeypatch):
    monkeypatch.delenv("DATA_DIR", raising=False)

    config = load_config()

    assert config.data_dir == PROJECT_ROOT / "data"
    assert config.start_year <= config.end_year
    assert 0 < config.similarity_threshold <= 100
    assert set(config.live_sources) <= {"tmdb", "the_numbers", "rotten_tomatoes"}
    assert config.monitoring["max_age_hours"] > 0
    assert set(config.http) == {"retry_status_codes", "attempts", "wait_seconds"}


def test_data_dir_environment_variable_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    assert load_config().data_dir == tmp_path
