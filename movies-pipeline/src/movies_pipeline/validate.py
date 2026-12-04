"""Check the data before it is used (raw schemas) and before it is saved (master schema).

A schema describes what we expect from a table. pandera checks every row against it and
raises pandera.errors.SchemaErrors when something is wrong, so an invalid batch stops the
pipeline instead of reaching the analysis.

The raw schemas accept the defects that the cleaning step is designed to repair
(a missing title, a duplicated TMDB id, Rotten Tomatoes pages that were not found).
They reject what cleaning cannot repair: a missing column, a value in the wrong format,
a number outside its possible range.
"""

import pandas as pd
import pandera.pandas as pa

MONEY = r"^\$[\d,]+$"  # $2,721,303,922
PERCENT = r"^\d{1,3}(\.\d+)?%$"  # 31.7%
ISO_DATE = r"^\d{4}-\d{2}-\d{2}$"  # 2019-04-24
TITLE_WITH_YEAR = r"^.+ \(\d{4}\)$"  # Avengers: Endgame (2019)

MIN_YEAR, MAX_YEAR = 1900, 2030

# Rotten Tomatoes pages are guessed from TMDB titles, so many rows are empty (page not
# found). Below this share of rows with a title, the scraper itself is probably broken.
MIN_SHARE_OF_ROTTEN_ROWS_WITH_TITLE = 0.25

RAW_TMDB_SCHEMA = pa.DataFrameSchema(
    {
        "tmdb_id": pa.Column(int, pa.Check.ge(1)),
        "title": pa.Column(str, nullable=True),
        "original_title": pa.Column(str, nullable=True),
        "release_date": pa.Column(str, pa.Check.str_matches(ISO_DATE)),
        "genre_ids": pa.Column(str, pa.Check.str_matches(r"^\[.*\]$")),
        "popularity": pa.Column(float, pa.Check.ge(0)),
        "vote_average": pa.Column(float, pa.Check.in_range(0, 10)),
        "vote_count": pa.Column(int, pa.Check.ge(0)),
        "original_language": pa.Column(str),
    },
    strict=False,  # other columns are allowed (for example "adult")
)

RAW_THE_NUMBERS_SCHEMA = pa.DataFrameSchema(
    {
        "rank": pa.Column(int, pa.Check.ge(1)),
        "title": pa.Column(str),
        "title_url": pa.Column(str, pa.Check.str_matches(TITLE_WITH_YEAR)),
        "url": pa.Column(str, pa.Check.str_startswith("https://www.the-numbers.com/"), unique=True),
        "domestic_box_office": pa.Column(str, pa.Check.str_matches(MONEY)),
        "international_box_office": pa.Column(str, pa.Check.str_matches(MONEY)),
        "worldwide_box_office": pa.Column(str, pa.Check.str_matches(MONEY)),
        "domestic_share": pa.Column(str, pa.Check.str_matches(PERCENT)),
    },
    strict=False,
)

RAW_ROTTEN_TOMATOES_SCHEMA = pa.DataFrameSchema(
    {
        "Title": pa.Column(str, nullable=True),
        "Critics score": pa.Column(str, pa.Check.str_matches(PERCENT), nullable=True),
        "Audience score": pa.Column(str, pa.Check.str_matches(PERCENT), nullable=True),
        "Critics reviews": pa.Column(str, nullable=True),
        "Audience reviews": pa.Column(str, nullable=True),
        "Release Date (Theaters)": pa.Column(str, nullable=True),
        "Genre": pa.Column(str, nullable=True),
        "Director": pa.Column(str, nullable=True),
        "Original Language": pa.Column(str, nullable=True),
        "Runtime": pa.Column(str, nullable=True),
        "Summary": pa.Column(str, nullable=True),
    },
    checks=pa.Check(
        lambda df: df["Title"].notna().mean() >= MIN_SHARE_OF_ROTTEN_ROWS_WITH_TITLE,
        error="enough rows have a title",
    ),
    strict=False,
)

RAW_SCHEMAS = {
    "tmdb": RAW_TMDB_SCHEMA,
    "the_numbers": RAW_THE_NUMBERS_SCHEMA,
    "rotten_tomatoes": RAW_ROTTEN_TOMATOES_SCHEMA,
}


def _text() -> pa.Column:
    """A text column of one source: empty for the movies that are not in that source."""
    return pa.Column(nullable=True)


def _number(*checks: pa.Check) -> pa.Column:
    """A numeric column of one source: empty for the movies that are not in that source."""
    return pa.Column(checks=list(checks), nullable=True)


def duplicated_movies(master: pd.DataFrame) -> pd.DataFrame:
    """Return the rows of the master table that share a normalized title and a year.

    Titles without Latin letters have an empty normalized title and are not compared.
    """
    comparable = master["title_normalized"] != ""
    duplicated = master.duplicated(subset=["title_normalized", "year"], keep=False)
    columns = ["title", "year", "in_tmdb", "in_numbers", "in_rotten"]
    return master.loc[comparable & duplicated, columns].sort_values(["year", "title"])


def _no_duplicate_movie(df: pd.DataFrame) -> bool:
    return duplicated_movies(df).empty


def _n_sources_matches_flags(df: pd.DataFrame) -> bool:
    return bool((df["n_sources"] == df[["in_tmdb", "in_numbers", "in_rotten"]].sum(axis=1)).all())


MASTER_SCHEMA = pa.DataFrameSchema(
    {
        # Identifiers and traceability
        "master_id": pa.Column(int, unique=True),
        "title": pa.Column(nullable=False),
        "year": pa.Column(checks=pa.Check.in_range(MIN_YEAR, MAX_YEAR), nullable=False),
        "title_normalized": pa.Column(nullable=False),
        "in_tmdb": pa.Column(bool),
        "in_numbers": pa.Column(bool),
        "in_rotten": pa.Column(bool),
        "n_sources": pa.Column(int, pa.Check.isin([1, 2, 3])),
        "score_tmdb_numbers": _number(pa.Check.in_range(0, 100)),
        "score_master_rotten": _number(pa.Check.in_range(0, 100)),
        # TMDB
        "tmdb_tmdb_id": _number(pa.Check.ge(1)),
        "tmdb_title": _text(),
        "tmdb_original_title": _text(),
        "tmdb_release_date": _text(),
        "tmdb_popularity": _number(pa.Check.ge(0)),
        "tmdb_vote_average": _number(pa.Check.in_range(0, 10)),
        "tmdb_vote_count": _number(pa.Check.ge(0)),
        # The Numbers
        "numbers_rank": _number(pa.Check.ge(1)),
        "numbers_title": _text(),
        "numbers_domestic_box_office": _number(pa.Check.ge(0)),
        "numbers_international_box_office": _number(pa.Check.ge(0)),
        "numbers_worldwide_box_office": _number(pa.Check.ge(0)),
        "numbers_domestic_share": _number(pa.Check.in_range(0, 100)),
        # Rotten Tomatoes
        "rotten_title": _text(),
        "rotten_genre": _text(),
        "rotten_director": _text(),
        "rotten_original_language": _text(),
        "rotten_summary": _text(),
        "rotten_critic_reviews_count": _number(pa.Check.ge(0)),
        "rotten_critic_score_percentage": _number(pa.Check.in_range(0, 100)),
        "rotten_audience_score_percentage": _number(pa.Check.in_range(0, 100)),
        "rotten_is_audience_rating_verified": pa.Column(
            checks=pa.Check.isin([True, False]), nullable=True
        ),
        "rotten_audience_rating_count": _number(pa.Check.ge(0)),
        "rotten_release_date_theaters_month": _number(pa.Check.in_range(1, 12)),
        "rotten_runtime_hour": _number(pa.Check.ge(0)),
        "rotten_runtime_minutes": _number(pa.Check.in_range(0, 59)),
    },
    checks=[
        pa.Check(_no_duplicate_movie, error="no duplicate movie (normalized title + year)"),
        pa.Check(_n_sources_matches_flags, error="n_sources equals the number of in_* flags"),
    ],
    strict=True,  # a new or renamed column must be described here first
)


def validate_raw(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """Check one raw source. lazy=True reports every problem, not only the first."""
    return RAW_SCHEMAS[source].validate(df, lazy=True)


def validate_master(df: pd.DataFrame) -> pd.DataFrame:
    """Check the master table before it is written to disk."""
    return MASTER_SCHEMA.validate(df, lazy=True)
