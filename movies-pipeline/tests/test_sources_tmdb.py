"""Tests for the TMDB collector. The API is replaced by a fake one: no internet, no key."""

import pytest
import requests

from movies_pipeline.sources import tmdb

SETTINGS = {
    "base_url": "https://api.example.com/3",
    "endpoint": "/discover/movie",
    "sort_by": "popularity.desc",
    "max_pages_per_year": 500,
    "request_timeout_seconds": 30,
    "request_delay_seconds": 0,
}


class FakeResponse:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


@pytest.fixture
def fake_api(monkeypatch):
    """A fake TMDB with 3 pages of 2 movies for every year. Returns the list of calls made."""
    calls = []

    def fake_get(url, params, **kwargs):
        calls.append({"url": url, "params": params, **kwargs})
        year, page = params["primary_release_year"], params["page"]
        movies = [
            {
                "id": year * 100 + page * 10 + n,
                "title": f"Movie {year}-{page}-{n}",
                "original_title": f"Movie {year}-{page}-{n}",
                "popularity": 1.5,
                "vote_average": 6.0,
                "vote_count": 10,
                "release_date": f"{year}-01-01",
                "original_language": "en",
                "genre_ids": [18],
                "adult": False,
            }
            for n in range(2)
        ]
        return FakeResponse({"total_pages": 3, "total_results": 6, "results": movies})

    monkeypatch.setattr(requests, "get", fake_get)
    return calls


def test_fetch_tmdb_reads_every_page_of_every_year(fake_api):
    movies = tmdb.fetch_tmdb(2025, 2026, "KEY", SETTINGS)

    assert len(movies) == 2 * 3 * 2  # 2 years x 3 pages x 2 movies
    assert list(movies.columns) == list(tmdb.FIELDS)
    assert movies["tmdb_id"].is_unique
    assert len(fake_api) == 6  # page 1 is not requested twice


def test_fetch_tmdb_respects_the_page_limit(fake_api):
    movies = tmdb.fetch_tmdb(2026, 2026, "KEY", SETTINGS, max_pages=1)

    assert len(movies) == 2
    assert len(fake_api) == 1


def test_fetch_tmdb_sends_the_key_and_a_timeout_with_every_request(fake_api):
    tmdb.fetch_tmdb(2026, 2026, "KEY", SETTINGS)

    assert all(call["params"]["api_key"] == "KEY" for call in fake_api)
    assert all(call["timeout"] == 30 for call in fake_api)


def test_read_api_key_explains_what_to_do_when_the_key_is_missing(monkeypatch):
    monkeypatch.setattr(tmdb, "load_dotenv", lambda path: None)
    monkeypatch.delenv("TMDB_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="TMDB_API_KEY is not set"):
        tmdb.read_api_key()


def test_read_api_key_reads_the_environment(monkeypatch):
    monkeypatch.setattr(tmdb, "load_dotenv", lambda path: None)
    monkeypatch.setenv("TMDB_API_KEY", "abc")

    assert tmdb.read_api_key() == "abc"
