"""ForexFactory Actual-value scraper (Anhang C.1).

Fail-Closed, explicitly: two states must never be confused (Anhang C.1) —
"event hasn't happened yet" (normal, no error) vs. "the row/cell we expect
is gone even though the event time has passed" (a real parse failure that
must be logged loudly, not silently treated as 'no data yet').

Poll strategy (Anhang C.1): event-triggered, not continuous — a 30-minute
window after the scheduled event time, polled every 2 minutes within that
window. `poll_times_for_event()` is the pure scheduling logic; the actual
network fetch is a separate step so both can be tested independently.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

import requests
from bs4 import BeautifulSoup

from core.logging_setup import get_logger, log_extra
from sources.base import SourceFetchError

logger = get_logger("forexfactory_scraper")

DEFAULT_PRIMARY_SELECTOR = "td.calendar__actual"
DEFAULT_FALLBACK_SELECTOR = "td.actual"
DEFAULT_ROW_SELECTOR = "tr.calendar__row"
POLL_WINDOW_MINUTES = 30
POLL_INTERVAL_MINUTES = 2

ScrapeStatus = Literal["success", "not_yet_released", "parse_failure"]


@dataclass
class ScrapeOutcome:
    status: ScrapeStatus
    raw_value: str | None = None
    selector_used: str | None = None
    error: str | None = None
    html_snapshot: str | None = None  # only populated on parse_failure, for debugging


def poll_times_for_event(event_datetime: datetime) -> list[datetime]:
    """Every POLL_INTERVAL_MINUTES within a POLL_WINDOW_MINUTES window after
    the event, per Anhang C.1 — deliberately not continuous polling."""
    n_polls = POLL_WINDOW_MINUTES // POLL_INTERVAL_MINUTES
    return [event_datetime + timedelta(minutes=POLL_INTERVAL_MINUTES * i) for i in range(1, n_polls + 1)]


def is_within_poll_window(event_datetime: datetime, now: datetime) -> bool:
    if now < event_datetime:
        return False
    return now <= event_datetime + timedelta(minutes=POLL_WINDOW_MINUTES)


def parse_actual_value(
    html: str,
    event_title: str,
    country: str,
    primary_selector: str = DEFAULT_PRIMARY_SELECTOR,
    fallback_selector: str = DEFAULT_FALLBACK_SELECTOR,
    row_selector: str = DEFAULT_ROW_SELECTOR,
) -> ScrapeOutcome:
    """Pure function, no network — this is what the fixture-based unit tests
    (Anhang C.5) exercise directly."""
    soup = BeautifulSoup(html, "html.parser")
    row = _find_event_row(soup, event_title, country, row_selector)

    if row is None:
        return ScrapeOutcome(
            status="parse_failure",
            error=f"No calendar row found for event={event_title!r} country={country!r}",
            html_snapshot=html[:5000],
        )

    cell = row.select_one(primary_selector)
    selector_used = primary_selector
    if cell is None:
        cell = row.select_one(fallback_selector)
        selector_used = fallback_selector

    if cell is None:
        return ScrapeOutcome(
            status="parse_failure",
            error=f"Neither primary ({primary_selector!r}) nor fallback ({fallback_selector!r}) "
            f"selector matched for event={event_title!r}",
            html_snapshot=str(row)[:5000],
        )

    text = cell.get_text(strip=True)
    if not text or text in ("--", "-", "N/A"):
        return ScrapeOutcome(status="not_yet_released", selector_used=selector_used)

    return ScrapeOutcome(status="success", raw_value=text, selector_used=selector_used)


def _find_event_row(soup: BeautifulSoup, event_title: str, country: str, row_selector: str):
    rows = soup.select(row_selector)
    title_lower = event_title.strip().lower()
    country_lower = country.strip().lower()
    for row in rows:
        row_text = row.get_text(" ", strip=True).lower()
        if title_lower in row_text and country_lower in row_text:
            return row
    return None


class ForexFactoryScraper:
    def __init__(
        self,
        detail_page_url: str,
        primary_selector: str = DEFAULT_PRIMARY_SELECTOR,
        fallback_selector: str = DEFAULT_FALLBACK_SELECTOR,
        row_selector: str = DEFAULT_ROW_SELECTOR,
        timeout_seconds: int = 10,
    ):
        self._url = detail_page_url
        self._primary_selector = primary_selector
        self._fallback_selector = fallback_selector
        self._row_selector = row_selector
        self._timeout = timeout_seconds

    def fetch_actual(self, event_title: str, country: str) -> ScrapeOutcome:
        try:
            response = requests.get(
                self._url,
                timeout=self._timeout,
                headers={"User-Agent": "news-bot/1.0 (+trading ops research)"},
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise SourceFetchError(f"HTTP fetch failed for ForexFactory scraper: {exc}") from exc

        outcome = parse_actual_value(
            response.text,
            event_title,
            country,
            self._primary_selector,
            self._fallback_selector,
            self._row_selector,
        )
        if outcome.status == "parse_failure":
            logger.error(
                "PARSE_FAILURE scraping ForexFactory actual value",
                extra=log_extra(event_title=event_title, country=country, error=outcome.error),
            )
        return outcome
