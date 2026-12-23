"""End-to-end Phase 6 wiring: an already-scored Track A/B trigger event ->
Claude call -> schema-validated signal -> news_signals.json (Anhang F.1).

Only ever called for events that already have `triggers_llm=True` from
core/track_a_scorer.py or core/track_b_scorer.py — this module does not
decide "is this surprising", it only formats what the regelbasierter
Scorer already decided (Anhang F.1).
"""
from __future__ import annotations

from datetime import datetime, timezone

from core.claude_client import ClaudeCallError, ClaudeClient
from core.event_call_cache import EventCallCache
from core.logging_setup import get_logger, log_extra
from core.news_signal_models import NewsSignal, SignalValidationError
from core.prompt_builder import build_prompt
from core.signal_writer import NewsSignalWriter

logger = get_logger("phase6_pipeline")


class Phase6Pipeline:
    def __init__(
        self,
        claude_client: ClaudeClient,
        signal_writer: NewsSignalWriter,
        call_cache: EventCallCache,
    ):
        self._claude = claude_client
        self._writer = signal_writer
        self._cache = call_cache

    def process_llm_trigger(
        self,
        event_id: str,
        track: str,
        headline: str,
        source: str,
        surprise_score: float,
        affected_assets_candidates: list[str] | None = None,
    ) -> NewsSignal | None:
        if self._cache.already_called(event_id):
            logger.info(
                "Event already processed by Claude — skipping duplicate call (Anhang F.5)",
                extra=log_extra(event_id=event_id),
            )
            return None

        prompt = build_prompt(track, headline, surprise_score, source, affected_assets_candidates)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        try:
            raw_response = self._claude.call(prompt)
        except ClaudeCallError as exc:
            logger.error(
                "Claude API call failed after retries — no signal written, event NOT marked as "
                "called so it can be retried on the next pass",
                extra=log_extra(event_id=event_id, error=str(exc)),
            )
            return None

        # The API call itself completed (we got *a* response) — mark called
        # now regardless of whether it validates, since re-calling would
        # spend money again for a model-behavior problem, not a network one.
        self._cache.mark_called(event_id, now)

        try:
            signal = NewsSignal.from_llm_response(
                raw_response,
                event_id=event_id,
                track=track,
                source=source,
                surprise_score=surprise_score,
                timestamp=now,
            )
        except SignalValidationError as exc:
            logger.error(
                "Claude response failed schema validation — no signal written",
                extra=log_extra(event_id=event_id, error=str(exc)),
            )
            return None

        self._writer.write_signal(signal)
        logger.info(
            "News signal written",
            extra=log_extra(event_id=event_id, action=signal.empfehlung_action.value, confidence=signal.confidence),
        )
        return signal
