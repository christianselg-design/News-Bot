"""news_signals.json record shape (Anhang F.2).

The single most important rule in Phase 6: LLM free text must never drive a
bot action directly. Every response from Claude is split into two fields —
`empfehlung_action` (a closed Enum, the only thing Phase 7 is ever allowed
to branch on) and `empfehlung_text_de` (free German text, display-only,
never parsed by code). If Claude returns anything outside the enum, that is
a hard validation failure and no signal is written — same fail-closed
posture as an unvalidated scraped Actual value (Anhang C.3).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum


class SignalValidationError(Exception):
    """Raised by NewsSignal.from_llm_response() — always caught by the
    caller (core/phase6_pipeline.py), never allowed to propagate into a
    written signal file."""


class EmpfehlungAction(str, Enum):
    """Closed set of bot-actionable recommendations. Extending this list is
    a deliberate code change (and a Phase 7 risk-manager mapping update),
    never something the LLM can introduce on its own."""

    PAUSE_BOTS = "PAUSE_BOTS"
    RESUME_NORMAL = "RESUME_NORMAL"
    REDUCE_EXPOSURE = "REDUCE_EXPOSURE"
    TIGHTEN_STOPS = "TIGHTEN_STOPS"
    HOLD_CURRENT_STOPS = "HOLD_CURRENT_STOPS"
    NO_ACTION = "NO_ACTION"


_REQUIRED_FIELDS = (
    "headline_de",
    "sentiment",
    "affected_assets",
    "empfehlung_action",
    "empfehlung_text_de",
    "confidence",
)


@dataclass
class NewsSignal:
    timestamp: str
    event_id: str
    track: str  # "A" | "B"
    source: str
    headline_de: str
    surprise_score: float  # passed through from Track A/B scoring, NEVER recomputed by the LLM (Anhang F.1)
    sentiment: str  # free-ish classification text, informational only — Phase 7 must not parse this
    affected_assets: list[str]
    empfehlung_action: EmpfehlungAction
    empfehlung_text_de: str  # free German text, display-only (Phase 8 dashboard), never parsed
    confidence: float

    def to_dict(self) -> dict:
        d = asdict(self)
        d["empfehlung_action"] = self.empfehlung_action.value
        return d

    @classmethod
    def from_llm_response(
        cls,
        raw: dict,
        event_id: str,
        track: str,
        source: str,
        surprise_score: float,
        timestamp: str,
    ) -> "NewsSignal":
        if not isinstance(raw, dict):
            raise SignalValidationError(f"LLM response is not a JSON object: {type(raw)}")

        missing = [f for f in _REQUIRED_FIELDS if f not in raw]
        if missing:
            raise SignalValidationError(f"LLM response missing required fields: {missing}")

        action_raw = raw["empfehlung_action"]
        try:
            action = EmpfehlungAction(action_raw)
        except ValueError:
            raise SignalValidationError(
                f"empfehlung_action {action_raw!r} is not a valid EmpfehlungAction "
                f"(allowed: {[a.value for a in EmpfehlungAction]}) — refusing to write signal"
            )

        confidence = raw["confidence"]
        if not isinstance(confidence, (int, float)) or not (0.0 <= confidence <= 1.0):
            raise SignalValidationError(f"confidence must be a number in [0,1], got {confidence!r}")

        affected_assets = raw["affected_assets"]
        if not isinstance(affected_assets, list) or not all(isinstance(a, str) for a in affected_assets):
            raise SignalValidationError(f"affected_assets must be a list of strings, got {affected_assets!r}")

        headline_de = raw["headline_de"]
        empfehlung_text_de = raw["empfehlung_text_de"]
        if not isinstance(headline_de, str) or not headline_de.strip():
            raise SignalValidationError("headline_de must be a non-empty string")
        if not isinstance(empfehlung_text_de, str) or not empfehlung_text_de.strip():
            raise SignalValidationError("empfehlung_text_de must be a non-empty string")

        sentiment = raw["sentiment"]
        if not isinstance(sentiment, str) or not sentiment.strip():
            raise SignalValidationError("sentiment must be a non-empty string")

        return cls(
            timestamp=timestamp,
            event_id=event_id,
            track=track,
            source=source,
            headline_de=headline_de,
            surprise_score=surprise_score,
            sentiment=sentiment,
            affected_assets=affected_assets,
            empfehlung_action=action,
            empfehlung_text_de=empfehlung_text_de,
            confidence=float(confidence),
        )