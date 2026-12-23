"""Binance Announcements scraper (Anhang C.2).

Uses Binance's public-but-unofficial CMS JSON endpoint instead of HTML
scraping the announcement page — a JSON schema changes less often than page
layout, per Anhang C.2. Same fail-closed principle as ForexFactory: an
unexpected schema produces a logged PARSE_FAILURE and no signal, never a
best-effort guess.
"""
from __future__ import annotations

from datetime import datetime, timezone

import requests

from core.logging_setup import get_logger, log_extra
from core.models import RawNewsItem, utcnow_iso
from sources.base import SourceFetchError

logger = get_logger("binance_announcements")

ANNOUNCEMENT_URL_TEMPLATE = "https://www.binance.com/en/support/announcement/{code}"


class BinanceAnnouncementsScraper:
    def __init__(self, api_url: str, source_id: str = "binance_announcements", timeout_seconds: int = 10):
        self._api_url = api_url
        self._source_id = source_id
        self._timeout = timeout_seconds

    def fetch(self) -> list[RawNewsItem]:
        try:
            response = requests.get(
                self._api_url,
                timeout=self._timeout,
                headers={"User-Agent": "news-bot/1.0 (+trading ops research)"},
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise SourceFetchError(f"HTTP fetch failed for Binance announcements: {exc}") from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise SourceFetchError(f"Non-JSON response from Binance announcements: {exc}") from exc

        return parse_announcements(payload, self._source_id)


def parse_announcements(payload: dict, source_id: str) -> list[RawNewsItem]:
    try:
        catalogs = payload["data"]["catalogs"]
    except (KeyError, TypeError) as exc:
        raise SourceFetchError(f"Unexpected Binance announcements schema, missing data.catalogs: {exc}") from exc

    if not isinstance(catalogs, list):
        raise SourceFetchError("Unexpected Binance announcements schema: data.catalogs is not a list")

    fetched_at = utcnow_iso()
    items: list[RawNewsItem] = []
    for catalog in catalogs:
        articles = catalog.get("articles") if isinstance(catalog, dict) else None
        if not isinstance(articles, list):
            logger.warning(
                "Skipping catalog with missing/malformed articles list",
                extra=log_extra(source_id=source_id, catalog_id=catalog.get("catalogId") if isinstance(catalog, dict) else None),
            )
            continue
        for article in articles:
            title = article.get("title") if isinstance(article, dict) else None
            code = article.get("code") if isinstance(article, dict) else None
            if not title or not code:
                logger.warning(
                    "Skipping announcement article missing title or code", extra=log_extra(source_id=source_id)
                )
                continue
            items.append(
                RawNewsItem(
                    source_id=source_id,
                    track="B",
                    asset_scope="binance",
                    credibility_tier=1.0,
                    fetched_at=fetched_at,
                    published_at=_parse_release_date(article.get("releaseDate")),
                    headline=title.strip(),
                    url=ANNOUNCEMENT_URL_TEMPLATE.format(code=code),
                    language="en",
                )
            )
    return items


def _parse_release_date(epoch_millis) -> str | None:
    if epoch_millis is None:
        return None
    try:
        dt = datetime.fromtimestamp(int(epoch_millis) / 1000, tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
