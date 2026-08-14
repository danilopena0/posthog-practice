"""
Shared PostHog API wrapper for the exploration scripts in this repo.

Covers:
- Auth: personal API key as a Bearer token (query/read endpoints only --
  capture uses a different key, see seed_dummy_data.py).
- Base URL handling for the private/query API (POSTHOG_HOST), separate from
  the ingestion host used for event capture.
- Automatic pagination: PostHog's list endpoints return DRF-style
  {"results": [...], "next": <url or null>, "previous": ..., "count": ...}.
  `next` is a fully-qualified URL you call as-is -- no need to hand-manage
  offsets.
- 429 handling: PostHog documents per-endpoint rate limits (e.g. query
  endpoint 2400/hour, CRUD 480/min & 4800/hour -- see NOTES.md). We back off
  using the `Retry-After` header when present, else exponential backoff.
  The exact header PostHog sends wasn't fully confirmed from the docs excerpt
  we could fetch -- this is defensive and should be sanity-checked against a
  live 429 later.

Docs consulted (see NOTES.md for the full list + notes on what was/wasn't
confirmable):
- https://posthog.com/docs/api
- https://posthog.com/docs/api/events
- https://posthog.com/docs/api/event-definitions
- https://posthog.com/docs/api/property-definitions
- https://posthog.com/docs/api/query
- https://posthog.com/docs/api/queries
- https://posthog.com/docs/api/insights
"""

from __future__ import annotations

import os
import time
from typing import Any, Iterator
from urllib.parse import urljoin

import requests
from dotenv import load_dotenv

load_dotenv()

DEFAULT_MAX_RETRIES = 5
DEFAULT_TIMEOUT = 30


class PostHogAPIError(RuntimeError):
    pass


class PostHogClient:
    """Thin wrapper around the PostHog private/query REST API.

    This is for READING data (event/property definitions, events, HogQL
    queries, insights) using a personal API key -- not for capturing events.
    See seed_dummy_data.py for the capture-side client, which uses a
    different key and a different host.
    """

    def __init__(
        self,
        host: str | None = None,
        project_id: str | None = None,
        api_key: str | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        timeout: int = DEFAULT_TIMEOUT,
    ):
        self.host = (host or _require_env("POSTHOG_HOST")).rstrip("/")
        self.project_id = project_id or _require_env("POSTHOG_PROJECT_ID")
        self.api_key = api_key or _require_env("POSTHOG_API_KEY")
        self.max_retries = max_retries
        self.timeout = timeout

        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
        )

    # -- low-level request handling ---------------------------------------

    def _full_url(self, path_or_url: str) -> str:
        if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
            return path_or_url
        return urljoin(self.host + "/", path_or_url.lstrip("/"))

    def _request(self, method: str, path_or_url: str, **kwargs) -> requests.Response:
        url = self._full_url(path_or_url)
        attempt = 0
        while True:
            resp = self.session.request(method, url, timeout=self.timeout, **kwargs)
            if resp.status_code == 429:
                attempt += 1
                if attempt > self.max_retries:
                    raise PostHogAPIError(
                        f"Rate limited on {method} {url} after {self.max_retries} retries"
                    )
                retry_after = resp.headers.get("Retry-After")
                sleep_for = float(retry_after) if retry_after else (2**attempt)
                print(f"  [429] rate limited, backing off {sleep_for:.1f}s "
                      f"(attempt {attempt}/{self.max_retries})...")
                time.sleep(sleep_for)
                continue
            if not resp.ok:
                raise PostHogAPIError(
                    f"{method} {url} -> {resp.status_code}: {resp.text[:500]}"
                )
            return resp

    def get(self, path: str, params: dict | None = None) -> Any:
        return self._request("GET", path, params=params).json()

    def post(self, path: str, json: dict | None = None) -> Any:
        return self._request("POST", path, json=json).json()

    # -- pagination ---------------------------------------------------------

    def get_paginated(self, path: str, params: dict | None = None) -> Iterator[dict]:
        """Yield every item across all pages of a PostHog list endpoint.

        Follows the `next` cursor URL returned in each response until it is
        null. Only the first request uses `params`; `next` already embeds
        the query string.
        """
        url = path
        first = True
        while url:
            data = self.get(url, params=params if first else None)
            first = False
            for item in data.get("results", []):
                yield item
            url = data.get("next")

    # -- convenience ----------------------------------------------------

    def project_path(self, suffix: str) -> str:
        suffix = suffix if suffix.startswith("/") else f"/{suffix}"
        return f"/api/projects/{self.project_id}{suffix}"


def _require_env(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        raise SystemExit(
            f"Missing required env var {name}. Copy .env.example to .env and fill it in."
        )
    return val


def ensure_out_dir(out_dir: str = "out") -> str:
    os.makedirs(out_dir, exist_ok=True)
    return out_dir
