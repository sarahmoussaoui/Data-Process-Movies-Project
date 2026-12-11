"""Tests for the shared request function: timeout, error check, retries."""

import pytest
import requests

from movies_pipeline.sources import http


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self.payload = payload
        self.text = text

    def json(self):
        return self.payload


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda seconds: None)


def answer_with(monkeypatch, answers):
    """Make requests.get return (or raise) the given answers, one per call. Returns the calls."""
    calls = []
    remaining = list(answers)

    def fake_get(url, **kwargs):
        calls.append({"url": url, **kwargs})
        answer = remaining.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(requests, "get", fake_get)
    return calls


def use_retry_settings(monkeypatch, **settings):
    """Replace the [http] section of config.toml for one test."""
    values = {"retry_status_codes": [429, 500, 502, 503, 504], "attempts": 3, "wait_seconds": 2.0}
    monkeypatch.setattr(http, "retry_settings", lambda: {**values, **settings})


def test_retry_settings_come_from_config_toml():
    settings = http.retry_settings()

    assert 429 in settings["retry_status_codes"]
    assert 404 not in settings["retry_status_codes"]
    assert settings["attempts"] >= 1
    assert settings["wait_seconds"] >= 0


def test_get_follows_the_status_codes_of_the_configuration(monkeypatch):
    # With this configuration 404 is tried again, and 503 is not.
    use_retry_settings(monkeypatch, retry_status_codes=[404], attempts=2)

    calls = answer_with(monkeypatch, [FakeResponse(404), FakeResponse(200, text="ok")])
    assert http.get("https://example.com/page").text == "ok"
    assert len(calls) == 2

    calls = answer_with(monkeypatch, [FakeResponse(503)])
    with pytest.raises(http.SourceError):
        http.get("https://example.com/page")
    assert len(calls) == 1


def test_get_follows_the_number_of_attempts_of_the_configuration(monkeypatch):
    use_retry_settings(monkeypatch, attempts=5)
    calls = answer_with(monkeypatch, [FakeResponse(503)] * 5)

    with pytest.raises(http.SourceError):
        http.get("https://example.com/page")

    assert len(calls) == 5


def test_get_returns_the_answer_and_always_sets_a_timeout(monkeypatch):
    calls = answer_with(monkeypatch, [FakeResponse(200, text="ok")])

    response = http.get("https://example.com/page", timeout=7)

    assert response.text == "ok"
    assert calls[0]["timeout"] == 7


def test_get_tries_again_after_a_temporary_failure(monkeypatch):
    calls = answer_with(
        monkeypatch,
        [FakeResponse(503), requests.ConnectionError("lost"), FakeResponse(200, text="ok")],
    )

    assert http.get("https://example.com/page").text == "ok"
    assert len(calls) == 3


def test_get_gives_up_after_the_last_attempt(monkeypatch):
    calls = answer_with(monkeypatch, [FakeResponse(503)] * 3)

    with pytest.raises(http.SourceError) as error:
        http.get("https://example.com/page", attempts=3)

    assert error.value.status_code == 503
    assert len(calls) == 3


def test_get_does_not_retry_a_page_that_does_not_exist(monkeypatch):
    calls = answer_with(monkeypatch, [FakeResponse(404)])

    with pytest.raises(http.SourceError) as error:
        http.get("https://example.com/missing")

    assert error.value.status_code == 404
    assert len(calls) == 1


def test_error_message_never_contains_the_parameters(monkeypatch):
    answer_with(monkeypatch, [FakeResponse(401)])

    with pytest.raises(http.SourceError) as error:
        http.get("https://example.com/api", params={"api_key": "SECRET123"})

    assert "SECRET123" not in str(error.value)
