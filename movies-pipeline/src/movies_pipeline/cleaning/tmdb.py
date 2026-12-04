"""Cleaning functions for the TMDB dataset."""

import ast
import re
import unicodedata

import pandas as pd


def normalize_title(title: str) -> str:
    """Normalize a movie title for duplicate detection."""

    title = unicodedata.normalize("NFKD", str(title).lower())

    # Remove accents
    title = "".join(char for char in title if not unicodedata.combining(char))

    # Keep Latin letters, numbers and spaces
    title = re.sub(r"[^a-z\s0-9]", "", title)

    # Remove extra spaces
    return re.sub(r"\s+", " ", title).strip()


def parse_genre_ids(value) -> list:
    """Convert genre IDs stored as strings into Python lists."""

    if isinstance(value, (list, tuple)):
        return list(value)

    if pd.isna(value):
        return []

    parsed = ast.literal_eval(value)

    if not isinstance(parsed, (list, tuple)):
        raise TypeError(f"Invalid genre_ids value: {value}")

    return list(parsed)


def clean_tmdb(raw: pd.DataFrame) -> pd.DataFrame:
    """
    Clean raw TMDB data.

    Operations:
    - Remove missing movie titles.
    - Remove duplicate TMDB IDs.
    - Convert release dates and extract release years.
    - Remove duplicate normalized titles within the same year.
    - Keep the most popular and most voted version.
    - Convert genre IDs into lists.
    - Standardize the output columns.
    """

    # 1. Validate expected input columns
    required_columns = {
        "tmdb_id",
        "title",
        "original_title",
        "release_date",
        "genre_ids",
        "popularity",
        "vote_average",
        "vote_count",
        "original_language",
    }

    missing = required_columns.difference(raw.columns)

    if missing:
        raise ValueError(f"TMDB raw data is missing columns: {sorted(missing)}")

    # 2. Work on a copy (never modify raw data)
    df = raw.copy()

    # 3. Remove rows without a movie title
    df = df.dropna(subset=["title"])

    # 4. Remove duplicate TMDB IDs
    df = df.drop_duplicates(
        subset=["tmdb_id"],
        keep="first",
    ).copy()

    # 5. Convert release dates
    df["release_date"] = pd.to_datetime(
        df["release_date"],
        errors="coerce",
    )

    # 6. Extract release year
    df["release_year"] = df["release_date"].dt.year

    # 7. Normalize titles for duplicate detection
    df["title_norm"] = df["title"].map(normalize_title)

    # Non-empty normalized titles can be compared
    valid = df["title_norm"] != ""

    # 8. Keep the best version of duplicate title/year pairs
    # Highest vote_count first, then highest popularity
    df = df.sort_values(
        ["vote_count", "popularity"],
        ascending=False,
    )

    to_drop = valid.reindex(df.index) & df.duplicated(
        subset=["title_norm", "release_year"],
        keep="first",
    )

    df = df[~to_drop].sort_index().drop(columns=["title_norm"])

    # 9. Convert genre_ids from strings to lists
    df["genre_ids"] = df["genre_ids"].apply(parse_genre_ids)

    # 10. Convert TMDB IDs to integers
    df["tmdb_id"] = df["tmdb_id"].astype(int)

    # 11. Select and reorder the final columns
    output_columns = [
        "tmdb_id",
        "title",
        "original_title",
        "release_date",
        "release_year",
        "genre_ids",
        "popularity",
        "vote_average",
        "vote_count",
        "original_language",
    ]

    return df[output_columns].reset_index(drop=True)
