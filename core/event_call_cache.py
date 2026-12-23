"""Idempotency cache for LLM calls, keyed by stable event ID (Anhang F.5).

Marks an event as "called" only once the Claude API call itself completed
(succeeded or returned a schema-invalid response) — the expensive part
already happened either way, so re-calling on the next pipeline pass would
just spend money again for likely the same outcome. A pure network failure
(ClaudeCallError before any response was obtained) is NOT marked, so a
transient outage doesn't permanently blackhole a real event — the caller
naturally retries it on the next scoring pass.
"""
from __future__ import annotations

import json
from pathlib import Path

from core.logging_setup import get_logger, log_extra

logger = get_logger("event_call_cache")


class EventCallCache:
    def __init__(self, path: Path):
        self._path = path
        self._seen: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            self._seen = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.error(
                "Event call cache corrupt or unreadable — starting empty. Worst case this "
                "re-calls the LLM once for an already-processed event (costs money, not safety), "
                "which is acceptable versus guessing at stale state",
                extra=log_extra(path=str(self._path), error=str(exc)),
            )
            self._seen = {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(self._seen), encoding="utf-8")
        tmp_path.replace(self._path)

    def already_called(self, event_id: str) -> bool:
        return event_id in self._seen

    def mark_called(self, event_id: str, timestamp: str) -> None:
        self._seen[event_id] = timestamp
        self._save()
