
import logging
import time

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests
from requests.exceptions import RequestException

from energy_intelligence.config.settings import settings
from energy_intelligence.common.exceptions import (
    SourceAPIError,
    SourceAuthenticationError,
    SourceConnectionError,
    SourceRateLimitError,
    SourceResponseError,
)


logger = logging.getLogger(__name__)


class EntsoeClient:
    """
    Handles HTTP communication with the ENTSO-E Transparency Platform API.
    """

    BASE_URL = "https://web-api.tp.entsoe.eu/api"
    TIMEOUT = (10, 120)

    MAX_ATTEMPTS = 3
    INITIAL_BACKOFF = 2
    MAX_BACKOFF = 30

    RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

    def __init__(self, api_token: str | None = None) -> None:
        """
        Initializes the API client with an authentication token.

        An explicit token can be injected for testing.
        Otherwise, the token is retrieved from application settings.
        """
        self.api_token = api_token or settings.entsoe_api_token

        if not self.api_token:
            raise SourceAuthenticationError(
                "ENTSO-E API token is not configured."
            )

        self.session = requests.Session()

    def _get_backoff_delay(self, attempt: int) -> float:
        """
        Calculate the exponential backoff delay for an attempt.

        The delay doubles after each failed attempt and is capped
        at MAX_BACKOFF seconds.
        """
        delay = self.INITIAL_BACKOFF * (2 ** (attempt - 1))
        return min(delay, self.MAX_BACKOFF)

    def _get_retry_after(self, response) -> float | None:
        """
        Read the Retry-After header.

        Supports both:
        - A number of seconds.
        - An HTTP date.

        Returns None if the header is missing or invalid.
        """
        retry_after = response.headers.get("Retry-After")

        if not retry_after:
            return None

        # Retry-After may contain a number of seconds.
        try:
            return max(0.0, float(retry_after))
        except (TypeError, ValueError):
            pass

        # Otherwise, it may contain an HTTP date.
        try:
            retry_date = parsedate_to_datetime(retry_after)

            if retry_date.tzinfo is None:
                retry_date = retry_date.replace(tzinfo=timezone.utc)

            delay = (retry_date - datetime.now(timezone.utc)).total_seconds()
            return max(0.0, delay)

        except (TypeError, ValueError, OverflowError):
            return None

    def get(self, params: dict[str, str]) -> bytes:
        """
        Sends a GET request to ENTSO-E and returns raw response bytes.

        Retries temporary HTTP and connection failures using exponential
        backoff. Raises application-specific exceptions when the request
        cannot be completed.
        """
        request_params = {
            **params,
            "securityToken": self.api_token,
        }

        logger.info("Sending request to ENTSO-E API.")

        for attempt in range(1, self.MAX_ATTEMPTS + 1):

            try:
                response = self.session.get(
                    self.BASE_URL,
                    params=request_params,
                    timeout=self.TIMEOUT,
                )

                status_code = response.status_code

                # Authentication failures should never be retried.
                if status_code == 401:
                    raise SourceAuthenticationError(
                        "ENTSO-E rejected the API credentials."
                    )

                # Retry temporary HTTP failures.
                if status_code in self.RETRYABLE_STATUS_CODES:

                    if attempt == self.MAX_ATTEMPTS:
                        if status_code == 429:
                            raise SourceRateLimitError(
                                "ENTSO-E API rate limit exceeded "
                                "after maximum attempts."
                            )

                        raise SourceResponseError(
                            f"ENTSO-E returned HTTP {status_code} "
                            "after maximum attempts."
                        )

                    delay = self._get_retry_after(response)

                    if delay is None:
                        delay = self._get_backoff_delay(attempt)

                    logger.warning(
                        "ENTSO-E returned HTTP %s. "
                        "Retrying attempt %s/%s in %.2f seconds.",
                        status_code,
                        attempt + 1,
                        self.MAX_ATTEMPTS,
                        delay,
                    )

                    time.sleep(delay)
                    continue

                # Other HTTP errors are not retryable.
                # Other HTTP errors are not retryable.
                if status_code >= 400:
                    error_details = response.text[:1000]

                    logger.error(
                        "ENTSO-E HTTP error %s: %s",
                        status_code,
                        error_details,
                    )

                    raise SourceResponseError(
                        f"ENTSO-E returned HTTP {status_code}. "
                        f"Response details: {error_details}"
                    )

                    logger.info(
                        "ENTSO-E request completed successfully. "
                        "Received %s bytes.",
                        len(response.content),
                    )

                return response.content

            except (requests.Timeout, requests.ConnectionError) as exc:

                if attempt == self.MAX_ATTEMPTS:
                    raise SourceConnectionError(
                        "ENTSO-E connection failed after maximum attempts."
                    ) from exc

                delay = self._get_backoff_delay(attempt)

                logger.warning(
                    "ENTSO-E connection failed. "
                    "Retrying attempt %s/%s in %.2f seconds.",
                    attempt + 1,
                    self.MAX_ATTEMPTS,
                    delay,
                )

                time.sleep(delay)

            except RequestException as exc:
                raise SourceAPIError(
                    "Unexpected HTTP communication error."
                ) from exc

        # Defensive fallback: normally the loop returns or raises.
        raise SourceAPIError(
            "ENTSO-E request failed unexpectedly."
        )

    def close(self) -> None:
        """Closes the underlying HTTP session."""
        self.session.close()

    def __enter__(self):
        """Allows the client to be used as a context manager."""
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        """Closes the HTTP session when leaving a context manager."""
        self.close()
