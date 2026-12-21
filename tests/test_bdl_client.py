"""Tests for the BDL API client. No network: a fake session stands in for requests."""

import pytest

from src.bdl_client import BDLClient, QuotaExceeded


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


class FakeSession:
    """Returns queued payloads in order and records every call."""

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "headers": headers})
        payload = self.payloads.pop(0)
        if isinstance(payload, FakeResponse):
            return payload
        return FakeResponse(payload)


def make_client(tmp_path, payloads, api_key="KEY"):
    session = FakeSession(payloads)
    client = BDLClient(api_key=api_key, cache_dir=tmp_path, session=session, pause_s=0)
    return client, session


def test_cache_hit_makes_no_second_call(tmp_path):
    client, session = make_client(tmp_path, [{"totalRecords": 1, "results": [1]}])
    first = client.get("data/by-variable/59", {"year": 2024})
    second = client.get("data/by-variable/59", {"year": 2024})
    assert first == second
    assert len(session.calls) == 1


def test_paging_collects_all(tmp_path):
    pages = [
        {"totalRecords": 250, "results": list(range(0, 100))},
        {"totalRecords": 250, "results": list(range(100, 200))},
        {"totalRecords": 250, "results": list(range(200, 250))},
    ]
    client, session = make_client(tmp_path, pages)
    results = client.get_all_pages("data/by-variable/59", {"unit-level": 5})
    assert len(results) == 250
    assert len(session.calls) == 3
    assert [c["params"]["page"] for c in session.calls] == [0, 1, 2]


def test_quota_message_raises(tmp_path):
    client, _ = make_client(
        tmp_path, [{"errorResult": "API calls quota exceeded! Maximum admitted 1000 per 12 h."}]
    )
    with pytest.raises(QuotaExceeded):
        client.get("data/by-variable/59", {})
    assert list(tmp_path.iterdir()) == []  # error responses are never cached


def test_api_key_header_sent(tmp_path):
    client, session = make_client(tmp_path, [{"results": []}])
    client.get("units", {"level": 5})
    assert session.calls[0]["headers"]["X-ClientId"] == "KEY"


def test_no_key_sends_no_header(tmp_path):
    client, session = make_client(tmp_path, [{"results": []}], api_key=None)
    client.get("units", {"level": 5})
    assert "X-ClientId" not in session.calls[0]["headers"]


def test_retries_then_succeeds_on_429(tmp_path):
    client, session = make_client(
        tmp_path, [FakeResponse({}, 429), FakeResponse({}, 503), {"results": [1]}]
    )
    client.backoff_s = (0, 0, 0)
    assert client.get("units", {})["results"] == [1]
    assert len(session.calls) == 3


def test_gives_up_after_three_retries(tmp_path):
    client, _ = make_client(tmp_path, [FakeResponse({}, 503)] * 4)
    client.backoff_s = (0, 0, 0)
    with pytest.raises(RuntimeError):
        client.get("units", {})


def test_quota_on_final_429_raises_quota_exceeded(tmp_path):
    quota = FakeResponse({"errorResult": "API calls quota exceeded!"}, 429)
    client, _ = make_client(tmp_path, [quota] * 4)
    client.backoff_s = (0, 0, 0)
    with pytest.raises(QuotaExceeded):
        client.get("units", {})


def test_non_json_response_raises_readable_error(tmp_path):
    class Broken(FakeResponse):
        def json(self):
            raise ValueError("Expecting value")
    client, _ = make_client(tmp_path, [Broken(None, 200)])
    with pytest.raises(RuntimeError, match="not valid JSON"):
        client.get("units", {})


def test_http_error_is_raised_and_never_cached(tmp_path):
    from src.bdl_client import BDLError, RequestFailed

    client, _ = make_client(tmp_path, [FakeResponse({"message": "Not found"}, 404)])
    with pytest.raises(RequestFailed):
        client.get("data/by-variable/1", {})
    assert list(tmp_path.iterdir()) == []
    assert issubclass(RequestFailed, BDLError) and issubclass(QuotaExceeded, BDLError)


def test_network_error_becomes_request_failed(tmp_path):
    import requests

    from src.bdl_client import RequestFailed

    class Offline:
        def get(self, *args, **kwargs):
            raise requests.ConnectionError("no network")

    client = BDLClient(api_key=None, cache_dir=tmp_path, session=Offline(), pause_s=0)
    with pytest.raises(RequestFailed, match="no network"):
        client.get("units", {})
