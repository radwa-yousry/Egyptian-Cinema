"""Tests for the download retry rule. No real network requests are made."""
from urllib.error import HTTPError

import pytest

import download_raw


def fake_request(monkeypatch, results):
    """Replace the network call; return the list of calls and of waits."""
    calls, waits = [], []

    def request(url, user_agent, headers=None):
        calls.append(url)
        result = results[len(calls) - 1]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(download_raw, "request_bytes", request)
    monkeypatch.setattr(download_raw.time, "sleep", waits.append)
    return calls, waits


def http_error(code):
    return HTTPError("https://example.org", code, "error", {}, None)


def test_retries_then_succeeds(monkeypatch):
    ok = (200, b"data", "text/csv")
    calls, waits = fake_request(monkeypatch, [http_error(503), TimeoutError(), ok])
    assert download_raw.request_with_retries("https://example.org", "agent") == ok
    assert len(calls) == 3
    assert waits == [2, 4]


def test_stops_after_max_attempts(monkeypatch):
    calls, waits = fake_request(monkeypatch, [http_error(503)] * 4)
    with pytest.raises(HTTPError):
        download_raw.request_with_retries("https://example.org", "agent")
    assert len(calls) == 4
    assert waits == [2, 4, 8]


def test_bad_query_is_not_retried(monkeypatch):
    calls, _ = fake_request(monkeypatch, [http_error(400)])
    with pytest.raises(HTTPError):
        download_raw.request_with_retries("https://example.org", "agent")
    assert len(calls) == 1
