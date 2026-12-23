"""Appends CalendarEvent records to data/calendar_events.jsonl (see core/calendar_models.py)."""
from __future__ import annotations

import json
from pathlib import Path

from core.calendar_models import CalendarEvent
from core.logging_setup import get_logger, log_extra

logger = get_logger("calendar_writer")


class CalendarEventWriter:
    def __init__(self, path: Path):
        self._path = path

    def append(self, event: CalendarEvent) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")
        except OSError as exc:
            logger.error(
                "Failed to append to calendar_events.jsonl",
                extra=log_extra(path=str(self._path), error=str(exc)),
            )

    def append_many(self, events: list[CalendarEvent]) -> None:
        for event in events:
            self.append(event)
