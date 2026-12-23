"""Structured Track-A calendar events (economic calendar, e.g. ForexFactory).

Kept separate from RawNewsItem (Anhang A.4) on purpose: raw_news.jsonl's
schema is explicitly meant to stay stable and headline/url-shaped for every
source. Calendar events carry forecast/actual/impact fields that Phase 4
(Anhang E, Z-score engine) needs directly — cramming those into a headline
string would make them fragile to parse back out. Every calendar event is
still also logged as a generic RawNewsItem into raw_news.jsonl for
cross-source traceability (Anhang A.4 applies to all sources).
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from typing import Optional

from core.models import RawNewsItem


@dataclass
class CalendarEvent:
    source_id: str
    fetched_at: str
    country: str
    event_title: str  # raw title as it appears on the calendar source, e.g. ForexFactory
    event_datetime: Optional[str]  # ISO 8601 if parseable, else None
    impact: str  # "high" | "medium" | "low" | "unknown"
    forecast: Optional[str]
    previous: Optional[str]
    actual: Optional[str] = None  # filled in later by the Phase 2 scraper, not at poll time

    def __post_init__(self) -> None:
        if not self.event_title or not self.event_title.strip():
            raise ValueError("event_title must not be empty")
        self.impact = (self.impact or "unknown").lower()
        if self.impact not in ("high", "medium", "low", "unknown"):
            self.impact = "unknown"

    def event_id(self) -> str:
        """Stable identifier for this recurring event *type* used for the
        Investing.com <-> ForexFactory name-mapping table (Anhang D) and for
        the rolling reference statistic (Anhang E) — deliberately NOT
        including event_datetime, since the same series (e.g. "Non-Farm
        Employment Change") recurs monthly and must map to one series_id."""
        raw = f"{self.country}|{self.event_title}".strip().lower().encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]

    def instance_key(self) -> str:
        """Unique per calendar occurrence (for dedup of the same event on the
        same date, e.g. re-polled every 15 minutes before it fires)."""
        raw = f"{self.country}|{self.event_title}|{self.event_datetime}".strip().lower().encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "CalendarEvent":
        return cls(**{k: data.get(k) for k in cls.__dataclass_fields__})

    def to_raw_news_item(self, asset_scope: str, language: str = "en") -> RawNewsItem:
        headline = f"{self.country} {self.event_title} (Impact: {self.impact}, Forecast: {self.forecast})"
        return RawNewsItem(
            source_id=self.source_id,
            track="A",
            asset_scope=asset_scope,
            credibility_tier=None,
            fetched_at=self.fetched_at,
            published_at=self.event_datetime,
            headline=headline,
            url=f"calendar://{self.source_id}/{self.instance_key()}",
            language=language,
        )
