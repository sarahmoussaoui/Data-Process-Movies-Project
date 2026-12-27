"""Collect box-office figures from The Numbers (https://www.the-numbers.com/).

For each release year, one page lists the 100 highest-grossing movies. The title in that
list can be shortened, so the full title ("Title (year)") is read from the page of each movie.
A movie page is only visited the first time the movie is seen.
"""

import logging
import re
import time
from typing import Any
from urllib.parse import urljoin

import pandas as pd
from bs4 import BeautifulSoup

from movies_pipeline.sources import http

logger = logging.getLogger("movies_pipeline")

COLUMNS = [
    "rank",
    "title",
    "worldwide_box_office",
    "domestic_box_office",
    "international_box_office",
    "domestic_share",
    "url",
    "title_url",
]


def parse_year_table(html: str, base_url: str) -> list[dict]:
    """Return one row per movie of a yearly page (without the full title)."""
    table = BeautifulSoup(html, "html.parser").find("table")
    if table is None:
        return []

    rows = []
    for line in table.find_all("tr"):
        cells = line.find_all("td")
        if len(cells) < 6:  # header lines use <th>, not <td>
            continue
        link = cells[1].find("a")
        rows.append(
            {
                "rank": cells[0].get_text(strip=True),
                "title": cells[1].get_text(strip=True),
                "worldwide_box_office": cells[2].get_text(strip=True),
                "domestic_box_office": cells[3].get_text(strip=True),
                "international_box_office": cells[4].get_text(strip=True),
                "domestic_share": cells[5].get_text(strip=True),
                "url": urljoin(base_url, link["href"]) if link else None,
            }
        )
    return rows


def parse_movie_title(html: str) -> str | None:
    """Return the heading of a movie page, for example "Avengers: Endgame (2019)".

    The year is always returned as " (YYYY)", with one space before it. On some pages the
    year sits in its own tag, or is written right after the title; read as it is, the
    heading would then be "Avengers: Doomsday(2026)" and the raw data would fail validation.
    """
    heading = BeautifulSoup(html, "html.parser").find("h1")
    if heading is None:
        return None
    title = " ".join(heading.get_text(strip=True).split())
    return re.sub(r"\s*(\(\d{4}\))$", r" \1", title) or None


def fetch_the_numbers(
    start_year: int,
    end_year: int,
    settings: dict[str, Any],
    known_titles: dict[str, str] | None = None,
    max_new_titles: int | None = None,
) -> pd.DataFrame:
    """Download the yearly lists from start_year to end_year (both included).

    known_titles maps the address of a movie page to its full title, for the movies
    collected before: their pages are not requested again.
    max_new_titles limits the number of movie pages visited in this run.
    A movie whose full title is still unknown at the end is left out; it will be
    picked up by a later run.
    """
    titles = dict(known_titles or {})
    headers = {"User-Agent": settings["user_agent"]}
    timeout = settings["request_timeout_seconds"]
    delay = settings["request_delay_seconds"]

    rows = []
    for year in range(start_year, end_year + 1):
        address = settings["base_url"] + settings["yearly_url"].format(year=year)
        response = http.get(address, headers=headers, timeout=timeout)
        year_rows = parse_year_table(response.text, settings["base_url"])
        if not year_rows:
            # Stop here: the lists replace the stored ones, so an unreadable page
            # must not silently remove a whole year.
            raise http.SourceError(f"{address} lists no movie: the page layout may have changed")
        logger.info("the_numbers: year %d, %d movies listed", year, len(year_rows))
        rows.extend(year_rows)
        time.sleep(delay)

    visited = 0
    for row in rows:
        address = row["url"]
        if address is None or address in titles:
            continue
        if max_new_titles is not None and visited >= max_new_titles:
            break
        visited += 1
        try:
            title = parse_movie_title(http.get(address, headers=headers, timeout=timeout).text)
        except http.SourceError as error:
            logger.warning("the_numbers: movie page skipped (%s)", error)
            title = None
        if title:
            titles[address] = title
        time.sleep(delay)

    for row in rows:
        row["title_url"] = titles.get(row["url"])
    complete = [row for row in rows if row["title_url"]]
    logger.info(
        "the_numbers: %d movie pages visited, %d movies kept, %d left for a later run",
        visited,
        len(complete),
        len(rows) - len(complete),
    )

    return pd.DataFrame(complete, columns=COLUMNS)
