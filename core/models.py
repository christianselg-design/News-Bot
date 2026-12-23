"""Data models for the News Bot pipeline (Anhang A.4)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class RawNewsItem:
    """One item as it lands in data/raw_news.jsonl (Anhang A.4).

    Deliberately has no sentiment/score fields yet — those are added by the
    scorer (Phase 4/5) and the Claude API step (Phase 6), so the raw layer
    stays stable independent of scoring-logic changes.
    """

    source_id: str
    track: str  # "A" or "B"
    asset_scope: str  # "alpaca" | "binance" | "both"
    credibility_tier: Optional[float]
    fetched_at: str
    published_at: Optional[str]
    headline: str
    url: str
    language: str
    asset_matches: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.track not in ("A", "B"):
            raise ValueError(f"track must be 'A' or 'B', got {self.track!r}")
        if self.asset_scope not in ("alpaca", "binance", "both"):
            raise ValueError(f"invalid asset_scope: {self.asset_scope!r}")
        if not self.headline or not self.headline.strip():
            raise ValueError("headline must not be empty")
        if not self.url or not self.url.strip():
            raise ValueError("url must not be empty")

    def dedup_key(self) -> str:
        """Exact-duplicate hash per Anhang A.2: hash(source_id, article_url)."""
        raw = f"{self.source_id}|{self.url}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "RawNewsItem":
        return cls(
            source_id=data["source_id"],
            track=data["track"],
            asset_scope=data["asset_scope"],
            credibility_tier=data.get("credibility_tier"),
            fetched_at=data["fetched_at"],
            published_at=data.get("published_at"),
            headline=data["headline"],
            url=data["url"],
            language=data.get("language", "en"),
            asset_matches=data.get("asset_matches", []),
        )
