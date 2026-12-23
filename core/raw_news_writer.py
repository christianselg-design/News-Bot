"""Appends validated RawNewsItem records to data/raw_news.jsonl (Anhang A.4)."""
from __future__ import annotations

from pathlib import Path

from core.logging_setup import get_logger, log_extra
from core.models import RawNewsItem

logger = get_logger("raw_news_writer")


class RawNewsWriter:
    def __init__(self, path: Path):
        self._path = path

    def append(self, item: RawNewsItem) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(_to_json_line(item))
        except OSError as exc:
            # Writing raw news is not a signal to the trading bots — losing one
            # line is safe to log-and-continue rather than crash the poller.
            logger.error(
                "Failed to append to raw_news.jsonl", extra=log_extra(path=str(self._path), error=str(exc))
            )

    def append_many(self, items: list[RawNewsItem]) -> None:
        for item in items:
            self.append(item)


def _to_json_line(item: RawNewsItem) -> str:
    import json

    return json.dumps(item.to_dict(), ensure_ascii=False) + "\n"