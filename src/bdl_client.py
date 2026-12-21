"""A small client for the GUS Bank Danych Lokalnych (BDL) REST API.

Three jobs:
1. send requests with the API key (header ``X-ClientId``),
2. cache every successful response on disk, so a re-run never repeats a
   request (the API has a request quota),
3. walk through result pages (the API returns at most 100 rows per page).
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path

import requests

from src.config import API_BASE

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


class BDLError(RuntimeError):
    """Base class for every problem talking to the BDL API (catch this to handle all of them)."""


class QuotaExceeded(BDLError):
    """The API says the request quota is used up: wait or use an API key."""


class RequestFailed(BDLError):
    """The API answered with an error (HTTP 4xx/5xx, an error message, or not JSON)."""


class BDLClient:
    """Cached, paging, retrying client for the BDL API."""

    def __init__(
        self,
        api_key: str | None,
        cache_dir: Path,
        session: requests.Session | None = None,
        pause_s: float = 0.2,
    ) -> None:
        self.api_key = api_key
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.session = session or requests.Session()
        self.pause_s = pause_s                 # politeness pause between real calls
        self.backoff_s: tuple[float, ...] = (1, 2, 4)  # waits before retries 1, 2, 3

    # --- helpers -------------------------------------------------------------
    def _cache_path(self, endpoint: str, params: dict) -> Path:
        """File name = SHA-1 of the endpoint plus the sorted parameters."""
        key = endpoint + json.dumps(params, sort_keys=True, default=str)
        return self.cache_dir / f"{hashlib.sha1(key.encode()).hexdigest()}.json"

    @staticmethod
    def _error_text(response) -> str:
        """Best-effort error message from a failed response (JSON body or plain text)."""
        try:
            body = response.json()
            return str(body.get("errorResult", body)) if isinstance(body, dict) else str(body)
        except ValueError:
            return str(getattr(response, "text", ""))

    def _headers(self) -> dict:
        return {"X-ClientId": self.api_key} if self.api_key else {}

    # --- public API ----------------------------------------------------------
    def get(self, endpoint: str, params: dict) -> dict:
        """GET one API page, using the disk cache when possible.

        Raises QuotaExceeded on a quota message and RequestFailed on any other API error.
        """
        params = {"lang": "en", "format": "json", **params}
        cache_file = self._cache_path(endpoint, params)
        if cache_file.exists():
            return json.loads(cache_file.read_text(encoding="utf-8"))

        url = f"{API_BASE}/{endpoint}"
        for attempt in range(len(self.backoff_s) + 1):
            try:
                response = self.session.get(url, params=params, headers=self._headers(), timeout=60)
            except requests.RequestException as exc:    # no network, DNS failure, timeout ...
                raise RequestFailed(f"Could not reach the BDL API ({endpoint}): {exc}") from exc
            if response.status_code in RETRY_STATUS:
                if attempt == len(self.backoff_s):
                    if "quota" in self._error_text(response).lower():
                        raise QuotaExceeded(self._error_text(response))
                    break
                wait = self.backoff_s[attempt]
                log.warning("HTTP %s from %s, retrying in %ss", response.status_code, endpoint, wait)
                time.sleep(wait)
                continue

            if response.status_code >= 400:          # never cache an error page as if it were data
                raise RequestFailed(f"HTTP {response.status_code} for {endpoint}: {self._error_text(response)}")
            try:
                payload = response.json()
            except ValueError as exc:
                raise RequestFailed(f"BDL API answer for {endpoint} is not valid JSON") from exc
            error = payload.get("errorResult") if isinstance(payload, dict) else None
            if error:
                if "quota" in str(error).lower():
                    raise QuotaExceeded(str(error))
                raise RequestFailed(f"BDL API error for {endpoint}: {error}")

            cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            time.sleep(self.pause_s)
            return payload

        raise RequestFailed(f"BDL API failed after {len(self.backoff_s)} retries: {endpoint}")

    def get_all_pages(self, endpoint: str, params: dict) -> list[dict]:
        """Collect ``results`` from every page until ``totalRecords`` rows are read."""
        results: list[dict] = []
        page = 0
        while True:
            payload = self.get(endpoint, {**params, "page": page, "page-size": 100})
            batch = payload.get("results", [])
            results.extend(batch)
            total = payload.get("totalRecords", len(results))
            if not batch or len(results) >= total:
                return results
            page += 1
