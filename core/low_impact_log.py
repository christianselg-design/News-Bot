"""Structured Low-Impact / no-LLM note log (Abschnitt 5).

Every event that does NOT trigger the Claude API — true Low Impact events,
sample_count<5 degradations (Anhang E.2), and High/Medium events that scored
below their Z-threshold — gets a free-to-produce structured note here
instead. This is also, per Abschnitt 5, the "Nebenprodukt" that feeds the
rolling reference statistic (that part happens in core/track_a_pipeline.py;
this module only writes the human-auditable note).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from core.logging_setup import get_logger, log_extra

logger = get_logger("low_impact_log")


@dataclass
class LowImpactNote:
    timestamp: str
    source_id: str
    country: str
    event_title: str
    actual: str | None
    forecast: str | None
    previous: str | None
    z_score: float | None
    action: str
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


class LowImpactLogWriter:
    def __init__(self, path: Path):
        self._path = path

    def append(self, note: LowImpactNote) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(json.dumps(note.to_dict(), ensure_ascii=False) + "\n")
        except OSError as exc:
            logger.error(
                "Failed to append to low_impact_log.jsonl", extra=log_extra(path=str(self._path), error=str(exc))
            )
