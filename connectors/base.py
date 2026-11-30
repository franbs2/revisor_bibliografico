"""Base HTTP connector with Polite Pool headers, rate limiting, and exponential backoff."""

from __future__ import annotations

import logging
import random
import time
from abc import ABC, abstractmethod
from typing import Any, Optional

import requests

from processing.models import Article, SearchConfig

logger = logging.getLogger(__name__)


class BaseConnector(ABC):
    """Abstract base class for bibliographic API connectors."""

    SOURCE_NAME: str = "Base"

    def __init__(
        self,
        email: str = "researcher@example.com",
        timeout: int = 20,
        max_retries: int = 5,
        base_backoff: float = 1.5,
        min_request_interval: float = 0.2,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.email = email
        self.timeout = timeout
        self.max_retries = max_retries
        self.base_backoff = base_backoff
        self.min_request_interval = min_request_interval
        self._last_request_ts: float = 0.0

        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "User-Agent": f"RevisorBibliografico/1.0 (mailto:{self.email})",
                "Accept": "application/json",
            }
        )

    def _respect_rate_limit(self) -> None:
        """Sleep if needed to respect minimum interval between requests."""
        if self.min_request_interval <= 0:
            return
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.min_request_interval:
            time.sleep(self.min_request_interval - elapsed)

    def _request_json(
        self,
        url: str,
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
    ) -> Optional[dict[str, Any]]:
        """Execute a GET request with exponential backoff for 429/5xx and transient errors."""
        retryable_statuses = {429, 500, 502, 503, 504}

        for attempt in range(self.max_retries + 1):
            self._respect_rate_limit()
            try:
                self._last_request_ts = time.monotonic()
                response = self.session.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                )

                if response.status_code == 200:
                    return response.json()

                if response.status_code in retryable_statuses:
                    if attempt == self.max_retries:
                        logger.error(
                            "[%s] Max retries reached (%s) for %s",
                            self.SOURCE_NAME,
                            response.status_code,
                            url,
                        )
                        return None

                    wait_time = self.base_backoff * (2**attempt) + random.uniform(0.0, 0.5)
                    retry_after = response.headers.get("Retry-After")
                    if retry_after:
                        try:
                            wait_time = max(wait_time, float(retry_after))
                        except ValueError:
                            pass

                    logger.warning(
                        "[%s] HTTP %s on %s. Retrying in %.2fs (attempt %d/%d)...",
                        self.SOURCE_NAME,
                        response.status_code,
                        url,
                        wait_time,
                        attempt + 1,
                        self.max_retries,
                    )
                    time.sleep(wait_time)
                    continue

                logger.warning(
                    "[%s] Non-retryable HTTP %s for %s: %s",
                    self.SOURCE_NAME,
                    response.status_code,
                    url,
                    response.text[:200],
                )
                return None

            except requests.RequestException as exc:
                if attempt == self.max_retries:
                    logger.error(
                        "[%s] Request failed after %d retries for %s: %s",
                        self.SOURCE_NAME,
                        self.max_retries,
                        url,
                        exc,
                    )
                    return None

                wait_time = self.base_backoff * (2**attempt) + random.uniform(0.0, 0.5)
                logger.warning(
                    "[%s] Network error (%s). Retrying in %.2fs (attempt %d/%d)...",
                    self.SOURCE_NAME,
                    exc,
                    wait_time,
                    attempt + 1,
                    self.max_retries,
                )
                time.sleep(wait_time)

        return None

    @abstractmethod
    def search(self, config: SearchConfig) -> list[Article]:
        """Search the source API and return normalized Article objects."""
        raise NotImplementedError
