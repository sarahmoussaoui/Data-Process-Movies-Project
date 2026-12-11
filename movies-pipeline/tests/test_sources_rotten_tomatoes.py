"""Tests for the Rotten Tomatoes collector. The website is replaced by a fake one: no internet."""

from datetime import date

import pandas as pd
import pytest
import requests

from movies_pipeline.sources import rotten_tomatoes as rt

SETTINGS = {
    "base_url": "https://rt.example.com",
    "movie_url": "/m/{slug}",
    "user_agent": "test-agent",
    "request_timeout_seconds": 15,
    "request_delay_seconds": 0,
    "max_requests_per_run": 300,
    "min_vote_count": 100,
    "recheck_after_days": 30,
}

TODAY = date(2026, 12, 4)


def movie_page(title, theaters="Apr 26, 2019, Wide", critics="94%", audience="90%"):
    return f"""
    <html><body>
      <rt-text slot="title" size="1.25,1.75" context="heading">{title}</rt-text>
      <rt-text data-qa="synopsis-value">A summary.</rt-text>
      <rt-text slot="critics-score">{critics}</rt-text>
      <rt-link slot="critics-reviews">550 Reviews</rt-link>
      <rt-text slot="audience-score">{audience}</rt-text>
      <rt-link slot="audience-reviews">50,000+ Verified Ratings</rt-link>
      <div class="category-wrap" data-qa="item">
        <dt class="key">Director</dt>
        <dd data-qa="item-value-group">Some Director</dd>
      </div>
      <div class="category-wrap" data-qa="item">
        <dt class="key">Release Date (Theaters)</dt>
        <dd data-qa="item-value-group">{theaters}</dd>
      </div>
    </body></html>
    """


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda seconds: None)


@pytest.fixture
def fake_site(monkeypatch):
    """A fake website. Fill fake_site.pages with {slug: html}. fake_site.requested lists the slugs."""

    class Site:
        def __init__(self):
            self.pages = {}
            self.requested = []
            self.blocked = False

    site = Site()

    class FakeResponse:
        def __init__(self, text, status_code=200):
            self.text = text
            self.status_code = status_code

    def fake_get(url, **kwargs):
        slug = url.removeprefix("https://rt.example.com/m/")
        site.requested.append(slug)
        if site.blocked:
            return FakeResponse("forbidden", 403)
        if slug in site.pages:
            return FakeResponse(site.pages[slug])
        return FakeResponse("not found", 404)

    monkeypatch.setattr(requests, "get", fake_get)
    return site


def candidates(*movies):
    """movies: (tmdb_id, title, year)."""
    return pd.DataFrame(movies, columns=["tmdb_id", "title", "year"])


# ---------------------------------------------------------
# Small functions
# ---------------------------------------------------------


def test_make_slug():
    assert rt.make_slug("Avengers: Endgame") == "avengers_endgame"
    assert rt.make_slug("Mission: Impossible - Fallout") == "mission_impossible_fallout"
    assert rt.make_slug("Don't Look Up") == "dont_look_up"
    assert rt.make_slug("기생충") == ""


def test_make_slug_turns_hyphens_into_separators():
    assert rt.make_slug("  Spider-Man:  No Way Home ") == "spider_man_no_way_home"


def test_make_slug_removes_accents_and_spells_out_ampersands():
    assert rt.make_slug("Pokémon Detective Pikachu") == "pokemon_detective_pikachu"
    assert rt.make_slug("Hobbs & Shaw") == "hobbs_and_shaw"


def test_parse_movie_page_reads_scores_and_movie_info():
    movie = rt.parse_movie_page(movie_page("Avengers: Endgame"))

    assert movie["Title"] == "Avengers: Endgame"
    assert movie["Critics score"] == "94%"
    assert movie["Audience reviews"] == "50,000+ Verified Ratings"
    assert movie["Director"].strip() == "Some Director"
    assert rt.theatrical_year(movie) == 2019


def test_parse_movie_page_without_title_is_not_a_movie():
    assert rt.parse_movie_page("<html><body>Page not found</body></html>") is None


# ---------------------------------------------------------
# fetch_rotten_tomatoes
# ---------------------------------------------------------


def test_a_page_that_does_not_exist_is_remembered_but_not_saved(fake_site):
    movies, attempts = rt.fetch_rotten_tomatoes(candidates((1, "Unknown Film", 2020)), SETTINGS)

    assert len(movies) == 0
    assert attempts["status"].tolist() == ["not_found"]
    assert fake_site.requested == ["unknown_film", "unknown_film_2020"]


def test_a_page_of_the_right_year_needs_one_request(fake_site):
    fake_site.pages = {"avengers_endgame": movie_page("Avengers: Endgame")}

    movies, attempts = rt.fetch_rotten_tomatoes(
        candidates((299534, "Avengers: Endgame", 2019)), SETTINGS, today=TODAY
    )

    assert fake_site.requested == ["avengers_endgame"]
    assert movies.loc[0, "Title"] == "Avengers: Endgame"
    assert movies.loc[0, "rt_slug"] == "avengers_endgame"
    assert movies.loc[0, "tmdb_id"] == 299534
    assert attempts.to_dict("records") == [
        {
            "tmdb_id": 299534,
            "rt_slug": "avengers_endgame",
            "status": "found",
            "checked_on": "2026-12-04",
        }
    ]


def test_a_page_of_another_year_is_replaced_by_the_page_with_the_year(fake_site):
    fake_site.pages = {
        "joker": movie_page("Joker (old film)", theaters="Feb 27, 1989"),
        "joker_2019": movie_page("Joker", theaters="Oct 4, 2019, Wide"),
    }

    movies, attempts = rt.fetch_rotten_tomatoes(candidates((475557, "Joker", 2019)), SETTINGS)

    assert fake_site.requested == ["joker", "joker_2019"]
    assert movies["Title"].tolist() == ["Joker"]
    assert attempts.loc[0, "rt_slug"] == "joker_2019"


def test_a_page_without_theatrical_date_is_replaced_by_the_page_with_the_year(fake_site):
    fake_site.pages = {
        "joker": movie_page("Joker", theaters="").replace("Release Date (Theaters)", "Rating"),
        "joker_2019": movie_page("Joker", theaters="Oct 4, 2019, Wide"),
    }

    movies, _ = rt.fetch_rotten_tomatoes(candidates((475557, "Joker", 2019)), SETTINGS)

    assert fake_site.requested == ["joker", "joker_2019"]
    assert movies.loc[0, "rt_slug"] == "joker_2019"
    assert rt.theatrical_year(movies.loc[0].to_dict()) == 2019


def test_a_page_without_theatrical_date_is_kept_when_there_is_no_page_with_the_year(fake_site):
    fake_site.pages = {
        "streaming_film": movie_page("Streaming Film").replace("Release Date (Theaters)", "Rating")
    }

    movies, attempts = rt.fetch_rotten_tomatoes(candidates((7, "Streaming Film", 2022)), SETTINGS)

    assert fake_site.requested == ["streaming_film", "streaming_film_2022"]
    assert movies["rt_slug"].tolist() == ["streaming_film"]
    assert attempts["status"].tolist() == ["found"]


def test_the_request_budget_stops_the_run(fake_site):
    many = candidates(*[(n, f"Film {n}", 2020) for n in range(10)])

    _, attempts = rt.fetch_rotten_tomatoes(many, SETTINGS, max_requests=4)

    assert len(fake_site.requested) == 4  # 2 requests per unknown film
    assert len(attempts) == 2


def test_a_refusal_from_the_site_stops_the_run_and_is_not_recorded_as_not_found(fake_site):
    fake_site.blocked = True

    movies, attempts = rt.fetch_rotten_tomatoes(candidates((1, "Any Film", 2020)), SETTINGS)

    assert len(movies) == 0
    assert len(attempts) == 0
    assert attempts.attrs["refused"]


# ---------------------------------------------------------
# select_candidates
# ---------------------------------------------------------


def cleaned_tables():
    tmdb = pd.DataFrame(
        {
            "tmdb_id": [1, 2, 3, 4, 5],
            "title": ["Dune", "Small Film", "Joker", "Tenet", "기생충"],
            "release_year": [2021, 2021, 2019, 2020, 2019],
            "vote_count": [9000, 5, 20000, 8000, 15000],
        }
    )
    rotten = pd.DataFrame({"title": ["DUNE"], "release_date_theaters_year": [2021]})
    attempts = pd.DataFrame(columns=rt.ATTEMPT_COLUMNS)
    return tmdb, rotten, attempts


def test_select_candidates_keeps_voted_movies_not_collected_yet_most_voted_first():
    tmdb, rotten, attempts = cleaned_tables()

    selected = rt.select_candidates(tmdb, rotten, attempts, SETTINGS, today=TODAY)

    # Dune is already collected, Small Film has too few votes, 기생충 has no usable address.
    assert selected["title"].tolist() == ["Joker", "Tenet"]
    assert list(selected.columns) == ["tmdb_id", "title", "year"]


def test_select_candidates_skips_recent_lookups_and_retries_old_ones():
    tmdb, rotten, _ = cleaned_tables()
    attempts = pd.DataFrame(
        [
            {"tmdb_id": 3, "rt_slug": "joker", "status": "not_found", "checked_on": "2026-12-01"},
            {"tmdb_id": 4, "rt_slug": "tenet", "status": "not_found", "checked_on": "2026-09-01"},
        ]
    )

    selected = rt.select_candidates(tmdb, rotten, attempts, SETTINGS, today=TODAY)

    assert selected["title"].tolist() == ["Tenet"]
