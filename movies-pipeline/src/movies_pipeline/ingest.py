"""Step 1 of the pipeline: get the raw data of the three sources."""

from pathlib import Path

import pandas as pd

# Dated copy of what was collected from the three sources. It is committed to Git, so the
# rest of the project always runs, even when a site is down or blocks automated access.
FROZEN_FILES = {
    "tmdb": "tmdb_raw_2019_2026.csv",
    "the_numbers": "the_numbers_worldwide_all_years.csv",
    "rotten_tomatoes": "rotten_tomatoes_raw.csv",
}


def load_frozen(data_dir: Path) -> dict[str, pd.DataFrame]:
    """Read the frozen copy. Works without internet."""
    frozen = Path(data_dir) / "frozen"
    return {source: pd.read_csv(frozen / name) for source, name in FROZEN_FILES.items()}
