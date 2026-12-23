"""Track A Z-Score Scorer (Anhang E.2 + Abschnitt 5 thresholds).

    z = |actual - forecast| / stddev_delta

Thresholds (Abschnitt 5, final):
    High Impact:   z >= 1.0  -> LLM (Zusammenfassung + Sentiment + Empfehlung)
    Medium Impact: z >= 1.5  -> LLM
    Low Impact:    no threshold, ever -> no LLM, structured note only

Anhang E.2 fail-closed rule: if sample_count < 5 for a series, no Z-score is
computed at all (a stddev from too few points would be misleadingly
precise) — the event is treated exactly like a Low Impact event: logged as
a note, no LLM call, until enough history accumulates.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from backfill.reference_stats import MIN_SAMPLE_COUNT_FOR_ZSCORE, SeriesStats
from core.logging_setup import get_logger, log_extra

logger = get_logger("track_a_scorer")

ScoreAction = Literal["llm_triggered", "low_impact_note", "insufficient_sample_note", "below_threshold_note"]

_THRESHOLDS = {"high": 1.0, "medium": 1.5}


@dataclass
class ScoreResult:
    action: ScoreAction
    triggers_llm: bool
    z_score: float | None
    threshold: float | None
    impact: str
    reason: str


def score_track_a_event(
    actual: float,
    forecast: float,
    impact: str,
    series_stats: SeriesStats | None,
) -> ScoreResult:
    impact = (impact or "unknown").lower()

    # Low Impact: never scored, never calls the LLM (Abschnitt 5) — feeds the
    # reference stats as a free byproduct instead (handled by the caller,
    # core/track_a_pipeline.py, not here — this function stays pure).
    if impact == "low":
        return ScoreResult(
            action="low_impact_note",
            triggers_llm=False,
            z_score=None,
            threshold=None,
            impact=impact,
            reason="low_impact_never_scored",
        )

    if impact not in _THRESHOLDS:
        logger.warning(
            "Unknown/unhandled impact level for Track A event — treating as low impact (fail-closed: "
            "no LLM call without a clearly defined threshold)",
            extra=log_extra(impact=impact),
        )
        return ScoreResult(
            action="low_impact_note",
            triggers_llm=False,
            z_score=None,
            threshold=None,
            impact=impact,
            reason="unknown_impact_treated_as_low",
        )

    # Anhang E.2: sample_count < 5 -> no Z-score, degrade to low-impact-style logging.
    if series_stats is None or not series_stats.has_sufficient_sample():
        sample_count = series_stats.sample_count if series_stats else 0
        logger.info(
            "Insufficient sample size for Z-score — degrading to low-impact-style note",
            extra=log_extra(sample_count=sample_count, required=MIN_SAMPLE_COUNT_FOR_ZSCORE),
        )
        return ScoreResult(
            action="insufficient_sample_note",
            triggers_llm=False,
            z_score=None,
            threshold=None,
            impact=impact,
            reason=f"sample_count={sample_count}<{MIN_SAMPLE_COUNT_FOR_ZSCORE}",
        )

    stddev = series_stats.stddev_delta
    threshold = _THRESHOLDS[impact]

    if stddev is None or stddev == 0:
        # All historical deltas identical (or fewer than 2 data points despite
        # sample_count >= 5, which shouldn't happen but stay fail-closed
        # rather than divide by zero): any nonzero deviation is automatically
        # a surprise, zero deviation is automatically not.
        z_score = math.inf if actual != forecast else 0.0
    else:
        z_score = abs(actual - forecast) / stddev

    if z_score >= threshold:
        return ScoreResult(
            action="llm_triggered",
            triggers_llm=True,
            z_score=z_score,
            threshold=threshold,
            impact=impact,
            reason=f"z={z_score:.3f}>=threshold={threshold}",
        )

    return ScoreResult(
        action="below_threshold_note",
        triggers_llm=False,
        z_score=z_score,
        threshold=threshold,
        impact=impact,
        reason=f"z={z_score:.3f}<threshold={threshold}",
    )
