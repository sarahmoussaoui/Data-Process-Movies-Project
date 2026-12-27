"""Tests for The Numbers collector. The website is replaced by a fake one: no internet."""

import pandas as pd
import pytest
import requests

from movies_pipeline import validate
from movies_pipeline.sources import the_numbers

SETTINGS = {
    "base_url": "https://numbers.example.com",
    "yearly_url": "/records/released-in-{year}",
    "user_agent": "test-agent",
    "request_timeout_seconds": 15,
    "request_delay_seconds": 0,
}

YEAR_PAGE = """
<html><body><table>
  <tr><th>Rank</th><th>Movie</th><th>Worldwide</th><th>Domestic</th><th>Intl</th><th>Share</th></tr>
  <tr><td>1</td><td><a href="/movie/Big-Hit-({year})">Big Hit</a></td>
      <td>$400</td><td>$100</td><td>$300</td><td>25.0%</td></tr>
  <tr><td>2</td><td><a href="/movie/Very-Long-Tit-({year})">Very Long Tit..</a></td>
      <td>$90</td><td>$60</td><td>$30</td><td>66.7%</td></tr>
</table></body></html>
"""

MOVIE_TITLES = {
    "/movie/Big-Hit-(2025)": "Big Hit (2025)",
    "/movie/Very-Long-Tit-(2025)": "Very Long Title (2025)",
    "/movie/Big-Hit-(2026)": "Big Hit (2026)",
    "/movie/Very-Long-Tit-(2026)": "Very Long Title (2026)",
}


class FakeResponse:
    def __init__(self, text, status_code=200):
        self.text = text
        self.status_code = status_code


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda seconds: None)


@pytest.fixture
def fake_site(monkeypatch):
    """A fake website with two movies per year. Returns the list of addresses requested."""
    requested = []

    def fake_get(url, **kwargs):
        requested.append(url)
        path = url.removeprefix(SETTINGS["base_url"])
        if path.startswith("/records/released-in-"):
            return FakeResponse(YEAR_PAGE.format(year=path[-4:]))
        if path in MOVIE_TITLES:
            return FakeResponse(f"<html><body><h1>{MOVIE_TITLES[path]}</h1></body></html>")
        return FakeResponse("not found", status_code=404)

    monkeypatch.setattr(requests, "get", fake_get)
    return requested


def test_parse_year_table_reads_every_movie_and_skips_the_header():
    rows = the_numbers.parse_year_table(YEAR_PAGE.format(year=2025), SETTINGS["base_url"])

    assert len(rows) == 2
    assert rows[0] == {
        "rank": "1",
        "title": "Big Hit",
        "worldwide_box_office": "$400",
        "domestic_box_office": "$100",
        "international_box_office": "$300",
        "domestic_share": "25.0%",
        "url": "https://numbers.example.com/movie/Big-Hit-(2025)",
    }


def test_parse_year_table_without_table_returns_nothing():
    assert the_numbers.parse_year_table("<html><body>Maintenance</body></html>", "") == []


def test_fetch_the_numbers_stops_when_a_yearly_page_lists_no_movie(monkeypatch):
    monkeypatch.setattr(
        requests, "get", lambda url, **kwargs: FakeResponse("<html><body>Maintenance</body></html>")
    )

    with pytest.raises(the_numbers.http.SourceError, match="lists no movie"):
        the_numbers.fetch_the_numbers(2025, 2025, SETTINGS)


def test_fetch_the_numbers_reads_the_full_title_from_the_movie_page(fake_site):
    movies = the_numbers.fetch_the_numbers(2025, 2026, SETTINGS)

    assert len(movies) == 4
    assert list(movies.columns) == the_numbers.COLUMNS
    assert movies.loc[1, "title"] == "Very Long Tit.."
    assert movies.loc[1, "title_url"] == "Very Long Title (2025)"
    assert len(fake_site) == 2 + 4  # 2 yearly pages + 4 movie pages


def test_fetch_the_numbers_does_not_visit_a_movie_page_twice(fake_site):
    known = {"https://numbers.example.com/movie/Big-Hit-(2025)": "Big Hit (2025)"}

    movies = the_numbers.fetch_the_numbers(2025, 2025, SETTINGS, known_titles=known)

    assert len(movies) == 2
    assert len(fake_site) == 1 + 1  # the yearly page + the only unknown movie page


def test_fetch_the_numbers_leaves_out_movies_beyond_the_visit_limit(fake_site):
    movies = the_numbers.fetch_the_numbers(2025, 2025, SETTINGS, max_new_titles=1)

    assert list(movies["title_url"]) == ["Big Hit (2025)"]


def test_fetch_the_numbers_skips_a_movie_page_that_fails(fake_site, monkeypatch):
    monkeypatch.delitem(MOVIE_TITLES, "/movie/Very-Long-Tit-(2025)")

    movies = the_numbers.fetch_the_numbers(2025, 2025, SETTINGS)

    assert list(movies["title_url"]) == ["Big Hit (2025)"]


def test_movie_title_always_has_one_space_before_the_year():
    """Seen on 16 December 2026: new pages gave "Avengers: Doomsday(2026)"."""
    year_in_its_own_tag = "<html><h1>Avengers: Doomsday <span>(2026)</span></h1></html>"
    no_space = "<html><h1>Dune: Part Three(2026)</h1></html>"
    two_spaces = "<html><h1>Big Hit  (2025)</h1></html>"
    already_right = "<html><h1>Avengers: Endgame (2019)</h1></html>"

    assert the_numbers.parse_movie_title(year_in_its_own_tag) == "Avengers: Doomsday (2026)"
    assert the_numbers.parse_movie_title(no_space) == "Dune: Part Three (2026)"
    assert the_numbers.parse_movie_title(two_spaces) == "Big Hit (2025)"
    assert the_numbers.parse_movie_title(already_right) == "Avengers: Endgame (2019)"


def test_repaired_titles_pass_the_raw_validation():
    titles = pd.Series(
        [
            the_numbers.parse_movie_title("<h1>Avengers: Doomsday<a>(2026)</a></h1>"),
            the_numbers.parse_movie_title(
                "<h1>Chiikawa the Movie (\u6620\u753b\u3061\u3044\u304b\u308f)(2026)</h1>"
            ),
        ]
    )

    assert titles.str.match(validate.TITLE_WITH_YEAR).all()
    assert the_numbers.parse_movie_title("<html><p>no heading</p></html>") is None
