"""Generic JSON API poller (source type: api_poll, e.g. GDELT Doc 2.0)."""
from __future__ import annotations

import requests

from core.logging_setup import get_logger, log_extra
from core.models import RawNewsItem, utcnow_iso
from sources.base import SourceFetchError, SourcePoller

logger = get_logger("api_poll_source")


class ApiPollSource(SourcePoller):
    def __init__(self, source_config: dict, timeout_seconds: int = 10):
        super().__init__(source_config)
        self._timeout = timeout_seconds

    def _fetch(self) -> list[RawNewsItem]:
        url = self.config["url"]
        params = self.config.get("query_params", {})
        try:
            response = requests.get(
                url,
                params=params,
                timeout=self._timeout,
                headers={"User-Agent": "news-bot/1.0 (+trading ops research)"},
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise SourceFetchError(f"HTTP fetch failed for {self.source_id}: {exc}") from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise SourceFetchError(f"Non-JSON response for {self.source_id}: {exc}") from exc

        articles = payload.get("articles")
        if articles is None:
            # GDELT returns {"articles": [...]} normally; missing key entirely
            # (not just empty list) suggests an API contract change.
            raise SourceFetchError(f"'articles' key missing from {self.source_id} response")

        fetched_at = utcnow_iso()
        items: list[RawNewsItem] = []
        for article in articles:
            headline = article.get("title")
            link = article.get("url")
            if not headline or not link:
                logger.warning(
                    "Skipping API article missing title or url", extra=log_extra(source_id=self.source_id)
                )
                continue
            items.append(
                RawNewsItem(
                    source_id=self.source_id,
                    track=self.config["track"],
                    asset_scope=self.config["asset_scope"],
                    credibility_tier=self.config.get("credibility_tier"),
                    fetched_at=fetched_at,
                    published_at=article.get("seendate"),
                    headline=headline.strip(),
                    url=link.strip(),
                    language=article.get("language", self.config.get("language", "en")),
                )
            )
        return items
