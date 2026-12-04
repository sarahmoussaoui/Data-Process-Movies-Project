"""Load project settings from config.toml."""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.toml"


@dataclass(frozen=True)
class PathsConfig:
    data_dir: Path
    frozen_dir: Path
    processed_dir: Path
    merged_dir: Path
    reports_dir: Path

    raw_files: dict[str, Path]
    processed_files: dict[str, Path]
    merged_files: dict[str, Path]


@dataclass(frozen=True)
class Config:
    project_name: str
    start_year: int
    end_year: int

    paths: PathsConfig

    sources: dict[str, dict[str, Any]]
    date_range: dict[str, int]
    matching: dict[str, Any]
    filters: dict[str, Any]
    data_quality: dict[str, Any]


def load_config(path: Path | None = None) -> Config:
    """Load project configuration and resolve all relative paths."""

    config_path = path or DEFAULT_CONFIG_PATH

    with config_path.open("rb") as file:
        raw = tomllib.load(file)

    root = config_path.resolve().parent
    paths = raw["paths"]

    def resolve_path(value: str) -> Path:
        """Resolve a path relative to the project root."""
        path = Path(value)
        if not path.is_absolute():
            path = root / path
        return path.resolve()

    paths_config = PathsConfig(
        data_dir=resolve_path(paths["data_dir"]),
        frozen_dir=resolve_path(paths["frozen_dir"]),
        processed_dir=resolve_path(paths["processed_dir"]),
        merged_dir=resolve_path(paths["merged_dir"]),
        reports_dir=resolve_path(paths["reports_dir"]),
        raw_files={name: resolve_path(value) for name, value in paths["raw_files"].items()},
        processed_files={
            name: resolve_path(value) for name, value in paths["processed_files"].items()
        },
        merged_files={name: resolve_path(value) for name, value in paths["merged_files"].items()},
    )

    return Config(
        project_name=raw["project"]["name"],
        start_year=int(raw["project"]["start_year"]),
        end_year=int(raw["project"]["end_year"]),
        paths=paths_config,
        sources=raw["sources"],
        date_range=raw["date_range"],
        matching=raw["matching"],
        filters=raw["filters"],
        data_quality=raw["data_quality"],
    )
