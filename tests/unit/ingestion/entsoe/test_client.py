
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests

import energy_intelligence.ingestion.entsoe.client as client_module

from energy_intelligence.ingestion.entsoe.client import EntsoeClient

from energy_intelligence.common.exceptions import (
    SourceAuthenticationError,
    SourceConnectionError,
    SourceRateLimitError,
    SourceResponseError,
)


@pytest.fixture(autouse=True)
def disable_retry_sleep(monkeypatch):
    """Prevent real waiting during retry unit tests."""
    monkeypatch.setattr(client_module.time, "sleep", lambda _: None)


@pytest.fixture
def entsoe_client():
    """Creates an EntsoeClient with a fake API token."""
    return EntsoeClient(api_token="fake-test-token")


@pytest.fixture
def mock_response():
    """Creates a simulated successful HTTP response."""
    response = MagicMock()
    response.status_code = 200
    response.content = (
        b"<Publication_MarketDocument>test</Publication_MarketDocument>"
    )
    response.headers = {"Content-Type": "application/xml"}
    return response


def test_client_initialization_without_api_token(monkeypatch):
    """Ensures initialization fails when no API token is configured."""

    monkeypatch.setattr(
        client_module,
        "settings",
        SimpleNamespace(entsoe_api_token=None),
    )

    with pytest.raises(SourceAuthenticationError):
        EntsoeClient()


def test_successful_get_request(entsoe_client, mock_response):
    """Ensures a successful request returns raw response bytes."""

    entsoe_client.session.get = MagicMock(return_value=mock_response)

    result = entsoe_client.get({
        "documentType": "A65",
    })

    assert result == mock_response.content

    entsoe_client.session.get.assert_called_once()

    called_kwargs = entsoe_client.session.get.call_args.kwargs

    assert called_kwargs["params"]["securityToken"] == "fake-test-token"
    assert called_kwargs["params"]["documentType"] == "A65"


def test_authentication_error(entsoe_client):
    """Ensures HTTP 401 raises an authentication exception."""

    response = MagicMock()
    response.status_code = 401

    entsoe_client.session.get = MagicMock(return_value=response)

    with pytest.raises(SourceAuthenticationError):
        entsoe_client.get({"documentType": "A65"})

    assert entsoe_client.session.get.call_count == 1


def test_rate_limit_error(entsoe_client):
    """Ensures HTTP 429 raises a rate-limit exception after retries."""

    response = MagicMock()
    response.status_code = 429
    response.headers = {}
    response.content = b""

    entsoe_client.session.get = MagicMock(return_value=response)

    with pytest.raises(SourceRateLimitError):
        entsoe_client.get({"documentType": "A65"})

    assert entsoe_client.session.get.call_count == 3


def test_server_error(entsoe_client):
    """Ensures HTTP 500 raises a response exception after retries."""

    response = MagicMock()
    response.status_code = 500
    response.headers = {}
    response.content = b""

    entsoe_client.session.get = MagicMock(return_value=response)

    with pytest.raises(SourceResponseError):
        entsoe_client.get({"documentType": "A65"})

    assert entsoe_client.session.get.call_count == 3


def test_request_timeout(entsoe_client):
    """Ensures a timeout becomes a connection exception after retries."""

    entsoe_client.session.get = MagicMock(
        side_effect=requests.Timeout("Request timed out")
    )

    with pytest.raises(SourceConnectionError):
        entsoe_client.get({"documentType": "A65"})

    assert entsoe_client.session.get.call_count == 3


def test_connection_error(entsoe_client):
    """Ensures connection failures become application exceptions."""

    entsoe_client.session.get = MagicMock(
        side_effect=requests.ConnectionError("Connection failed")
    )

    with pytest.raises(SourceConnectionError):
        entsoe_client.get({"documentType": "A65"})

    assert entsoe_client.session.get.call_count == 3


def test_close_session(entsoe_client):
    """Ensures the HTTP session is properly closed."""

    entsoe_client.session.close = MagicMock()

    entsoe_client.close()

    entsoe_client.session.close.assert_called_once()


def test_successful_request_does_not_retry(entsoe_client):
    """A successful request should only make one HTTP call."""

    response = MagicMock()
    response.status_code = 200
    response.content = b"<xml>success</xml>"

    entsoe_client.session.get = MagicMock(return_value=response)

    result = entsoe_client.get({"documentType": "A65"})

    assert result == b"<xml>success</xml>"
    assert entsoe_client.session.get.call_count == 1


def test_retry_after_temporary_server_error(entsoe_client):
    """Retry after HTTP 503 and succeed on the next attempt."""

    failed_response = MagicMock()
    failed_response.status_code = 503
    failed_response.headers = {}
    failed_response.content = b""

    successful_response = MagicMock()
    successful_response.status_code = 200
    successful_response.content = b"<xml>success</xml>"

    entsoe_client.session.get = MagicMock(
        side_effect=[
            failed_response,
            successful_response,
        ]
    )

    result = entsoe_client.get({"documentType": "A65"})

    assert result == b"<xml>success</xml>"
    assert entsoe_client.session.get.call_count == 2


def test_retry_exhausted_server_error(entsoe_client):
    """Raise SourceResponseError after all HTTP attempts fail."""

    response = MagicMock()
    response.status_code = 503
    response.headers = {}
    response.content = b""

    entsoe_client.session.get = MagicMock(return_value=response)

    with pytest.raises(SourceResponseError):
        entsoe_client.get({"documentType": "A65"})

    assert entsoe_client.session.get.call_count == 3


def test_retry_after_header(entsoe_client):
    """Use the Retry-After header instead of exponential backoff."""

    response = MagicMock()
    response.status_code = 429
    response.headers = {"Retry-After": "5"}
    response.content = b""

    successful_response = MagicMock()
    successful_response.status_code = 200
    successful_response.content = b"<xml>success</xml>"

    entsoe_client.session.get = MagicMock(
        side_effect=[response, successful_response]
    )

    with patch(
        "energy_intelligence.ingestion.entsoe.client.time.sleep"
    ) as mock_sleep:
        result = entsoe_client.get({"documentType": "A65"})

    assert result == b"<xml>success</xml>"
    mock_sleep.assert_called_once_with(5.0)
    assert entsoe_client.session.get.call_count == 2


def test_authentication_error_is_not_retried(entsoe_client):
    """HTTP 401 should immediately raise an authentication error."""

    response = MagicMock()
    response.status_code = 401

    entsoe_client.session.get = MagicMock(return_value=response)

    with pytest.raises(SourceAuthenticationError):
        entsoe_client.get({"documentType": "A65"})

    assert entsoe_client.session.get.call_count == 1


def test_bad_request_is_not_retried(entsoe_client):
    """HTTP 400 should immediately raise a response error."""

    response = MagicMock()
    response.status_code = 400

    entsoe_client.session.get = MagicMock(return_value=response)

    with pytest.raises(SourceResponseError):
        entsoe_client.get({"documentType": "A65"})

    assert entsoe_client.session.get.call_count == 1


def test_timeout_retries_before_failing(entsoe_client):
    """A timeout should trigger retries before raising an error."""

    entsoe_client.session.get = MagicMock(
        side_effect=requests.Timeout("Connection timed out")
    )

    with pytest.raises(SourceConnectionError):
        entsoe_client.get({"documentType": "A65"})

    assert entsoe_client.session.get.call_count == 3
def test_get_sends_security_token(entsoe_client):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"<test/>"

    with patch.object(
        entsoe_client.session,
        "get",
        return_value=mock_response,
    ) as mock_get:

        result = entsoe_client.get({
            "documentType": "A65",
        })

    assert result == b"<test/>"

    call_kwargs = mock_get.call_args.kwargs

    assert call_kwargs["params"]["securityToken"] == entsoe_client.api_token
    assert call_kwargs["params"]["documentType"] == "A65"