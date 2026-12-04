"""Cleaning functions for The Numbers dataset."""

import pandas as pd

from movies_pipeline.matching.normalize import normalize_title

BOX_OFFICE_COLUMNS = [
    "domestic_box_office",
    "international_box_office",
    "worldwide_box_office",
]

OUTPUT_COLUMNS = [
    "rank",
    "title",
    "year",
    "domestic_box_office",
    "international_box_office",
    "worldwide_box_office",
    "domestic_share",
    "url",
]


def clean_box_office_column(series: pd.Series) -> pd.Series:
    """Convert currency strings into numeric values."""

    values = series.astype("string").str.replace(r"[$,]", "", regex=True)

    return pd.to_numeric(values, errors="raise")


def clean_domestic_share(series: pd.Series) -> pd.Series:
    """Convert percentage strings into numeric values."""

    values = series.astype("string").str.replace("%", "", regex=False)

    return pd.to_numeric(values, errors="raise")


def extract_title_and_year(series: pd.Series) -> pd.DataFrame:
    """Extract the movie title and year from title_url."""

    values = series.astype("string")

    years = values.str.extract(r"\((\d{4})\)", expand=False)
    titles = values.str.extract(
        r"^(.*?)(?=\s*\(\d{4}\))",
        expand=False,
    )

    if years.isna().any() or titles.isna().any():
        raise ValueError(
            "Some title_url values do not match the expected format: 'Movie title (YYYY)'."
        )

    return pd.DataFrame(
        {
            "title": titles.str.strip(),
            "year": years.astype(int),
        }
    )


def clean_the_numbers(raw: pd.DataFrame) -> pd.DataFrame:
    """
    Clean The Numbers worldwide box-office dataset.

    Operations:
    - Validate required columns.
    - Convert box-office values into numeric values.
    - Convert domestic share into a numeric percentage.
    - Extract the complete movie title and year from title_url.
    - Keep one row per movie (normalized title + year): the highest worldwide box office.
    - Keep the original URL and final column order.
    """

    required_columns = {
        "rank",
        "title",
        "title_url",
        "url",
        "domestic_box_office",
        "international_box_office",
        "worldwide_box_office",
        "domestic_share",
    }

    missing = required_columns.difference(raw.columns)

    if missing:
        raise ValueError(f"The Numbers raw data is missing columns: {sorted(missing)}")

    # Work on a copy to preserve the raw dataset
    df = raw.copy()

    # Convert box-office columns
    for column in BOX_OFFICE_COLUMNS:
        df[column] = clean_box_office_column(df[column])

    # Convert domestic share
    df["domestic_share"] = clean_domestic_share(df["domestic_share"])

    # Extract the complete title and release year
    extracted = extract_title_and_year(df["title_url"])
    df["title"] = extracted["title"]
    df["year"] = extracted["year"]

    # The same movie can be collected twice, under two addresses, when the site renames
    # its page. Box office only grows over time, so the highest figure is the latest one.
    title_norm = df["title"].map(normalize_title)
    by_box_office = df.assign(title_norm=title_norm).sort_values(
        "worldwide_box_office", ascending=False, kind="stable"
    )
    duplicate = by_box_office["title_norm"].ne("") & by_box_office.duplicated(
        subset=["title_norm", "year"], keep="first"
    )
    df = df[~duplicate.reindex(df.index)]

    # Keep the required columns in the correct order
    return df[OUTPUT_COLUMNS].reset_index(drop=True)
