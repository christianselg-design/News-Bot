"""End-to-end Track B wiring: raw_news.jsonl Track B items -> corroboration
count -> Entity/Keyword scoring -> audit log.

Mirrors core/track_a_pipeline.py's shape (score first, using the batch as
it stood before this item's own note is written, then log the outcome) so
the two tracks stay easy to reason about side by side.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from core.corroboration import count_independent_sources
from core.logging_setup import get_logger, log_extra
from core.models import RawNewsItem
from core.track_b_log import TrackBLogWriter, TrackBNote
from core.track_b_scorer import EntityKeywordMatcher, TrackBScoreResult, score_track_b_event

logger = get_logger("track_b_pipeline")


def load_track_b_items(raw_news_path: Path) -> list[RawNewsItem]:
    """Reads raw_news.jsonl and returns only Track B items. Malformed lines
    are skipped and logged, not fatal — one corrupted line must not block
    scoring the rest of the batch (fail-closed per-item, not per-file)."""
    if not raw_news_path.exists():
        return []
    items: list[RawNewsItem] = []
    with open(raw_news_path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                item = RawNewsItem.from_dict(data)
            except (json.JSONDecodeError, KeyError, ValueError) as exc:
                logger.error(
                    "Skipping malformed raw_news.jsonl line",
                    extra=log_extra(path=str(raw_news_path), line_no=line_no, error=str(exc)),
                )
                continue
            if item.track == "B":
                items.append(item)
    return items


class TrackBPipeline:
    def __init__(self, matcher: EntityKeywordMatcher, log_writer: TrackBLogWriter):
        self._matcher = matcher
        self._log = log_writer

    def score_batch(self, items: list[RawNewsItem]) -> list[TrackBScoreResult]:
        results: list[TrackBScoreResult] = []
        for item in items:
            others = [i for i in items if i is not item]
            source_count = count_independent_sources(item, others, self._matcher)
            result = score_track_b_event(item, self._matcher, independent_source_count=source_count)
            self._write_note(item, result)
            results.append(result)
        return results

    def score_item(self, item: RawNewsItem, candidates: list[RawNewsItem]) -> TrackBScoreResult:
        """Scores a single new item against an already-known candidate pool
        (e.g. the rest of today's raw_news.jsonl) — used by the live poller
        loop instead of re-scoring an entire historical batch every cycle."""
        source_count = count_independent_sources(item, candidates, self._matcher)
        result = score_track_b_event(item, self._matcher, independent_source_count=source_count)
        self._write_note(item, result)
        return result

    def _write_note(self, item: RawNewsItem, result: TrackBScoreResult) -> None:
        note = TrackBNote(
            timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            source_id=item.source_id,
            headline=item.headline,
            entity_matched=result.entity_match.name if result.entity_match else None,
            keyword_matched=result.keyword_match.matched_keyword if result.keyword_match else None,
            severity=result.severity,
            credibility_tier=item.credibility_tier,
            corroboration_factor=result.corroboration_factor,
            source_count=result.source_count,
            score=result.score,
            action=result.action,
            reason=result.reason,
        )
        self._log.append(note)
