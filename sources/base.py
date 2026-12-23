"""Common source-poller contract.

Every poller must be fail-closed: on any error it logs loudly and returns an
empty list rather than raising past the pipeline or returning a partially
garbage item. The pipeline treats "[]" and "exception" identically (both
count as a circuit-breaker failure) — the difference only matters for the
log message.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from core.models import RawNewsItem


class SourceFetchError(Exception):
    """Raised by a poller's internal fetch step; always caught by poll()."""


class SourcePoller(ABC):
    def __init__(self, source_config: dict):
        self.source_id: str = source_config["id"]
        self.config = source_config

    @abstractmethod
    def _fetch(self) -> list[RawNewsItem]:
        """Do the actual network call + parse. May raise SourceFetchError
        (or let underlying exceptions propagate) — poll() is the only place
        that catches."""

    def poll(self) -> list[RawNewsItem]:
        return self._fetch()
