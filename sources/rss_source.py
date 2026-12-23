"""Generic RSS/Atom poller (source type: rss).

Fetches via `requests` (explicit timeout + status check) rather than letting
feedparser do its own network I/O, so a hanging or erroring endpoint fails
fast and loud instead of silently blocking or swallowing the error.
"""
from __future__ import annotations

import calendar
from datetime import datetime, timezone

import feedparser
import requests

from core.logging_setup import get_logger, log_extra
from core.models import RawNewsItem, utcnow_iso
from sources.base import SourceFetchError, SourcePoller

logger = get_logger("rss_source")


class RssSource(SourcePoller):
    def __init__(self, source_config: dict, timeout_seconds: int = 10):
        super().__init__(source_config)
        self._timeout = timeout_seconds

    def _fetch(self) -> list[RawNewsItem]:
        url = self.config["url"]
        try:
            response = requests.get(
                url, timeout=self._timeout, headers={"User-Agent": "news-bot/1.0 (+trading ops research)"}
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise SourceFetchError(f"HTTP fetch failed for {self.source_id}: {exc}") from exc

        parsed = feedparser.parse(response.content)
        if parsed.bozo and not parsed.entries:
            raise SourceFetchError(
                f"Feed for {self.source_id} could not be parsed: {parsed.get('bozo_exception')}"
            )
        if parsed.bozo:
            logger.warning(
                "Feed parsed with warnings — proceeding with the entries that were found",
                extra=log_extra(source_id=self.source_id, bozo_exception=str(parsed.get("bozo_exception"))),
            )

        fetched_at = utcnow_iso()
        items: list[RawNewsItem] = []
        for entry in parsed.entries:
            headline = getattr(entry, "title", None)
            link = getattr(entry, "link", None)
            if not headline or not link:
                logger.warning(
                    "Skipping feed entry missing title or link",
                    extra=log_extra(source_id=self.source_id, has_title=bool(headline), has_link=bool(link)),
                )
                continue
            items.append(
                RawNewsItem(
                    source_id=self.source_id,
                    track=self.config["track"],
                    asset_scope=self.config["asset_scope"],
                    credibility_tier=self.config.get("credibility_tier"),
                    fetched_at=fetched_at,
                    published_at=_extract_published(entry),
                    headline=headline.strip(),
                    url=link.strip(),
                    language=self.config.get("language", "en"),
                )
            )
        return items


def _extract_published(entry) -> str | None:
    parsed_time = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if not parsed_time:
        return None
    dt = datetime.fromtimestamp(calendar.timegm(parsed_time), tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
