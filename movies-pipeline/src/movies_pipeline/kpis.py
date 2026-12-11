"""Key indicators (KPIs) of the project. Each KPI is a function with a test.

A KPI is a figure quoted in the report and shown at the top of the application. Its
definition is written here once, so that two people cannot compute it differently.

Every function takes the analysis table (one row per movie, see README) and returns one
number. Common rules:
- Period: the movies of the table given. The application passes the movies of the release
  years chosen by the user (2019 to 2026 by default).
- When the population is empty, or too small for the formula, the result is NaN: never an
  error, never a misleading 0.

The detailed tables behind these figures (by genre, by year, by language) are in the
package movies_pipeline.analysis.
"""

import pandas as pd

from movies_pipeline.analysis import box_office, ratings


def median_worldwide_box_office(df: pd.DataFrame) -> float:
    """Median worldwide box office, in US dollars.

    Population: movies with a box office, that is the movies of The Numbers (the 100
    highest-grossing movies of each release year).
    Excluded: every movie outside those yearly rankings. This is the median of successful
    movies, not of all movies.
    """
    return float(pd.to_numeric(df["worldwide_box_office"], errors="coerce").median())


def votes_box_office_correlation(df: pd.DataFrame) -> float:
    """Link between the number of TMDB votes and the worldwide box office.

    Unit: Spearman rank correlation, from -1 to 1 (0 = no link, 1 = same ranking).
    Population: movies that have both a number of TMDB votes and a box office.
    Excluded: movies of The Numbers that were not matched to a TMDB movie.
    NaN with fewer than 3 movies.
    """
    return float(box_office.correlation_with_box_office(df).loc["vote_count", "spearman"])


def critics_audience_agreement(df: pd.DataFrame) -> float:
    """Agreement between the critic score and the audience score of Rotten Tomatoes.

    Unit: Spearman rank correlation, from -1 to 1 (1 = both sides rank the movies alike).
    Population: movies found in TMDB and Rotten Tomatoes that have both scores.
    Excluded: Rotten Tomatoes pages that were not matched to a TMDB movie.
    NaN with fewer than 3 movies.
    """
    return float(ratings.score_agreement(ratings.rotten_sample(df))["spearman"])


def median_gap(df: pd.DataFrame) -> float:
    """Median gap between audience and critics, in points (audience score - critic score).

    Positive: the audience rates the movies higher than the critics.
    Population and exclusions: as critics_audience_agreement.
    """
    return float(ratings.gap_summary(ratings.rotten_sample(df))["median_gap"])


def large_gap_share(df: pd.DataFrame, threshold: float = 20) -> float:
    """Share of movies, in %, where audience and critics differ by more than threshold points.

    Population and exclusions: as critics_audience_agreement.
    """
    summary = ratings.gap_summary(ratings.rotten_sample(df), large_gap=threshold)
    return float(summary["pct_large_gap"])
