"""Atomic writer for news_signals.json (Anhang F.6).

Multiple bot processes (Alpaca, Binance) may read this file concurrently
(Phase 7). A write-in-place would risk a reader seeing a half-written file.
The fix is the standard atomic-replace pattern: write the full new content
to a temp file on the same volume, then os.replace() it over the target —
os.replace is atomic on both POSIX and Windows/NTFS as long as source and
destination are on the same drive, so a reader always sees either the
complete old file or the complete new file, never a partial one.

news_signals.json holds a JSON array of the most recent signals (capped at
`max_signals`), not a single-object mailbox — Track A and Track B can each
trigger independently, and a bot process might not read every cycle.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from core.logging_setup import get_logger, log_extra
from core.news_signal_models import NewsSignal

logger = get_logger("signal_writer")

DEFAULT_MAX_SIGNALS = 50


class NewsSignalWriter:
    def __init__(self, path: Path, max_signals: int = DEFAULT_MAX_SIGNALS):
        self._path = path
        self._max_signals = max_signals

    def _read_existing(self) -> list[dict]:
        if not self._path.exists():
            return []
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.error(
                "news_signals.json unreadable/corrupt — treating as empty rather than guessing "
                "or crashing (fail-closed); the next successful write replaces it cleanly",
                extra=log_extra(path=str(self._path), error=str(exc)),
            )
            return []
        if not isinstance(data, list):
            logger.error(
                "news_signals.json does not contain a JSON array — treating as empty",
                extra=log_extra(path=str(self._path)),
            )
            return []
        return data

    def write_signal(self, signal: NewsSignal) -> None:
        existing = self._read_existing()
        existing.append(signal.to_dict())
        existing = existing[-self._max_signals :]
        self._atomic_write(existing)

    def _atomic_write(self, data: list[dict]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_name(f"{self._path.name}.tmp{os.getpid()}")
        try:
            tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp_path, self._path)
        except OSError as exc:
            logger.error(
                "Failed to atomically write news_signals.json — target file left untouched",
                extra=log_extra(path=str(self._path), error=str(exc)),
            )
            raise
        finally:
            # os.replace() removes the source on success, so this only fires
            # when something failed before/at the replace step.
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
