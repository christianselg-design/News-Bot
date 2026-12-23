"""Economic calendar XML poller (source type: rss_xml, e.g. ForexFactory).

Not a real RSS/Atom feed — a custom XML structure of <event> elements with
country/title/impact/forecast/previous fields, no article link. Parsed with
defusedxml rather than the stdlib ElementTree to avoid XXE from an
externally-controlled feed (this endpoint is not ours to trust blindly).
"""
from __future__ import annotations

import requests
from defusedxml import ElementTree as DET
from defusedxml.common import DefusedXmlException

from core.calendar_models import CalendarEvent
from core.logging_setup import get_logger, log_extra
from core.models import utcnow_iso
from sources.base import SourceFetchError, SourcePoller

logger = get_logger("calendar_xml_source")

_EVENT_TAGS = ("event",)


class CalendarXmlSource(SourcePoller):
    def __init__(self, source_config: dict, timeout_seconds: int = 10):
        super().__init__(source_config)
        self._timeout = timeout_seconds

    def _fetch(self) -> list[CalendarEvent]:
        url = self.config["url"]
        try:
            response = requests.get(
                url, timeout=self._timeout, headers={"User-Agent": "news-bot/1.0 (+trading ops research)"}
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise SourceFetchError(f"HTTP fetch failed for {self.source_id}: {exc}") from exc

        try:
            root = DET.fromstring(response.content)
        except DET.ParseError as exc:
            raise SourceFetchError(f"XML parse failed for {self.source_id}: {exc}") from exc
        except DefusedXmlException as exc:
            # e.g. XXE / entity-expansion attempt — treat exactly like a parse
            # failure: fail closed, log loudly, never let it propagate raw.
            raise SourceFetchError(f"Rejected unsafe XML for {self.source_id}: {exc}") from exc

        event_elements = []
        for tag in _EVENT_TAGS:
            event_elements.extend(root.iter(tag))

        if not event_elements and len(response.content) > 200:
            # Well-formed XML, but the structure we expect (<event> elements) is gone
            # entirely — that smells like an upstream schema change, not "just an
            # empty week". Fail closed and surface it loudly instead of silently
            # returning zero events forever.
            raise SourceFetchError(
                f"No <event> elements found in {self.source_id} response "
                f"({len(response.content)} bytes) — possible schema change"
            )

        fetched_at = utcnow_iso()
        events: list[CalendarEvent] = []
        for el in event_elements:
            field_map = {child.tag.lower(): (child.text or "").strip() for child in el}
            title = field_map.get("title") or field_map.get("event")
            if not title:
                logger.warning(
                    "Skipping calendar event with no title/event field",
                    extra=log_extra(source_id=self.source_id, fields=list(field_map.keys())),
                )
                continue
            events.append(
                CalendarEvent(
                    source_id=self.source_id,
                    fetched_at=fetched_at,
                    country=field_map.get("country", "UNKNOWN"),
                    event_title=title,
                    event_datetime=_combine_date_time(field_map.get("date"), field_map.get("time")),
                    impact=field_map.get("impact", "unknown"),
                    forecast=field_map.get("forecast") or None,
                    previous=field_map.get("previous") or None,
                )
            )
        return events

    def poll(self) -> list[CalendarEvent]:  # type: ignore[override]
        return self._fetch()


def _combine_date_time(date_str: str | None, time_str: str | None) -> str | None:
    if not date_str:
        return None
    if time_str:
        return f"{date_str} {time_str}"
    return date_str
