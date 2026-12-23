"""Exact-duplicate filtering (Anhang A.2, mechanism 1).

Cross-source similarity (mechanism 2 — same event, different outlets) is
NOT handled here on purpose: that's the corroboration signal for the Track B
scorer (Phase 5) and must survive into raw_news.jsonl untouched.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.logging_setup import get_logger, log_extra
from core.models import RawNewsItem

logger = get_logger("dedup")


class DedupStore:
    def __init__(self, store_path: Path, retention_days: int = 30):
        self._path = store_path
        self._retention_days = retention_days
        self._seen: dict[str, str] = {}  # hash -> fetched_at ISO string
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            self._seen = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.error(
                "Dedup store corrupt or unreadable — starting empty. Worst case this "
                "re-emits a few already-seen items once, which is safe (dedup is not "
                "on the safety-critical trading path)",
                extra=log_extra(path=str(self._path), error=str(exc)),
            )
            self._seen = {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(self._seen), encoding="utf-8")
        tmp_path.replace(self._path)

    def _prune(self) -> None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=self._retention_days)
        cutoff_str = cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
        before = len(self._seen)
        self._seen = {h: ts for h, ts in self._seen.items() if ts >= cutoff_str}
        if len(self._seen) != before:
            logger.info(
                "Pruned dedup store",
                extra=log_extra(removed=before - len(self._seen), remaining=len(self._seen)),
            )

    def is_duplicate(self, item: RawNewsItem) -> bool:
        return item.dedup_key() in self._seen

    def mark_seen(self, item: RawNewsItem) -> None:
        self._seen[item.dedup_key()] = item.fetched_at
        self._save()

    def filter_new(self, items: list[RawNewsItem]) -> list[RawNewsItem]:
        self._prune()
        new_items = []
        for item in items:
            if self.is_duplicate(item):
                continue
            new_items.append(item)
            self._seen[item.dedup_key()] = item.fetched_at
        if new_items:
            self._save()
        return new_items
