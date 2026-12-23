"""Audit log for every Track B scoring outcome (data/track_b_scores.jsonl).

Unlike core/low_impact_log.py (Track A, only non-triggering events), this
logs ALL outcomes including llm_triggered — Track B has no separate
"Low Impact" bucket to skip, so one log covers the full audit trail used
for threshold recalibration after the 2-week live period (Abschnitt 5).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from core.logging_setup import get_logger, log_extra

logger = get_logger("track_b_log")


@dataclass
class TrackBNote:
    timestamp: str
    source_id: str
    headline: str
    entity_matched: str | None
    keyword_matched: str | None
    severity: float | None
    credibility_tier: float | None
    corroboration_factor: float | None
    source_count: int
    score: float | None
    action: str
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


class TrackBLogWriter:
    def __init__(self, path: Path):
        self._path = path

    def append(self, note: TrackBNote) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(json.dumps(note.to_dict(), ensure_ascii=False) + "\n")
        except OSError as exc:
            logger.error(
                "Failed to append to track_b_scores.jsonl", extra=log_extra(path=str(self._path), error=str(exc))
            )
