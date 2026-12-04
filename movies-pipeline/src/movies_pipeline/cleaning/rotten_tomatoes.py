"""Cleaning functions for the Rotten Tomatoes dataset."""

import pandas as pd

from movies_pipeline.matching.normalize import normalize_title

IMPORTANT_COLUMNS = [
    "Title",
    "Audience score",
    "Critics reviews",
    "Critics score",
    "Audience reviews",
    "Release Date (Theaters)",
    "Genre",
    "Director",
    "Original Language",
    "Runtime",
    "Summary",
]

REQUIRED_COLUMNS = [
    "Release Date (Theaters)",
    "Critics score",
    "Audience score",
    "Genre",
    "Director",
    "Original Language",
    "Runtime",
    "Summary",
]

OUTPUT_COLUMNS = [
    "title",
    "genre",
    "director",
    "original_language",
    "summary",
    "critic_reviews_count",
    "critic_score_percentage",
    "audience_score_percentage",
    "is_audience_rating_verified",
    "audience_rating_count",
    "release_date_theaters_year",
    "release_date_theaters_month",
    "release_date_theaters_day",
    "runtime_hour",
    "runtime_minutes",
]


def clean_review_count(series: pd.Series) -> pd.Series:
    """Extract the numeric critic review count."""

    return pd.to_numeric(
        series.str.replace(" Reviews", "", regex=False),
        errors="coerce",
    )


def clean_percentage(series: pd.Series) -> pd.Series:
    """Convert percentage strings into numeric values."""

    return pd.to_numeric(
        series.str.replace("%", "", regex=False),
        errors="raise",
    )


def extract_audience_reviews(
    series: pd.Series,
) -> pd.DataFrame:
    """Extract verification status and audience rating count."""

    verified = series.str.contains(
        "Verified",
        case=False,
        na=False,
    )

    count = series.str.replace(",", "", regex=False).str.extract(r"(\d+)")[0].astype("Int64")

    return pd.DataFrame(
        {
            "is_audience_rating_verified": verified,
            "audience_rating_count": count,
        }
    )


def clean_release_date(series: pd.Series) -> pd.DataFrame:
    """Parse theater release dates and extract year, month and day."""

    valid_format = series.astype("string").str.match(
        r"^[A-Z][a-z]{2} \d{1,2}, \d{4}(, (Limited|Wide|Original))?$",
        na=False,
    )

    dates = series.loc[valid_format].str.replace(
        r",\s*(?:Wide|Limited|Original)\s*$",
        "",
        regex=True,
    )

    dates = pd.to_datetime(
        dates,
        format="%b %d, %Y",
        errors="coerce",
    )

    return pd.DataFrame(
        {
            "release_date_theaters_year": dates.dt.year,
            "release_date_theaters_month": dates.dt.month,
            "release_date_theaters_day": dates.dt.day,
        }
    )


def extract_runtime(series: pd.Series) -> pd.DataFrame:
    """Extract hours and minutes from runtime strings."""

    hours = (
        pd.to_numeric(
            series.str.extract(r"(\d+)\s*h", expand=False),
            errors="coerce",
        )
        .fillna(0)
        .astype("Int64")
    )

    minutes = (
        pd.to_numeric(
            series.str.extract(r"(\d+)\s*m", expand=False),
            errors="coerce",
        )
        .fillna(0)
        .astype("Int64")
    )

    return pd.DataFrame(
        {
            "runtime_hour": hours,
            "runtime_minutes": minutes,
        }
    )


def clean_rotten_tomatoes(raw: pd.DataFrame) -> pd.DataFrame:
    """
    Clean the raw Rotten Tomatoes dataset.

    Preserves the cleaning rules from the original notebook.
    """

    missing = set(IMPORTANT_COLUMNS).difference(raw.columns)

    if missing:
        raise ValueError(f"Rotten Tomatoes raw data is missing columns: {sorted(missing)}")

    # Work on a copy
    df = raw.copy()

    # Remove completely empty rows
    df = df.dropna(how="all")

    # Keep only rows with the required information
    df = df[df[REQUIRED_COLUMNS].notna().all(axis=1)].copy()

    # Keep only the columns used in the original notebook
    df = df[IMPORTANT_COLUMNS].copy()

    # Standardize column names
    df.columns = df.columns.str.lower()

    # Extract critic review count
    df["critic_reviews_count"] = clean_review_count(df["critics reviews"])

    # Convert critic and audience scores
    df["critic_score_percentage"] = clean_percentage(df["critics score"])

    df["audience_score_percentage"] = clean_percentage(df["audience score"])

    # Extract audience review information
    audience_reviews = extract_audience_reviews(df["audience reviews"])

    df = pd.concat([df, audience_reviews], axis=1)

    # Parse theater release dates
    release_dates = clean_release_date(df["release date (theaters)"])

    # Keep only valid date formats, as in the original notebook
    df = df.loc[release_dates.index].copy()
    df = pd.concat([df, release_dates], axis=1)

    # Extract runtime hours and minutes
    runtime = extract_runtime(df["runtime"])
    df = pd.concat([df, runtime], axis=1)

    # Remove columns that have already been processed
    df = df.drop(
        columns=[
            "critics score",
            "critics reviews",
            "audience score",
            "audience reviews",
            "runtime",
            "release date (theaters)",
        ]
    )

    # Rename columns
    df = df.rename(
        columns={
            "director": "director",
            "genre": "genre",
            "original language": "original_language",
        }
    )

    # Remove duplicate movie title/year pairs
    df = df.drop_duplicates(
        subset=["title", "release_date_theaters_year"],
        keep="first",
    ).reset_index(drop=True)

    # Same rule on the normalized title ("JOKER" and "Joker" are one movie), because
    # this is the form used to match the sources.
    title_norm = df["title"].map(normalize_title)
    duplicate = title_norm.ne("") & df.assign(title_norm=title_norm).duplicated(
        subset=["title_norm", "release_date_theaters_year"], keep="first"
    )
    df = df[~duplicate].reset_index(drop=True)

    return df[OUTPUT_COLUMNS]
