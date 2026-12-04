"""One way to call a website or an API, shared by the three sources.

Every request has a timeout, every answer is checked, and a temporary failure
(server busy, connection lost) is tried again a few times before giving up.
"""

import logging
import time

import requests

logger = logging.getLogger("movies_pipeline")

# Failures that are worth trying again: too many requests, or a server-side problem.
RETRY_STATUS_CODES = {429, 500, 502, 503, 504}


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
    attempts: int = 3,
    wait_seconds: float = 2.0,
) -> requests.Response:
    """Send a GET request and return the answer, or raise SourceError.

    The error message contains the address but never the parameters,
    because the parameters can hold an API key.
    """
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
            if status_code not in RETRY_STATUS_CODES:
                raise SourceError(f"{url} answered HTTP {status_code}", status_code)
            problem = f"HTTP {status_code}"

        if attempt < attempts:
            logger.warning("%s: %s, attempt %d of %d", url, problem, attempt, attempts)
            time.sleep(wait_seconds * attempt)

    raise SourceError(f"{url} failed after {attempts} attempts ({problem})", status_code)
