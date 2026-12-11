"""Collect critic and audience scores from Rotten Tomatoes (https://www.rottentomatoes.com/).

The site has no list to download, so the page of a movie is looked up from its TMDB title:
"Avengers: Endgame" -> /m/avengers_endgame. Because this is a guess:

- many pages do not exist: they are recorded as "not found" and never saved as empty rows;
- a title can lead to another movie with the same name (another "Joker" instead of the
  2019 one): unless the page found shows a theatrical release in the expected year, the
  address with the year (/m/joker_2019) is tried as well, and preferred when it exists;
- every look-up is remembered, so a later run does not ask for the same page again.
"""

import logging
import re
import time
import unicodedata
from datetime import date, timedelta
from typing import Any

import pandas as pd
from bs4 import BeautifulSoup

from movies_pipeline.matching.normalize import normalize_title
from movies_pipeline.sources import http

logger = logging.getLogger("movies_pipeline")

THEATERS = "Release Date (Theaters)"
ATTEMPT_COLUMNS = ["tmdb_id", "rt_slug", "status", "checked_on"]


def make_slug(title: str) -> str:
    """Turn a title into the last part of a movie address, the way the site writes it.

    "Spider-Man: No Way Home" -> "spider_man_no_way_home"
    Lowercase, accents removed, "&" written "and", hyphens and spaces become "_",
    every other symbol is dropped.
    """
    text = unicodedata.normalize("NFKD", str(title).lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.replace("&", " and ")
    text = re.sub(r"[-\u2013\u2014]", " ", text)  # hyphen, en dash, em dash
    text = re.sub(r"[^a-z0-9\s]", "", text)
    return re.sub(r"\s+", "_", text.strip())


def _text(soup: BeautifulSoup, tag: str, attrs: dict) -> str | None:
    element = soup.find(tag, attrs=attrs)
    return (element.get_text(strip=True) or None) if element else None


def parse_movie_page(html: str) -> dict | None:
    """Return the fields of a movie page, or None when the page shows no movie title."""
    soup = BeautifulSoup(html, "lxml")

    title = _text(soup, "rt-text", {"slot": "title", "size": "1.25,1.75", "context": "heading"})
    if title is None:
        return None

    movie = {
        "Title": title,
        "Summary": _text(soup, "rt-text", {"data-qa": "synopsis-value"}),
        "Critics score": _text(soup, "rt-text", {"slot": "critics-score"}),
        "Critics reviews": _text(soup, "rt-link", {"slot": "critics-reviews"}),
        "Audience score": _text(soup, "rt-text", {"slot": "audience-score"}),
        "Audience reviews": _text(soup, "rt-link", {"slot": "audience-reviews"}),
    }

    # The "Movie info" block: its entries differ from one movie to another.
    for item in soup.find_all("div", class_="category-wrap", attrs={"data-qa": "item"}):
        key = item.find("dt", class_="key")
        value = item.find("dd", attrs={"data-qa": "item-value-group"})
        if key is None or value is None:
            continue
        movie[key.get_text().replace("\n", "")] = value.get_text().replace("\n", "")

    return movie


def theatrical_year(movie: dict) -> int | None:
    """Return the year of the theatrical release shown on the page, when there is one."""
    found = re.search(r"\b(\d{4})\b", str(movie.get(THEATERS) or ""))
    return int(found.group(1)) if found else None


def fetch_movie(slug: str, settings: dict[str, Any]) -> dict | None:
    """Return the fields of /m/<slug>, or None when the page does not exist."""
    try:
        response = http.get(
            settings["base_url"] + settings["movie_url"].format(slug=slug),
            headers={"User-Agent": settings["user_agent"]},
            timeout=settings["request_timeout_seconds"],
        )
    except http.SourceError as error:
        if error.status_code == 404:
            return None
        raise
    return parse_movie_page(response.text)


def select_candidates(
    tmdb: pd.DataFrame,
    rotten: pd.DataFrame,
    attempts: pd.DataFrame,
    settings: dict[str, Any],
    today: date | None = None,
) -> pd.DataFrame:
    """Choose the TMDB movies to look up, most voted first. Returns tmdb_id, title, year.

    tmdb and rotten are the cleaned tables. A movie is a candidate when it has enough
    votes, is not in the Rotten Tomatoes data yet, and was not looked up recently.
    """
    today = today or date.today()
    key = ["title_normalized", "year"]

    movies = tmdb.rename(columns={"release_year": "year"})
    movies = movies[movies["vote_count"] >= settings["min_vote_count"]].copy()
    movies["title_normalized"] = movies["title"].map(normalize_title)
    movies = movies[movies["title_normalized"] != ""]

    collected = pd.DataFrame(
        {
            "title_normalized": rotten["title"].map(normalize_title),
            "year": rotten["release_date_theaters_year"],
        }
    ).drop_duplicates()
    movies = movies.merge(collected, on=key, how="left", indicator=True)
    movies = movies[movies["_merge"] == "left_only"]

    oldest_valid_check = (today - timedelta(days=settings["recheck_after_days"])).isoformat()
    recent = attempts.loc[attempts["checked_on"].astype(str) > oldest_valid_check, "tmdb_id"]
    movies = movies[~movies["tmdb_id"].isin(recent)]

    movies = movies.sort_values(["vote_count", "tmdb_id"], ascending=[False, True])
    return movies[["tmdb_id", "title", "year"]].reset_index(drop=True)


def fetch_rotten_tomatoes(
    candidates: pd.DataFrame,
    settings: dict[str, Any],
    max_requests: int | None = None,
    today: date | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Look up the candidate movies (columns tmdb_id, title, year), in order.

    Returns two tables: the movies found (one row per page, with the address used and the
    TMDB id it was looked up from), and the look-ups made (found or not), to be remembered.
    Stops when max_requests is reached, or when the site refuses to answer. In that last
    case the table of look-ups carries the mark attrs["refused"] = True.
    """
    budget = settings["max_requests_per_run"] if max_requests is None else max_requests
    checked_on = (today or date.today()).isoformat()
    delay = settings["request_delay_seconds"]

    movies, attempts, requests_made, refused = [], [], 0, False
    for candidate in candidates.itertuples(index=False):
        if requests_made >= budget:
            break

        slug = make_slug(candidate.title)
        if not slug:
            continue
        year = int(candidate.year)

        try:
            movie = fetch_movie(slug, settings)
            requests_made += 1
            time.sleep(delay)

            # Not found, or not confirmed as the movie of that year (another year, or no
            # theatrical date on the page): try the address that includes the year.
            if movie is None or theatrical_year(movie) != year:
                dated_slug = f"{slug}_{year}"
                dated_movie = fetch_movie(dated_slug, settings)
                requests_made += 1
                time.sleep(delay)
                if dated_movie is not None:
                    movie, slug = dated_movie, dated_slug
        except http.SourceError as error:
            logger.warning("rotten_tomatoes: stopped early, the site refused to answer (%s)", error)
            refused = True
            break

        attempts.append(
            {
                "tmdb_id": candidate.tmdb_id,
                "rt_slug": slug,
                "status": "found" if movie else "not_found",
                "checked_on": checked_on,
            }
        )
        if movie:
            movies.append({**movie, "rt_slug": slug, "tmdb_id": candidate.tmdb_id})

    logger.info(
        "rotten_tomatoes: %d movies looked up with %d requests, %d found",
        len(attempts),
        requests_made,
        len(movies),
    )
    lookups = pd.DataFrame(attempts, columns=ATTEMPT_COLUMNS)
    lookups.attrs["refused"] = refused
    return pd.DataFrame(movies), lookups
