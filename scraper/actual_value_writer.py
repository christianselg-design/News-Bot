"""Appends scraped+quality-gated Actual-values to data/actual_values.jsonl.

Append-only, joined against data/calendar_events.jsonl by `instance_key`
downstream (Phase 4) — deliberately not rewriting calendar_events.jsonl in
place, consistent with the append-only audit-log style used elsewhere in
this project (raw_news.jsonl, dedup store).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from core.logging_setup import get_logger, log_extra
from scraper.quality_gate import QualityGateResult

logger = get_logger("actual_value_writer")


@dataclass
class ActualValueRecord:
    source_id: str
    event_id: str  # CalendarEvent.event_id() — the recurring series
    instance_key: str  # CalendarEvent.instance_key() — this specific occurrence
    country: str
    event_title: str
    fetched_at: str
    raw_value: str | None
    numeric_value: float | None
    quality_passed: bool
    quality_flags: list[str]
    quality_reason: str | None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_gate_result(cls, source_id, event_id, instance_key, country, event_title, fetched_at, raw_value, gate: QualityGateResult) -> "ActualValueRecord":
        return cls(
            source_id=source_id,
            event_id=event_id,
            instance_key=instance_key,
            country=country,
            event_title=event_title,
            fetched_at=fetched_at,
            raw_value=raw_value,
            numeric_value=gate.numeric_value,
            quality_passed=gate.passed,
            quality_flags=gate.flags,
            quality_reason=gate.reason,
        )


class ActualValueWriter:
    def __init__(self, path: Path):
        self._path = path

    def append(self, record: ActualValueRecord) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record.to_dict(), ensure_ascii=False) + "\n")
        except OSError as exc:
            logger.error(
                "Failed to append to actual_values.jsonl", extra=log_extra(path=str(self._path), error=str(exc))
            )
