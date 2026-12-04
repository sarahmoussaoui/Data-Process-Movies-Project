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
