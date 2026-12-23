"""Circuit breaker for flaky sources (Anhang C.4).

Shared by every data path (RSS/API sources in Phase 1, scraper in Phase 2) —
the fail-closed principle applies everywhere, not just the explicit scraper.

Rule: after `threshold` CONSECUTIVE failures of the same source, it is
disabled. Reactivation is manual only (Chris fixes the parser/config and
flips it back) — there is no automatic re-enable, otherwise a permanently
broken source would just keep re-tripping silently.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from core.logging_setup import get_logger, log_extra

logger = get_logger("circuit_breaker")

DEFAULT_THRESHOLD = 5


@dataclass
class _SourceState:
    consecutive_failures: int = 0
    disabled: bool = False
    disabled_at: str | None = None
    last_failure_reason: str | None = None


class CircuitBreaker:
    def __init__(self, state_path: Path, threshold: int = DEFAULT_THRESHOLD):
        if threshold < 1:
            raise ValueError("threshold must be >= 1")
        self._state_path = state_path
        self._threshold = threshold
        self._states: dict[str, _SourceState] = {}
        self._load()

    def _load(self) -> None:
        if not self._state_path.exists():
            return
        try:
            raw = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.error(
                "Circuit breaker state file corrupt or unreadable — starting from a clean "
                "in-memory state (fail-closed would mean disabling everything, which is "
                "worse than losing failure counters, so we reset counters instead)",
                extra=log_extra(path=str(self._state_path), error=str(exc)),
            )
            return
        for source_id, entry in raw.items():
            self._states[source_id] = _SourceState(**entry)

    def _save(self) -> None:
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {sid: vars(state) for sid, state in self._states.items()}
        tmp_path = self._state_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp_path.replace(self._state_path)

    def _get(self, source_id: str) -> _SourceState:
        if source_id not in self._states:
            self._states[source_id] = _SourceState()
        return self._states[source_id]

    def is_disabled(self, source_id: str) -> bool:
        return self._get(source_id).disabled

    def record_success(self, source_id: str) -> None:
        state = self._get(source_id)
        if state.consecutive_failures != 0:
            state.consecutive_failures = 0
            state.last_failure_reason = None
            self._save()

    def record_failure(self, source_id: str, reason: str) -> None:
        state = self._get(source_id)
        state.consecutive_failures += 1
        state.last_failure_reason = reason
        logger.warning(
            "Source poll failed",
            extra=log_extra(
                source_id=source_id,
                consecutive_failures=state.consecutive_failures,
                threshold=self._threshold,
                reason=reason,
            ),
        )
        if state.consecutive_failures >= self._threshold and not state.disabled:
            state.disabled = True
            state.disabled_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            logger.critical(
                "Circuit breaker tripped — source disabled, manual reactivation required",
                extra=log_extra(source_id=source_id, threshold=self._threshold, reason=reason),
            )
        self._save()

    def reactivate(self, source_id: str) -> None:
        """Manual reactivation only — never called automatically."""
        state = self._get(source_id)
        state.disabled = False
        state.consecutive_failures = 0
        state.disabled_at = None
        state.last_failure_reason = None
        logger.info("Source manually reactivated", extra=log_extra(source_id=source_id))
        self._save()
