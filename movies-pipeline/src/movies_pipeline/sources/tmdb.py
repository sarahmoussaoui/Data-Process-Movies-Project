"""Collect movies from the TMDB API (https://developer.themoviedb.org/).

For each release year, the "discover" endpoint lists the movies by decreasing popularity,
20 per page. The API serves at most 500 pages per query, so at most 10,000 movies per year.
"""

import logging
import os
import time
from typing import Any

import pandas as pd
from dotenv import load_dotenv

from movies_pipeline.config import PROJECT_ROOT
from movies_pipeline.sources import http

logger = logging.getLogger("movies_pipeline")

# Raw column -> field of the API answer.
FIELDS = {
    "tmdb_id": "id",
    "title": "title",
    "original_title": "original_title",
    "popularity": "popularity",
    "vote_average": "vote_average",
    "vote_count": "vote_count",
    "release_date": "release_date",
    "original_language": "original_language",
    "genre_ids": "genre_ids",
    "adult": "adult",
}


def read_api_key(env_name: str = "TMDB_API_KEY") -> str:
    """Return the API key from the environment, or from the .env file at the project root."""
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.environ.get(env_name)
    if not api_key:
        raise http.SourceError(
            f"{env_name} is not set. Create a .env file at the project root "
            f"containing the line {env_name}=your_key (this file is never committed)."
        )
    return api_key


def fetch_page(year: int, page: int, api_key: str, settings: dict[str, Any]) -> dict:
    """Return one page of the movies released in a given year."""
    response = http.get(
        settings["base_url"] + settings["endpoint"],
        params={
            "api_key": api_key,
            "primary_release_year": year,
            "sort_by": settings["sort_by"],
            "page": page,
        },
        timeout=settings["request_timeout_seconds"],
    )
    return response.json()


def fetch_tmdb(
    start_year: int,
    end_year: int,
    api_key: str,
    settings: dict[str, Any],
    max_pages: int | None = None,
) -> pd.DataFrame:
    """Download the movies released from start_year to end_year (both included).

    max_pages limits the number of pages per year (useful for a quick test).
    The same movie can appear twice: popularity changes while the pages are being
    read, so a movie can move from one page to the next. The cleaning step removes
    these duplicates.
    """
    page_limit = min(max_pages or settings["max_pages_per_year"], settings["max_pages_per_year"])

    rows = []
    for year in range(start_year, end_year + 1):
        first_page = fetch_page(year, 1, api_key, settings)
        total_pages = min(first_page["total_pages"], page_limit)

        for page in range(1, total_pages + 1):
            data = first_page if page == 1 else fetch_page(year, page, api_key, settings)
            for movie in data["results"]:
                rows.append({column: movie.get(field) for column, field in FIELDS.items()})
            time.sleep(settings["request_delay_seconds"])

        logger.info(
            "tmdb: year %d, %d pages read (%d movies listed by the API)",
            year,
            total_pages,
            first_page["total_results"],
        )

    return pd.DataFrame(rows, columns=list(FIELDS))
