"""Read the project settings from config.toml (and the DATA_DIR environment variable)."""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.toml"


@dataclass(frozen=True)
class Config:
    data_dir: Path
    start_year: int
    end_year: int
    similarity_threshold: float
    live_sources: list[str]
    http: dict[str, Any]
    monitoring: dict[str, Any]
    sources: dict[str, dict[str, Any]]


def load_config(path: Path | None = None) -> Config:
    """Load the settings. DATA_DIR, when set, wins over the value in the file."""
    path = path or DEFAULT_CONFIG_PATH
    with open(path, "rb") as file:
        raw = tomllib.load(file)

    data_dir = Path(os.environ.get("DATA_DIR") or raw["paths"]["data_dir"])
    if not data_dir.is_absolute():
        data_dir = path.resolve().parent / data_dir

    return Config(
        data_dir=data_dir,
        start_year=int(raw["date_range"]["start_year"]),
        end_year=int(raw["date_range"]["end_year"]),
        similarity_threshold=float(raw["matching"]["similarity_threshold"]),
        live_sources=list(raw["collection"]["live_sources"]),
        http=raw["http"],
        monitoring=raw["monitoring"],
        sources=raw["sources"],
    )
