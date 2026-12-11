"""One way to call a website or an API, shared by the three sources.

Every request has a timeout, every answer is checked, and a temporary failure
(server busy, connection lost) is tried again a few times before giving up.
"""

import logging
import time
from functools import lru_cache
from typing import Any

import requests

from movies_pipeline.config import load_config

logger = logging.getLogger("movies_pipeline")


@lru_cache(maxsize=1)
def retry_settings() -> dict[str, Any]:
    """The [http] section of config.toml, read once (a run can make thousands of requests)."""
    return load_config().http


class SourceError(RuntimeError):
    """A source could not be read. status_code is None when no answer was received."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def get(
    url: str,
    *,
    params: dict | None = None,
    headers: dict | None = None,
    timeout: float = 30,
    attempts: int | None = None,
    wait_seconds: float | None = None,
) -> requests.Response:
    """Send a GET request and return the answer, or raise SourceError.

    Which answers are tried again, how many times and with which pause is set in the
    [http] section of config.toml; attempts and wait_seconds can be overridden here.
    The error message contains the address but never the parameters,
    because the parameters can hold an API key.
    """
    settings = retry_settings()
    retry_status_codes = set(settings["retry_status_codes"])
    attempts = settings["attempts"] if attempts is None else attempts
    wait_seconds = settings["wait_seconds"] if wait_seconds is None else wait_seconds

    for attempt in range(1, attempts + 1):
        status_code = None
        try:
            response = requests.get(url, params=params, headers=headers, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as error:
            problem = type(error).__name__
        else:
            status_code = response.status_code
            if status_code < 400:
                return response
            if status_code not in retry_status_codes:
                raise SourceError(f"{url} answered HTTP {status_code}", status_code)
            problem = f"HTTP {status_code}"

        if attempt < attempts:
            logger.warning("%s: %s, attempt %d of %d", url, problem, attempt, attempts)
            time.sleep(wait_seconds * attempt)

    raise SourceError(f"{url} failed after {attempts} attempts ({problem})", status_code)
