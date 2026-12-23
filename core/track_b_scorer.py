"""Track B Surprise Scorer (Anhang B + Abschnitt 5).

    score = credibility_tier × severity × korroborationsfaktor   (capped at 1.0)
    severity: siehe B.3 — MAXIMUM aus Entity-Gewicht und Keyword-Tier-Gewicht,
              nicht die Summe (sonst würden Schlagzeilen mit vielen Namen
              künstlich hochgescort, siehe test_track_b_scorer.py).
    Trigger: score >= 0.6 -> LLM (Phase 6)

Fail-closed: severity == 0 (weder Entity noch Keyword erkannt) bedeutet
"nicht bewertbar" — das Item bleibt in raw_news.jsonl, aber es wird nie
gescort und kann folglich nie fälschlich die LLM-Schwelle erreichen.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from core.logging_setup import get_logger, log_extra
from core.models import RawNewsItem

logger = get_logger("track_b_scorer")

TRIGGER_THRESHOLD = 0.6
MAX_SCORE = 1.0

_CORROBORATION_FACTORS = [
    (1, 1, 0.5),   # exactly 1 independent source
    (2, 3, 1.0),   # 2-3 independent sources
    (4, None, 1.3),  # 4+ independent sources
]


@dataclass
class EntityMatch:
    name: str
    weight: float
    asset_scope: str


@dataclass
class KeywordMatch:
    tier: int
    label: str
    weight: float
    matched_keyword: str


@dataclass
class TrackBScoreResult:
    action: str  # "llm_triggered" | "below_threshold" | "zero_severity_not_scored"
    triggers_llm: bool
    score: float | None
    severity: float | None
    entity_match: EntityMatch | None
    keyword_match: KeywordMatch | None
    corroboration_factor: float | None
    source_count: int
    reason: str


def corroboration_factor(independent_source_count: int) -> float:
    if independent_source_count <= 0:
        return 0.0
    for low, high, factor in _CORROBORATION_FACTORS:
        if high is None:
            if independent_source_count >= low:
                return factor
        elif low <= independent_source_count <= high:
            return factor
    return 0.0


class EntityKeywordMatcher:
    def __init__(self, entities_path: Path, keywords_path: Path):
        self._entities = self._load_entities(entities_path)
        self._tiers = self._load_keywords(keywords_path)

    def _load_entities(self, path: Path) -> list[dict]:
        if not path.exists():
            raise FileNotFoundError(f"Track B entity list not found at {path} — refusing to run with no entity list (fail-closed)")
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        entities = data.get("entities", [])
        if not entities:
            raise ValueError(f"{path} has no 'entities' entries")
        return entities

    def _load_keywords(self, path: Path) -> list[dict]:
        if not path.exists():
            raise FileNotFoundError(f"Track B keyword tiers not found at {path} — refusing to run with no keyword list (fail-closed)")
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        tiers = data.get("tiers", [])
        if not tiers:
            raise ValueError(f"{path} has no 'tiers' entries")
        return tiers

    def find_best_entity(self, headline: str) -> EntityMatch | None:
        best: EntityMatch | None = None
        for entity in self._entities:
            for alias in entity.get("aliases", []):
                if re.search(rf"\b{re.escape(alias)}\b", headline, re.IGNORECASE):
                    if best is None or entity["weight"] > best.weight:
                        best = EntityMatch(
                            name=entity["name"], weight=entity["weight"], asset_scope=entity.get("asset_scope", "both")
                        )
                    break  # one alias hit is enough for this entity
        return best

    def find_best_keyword(self, headline: str) -> KeywordMatch | None:
        best: KeywordMatch | None = None
        for tier_entry in self._tiers:
            for keyword in tier_entry.get("keywords", []):
                if re.search(rf"\b{re.escape(keyword)}\b", headline, re.IGNORECASE):
                    if best is None or tier_entry["weight"] > best.weight:
                        best = KeywordMatch(
                            tier=tier_entry["tier"],
                            label=tier_entry["label"],
                            weight=tier_entry["weight"],
                            matched_keyword=keyword,
                        )
                    break  # one keyword hit is enough for this tier
        return best


def compute_severity(entity_match: EntityMatch | None, keyword_match: KeywordMatch | None) -> float:
    """Anhang B.3 — deliberately MAX, not SUM, of the two axes."""
    entity_weight = entity_match.weight if entity_match else 0.0
    keyword_weight = keyword_match.weight if keyword_match else 0.0

    if entity_weight > 0 and keyword_weight > 0:
        return (entity_weight + keyword_weight) / 2
    if entity_weight > 0:
        return entity_weight
    if keyword_weight > 0:
        return keyword_weight
    return 0.0


def score_track_b_event(
    item: RawNewsItem,
    matcher: EntityKeywordMatcher,
    independent_source_count: int = 1,
) -> TrackBScoreResult:
    if item.track != "B":
        raise ValueError(f"score_track_b_event called on a Track {item.track} item — Track B only")

    entity_match = matcher.find_best_entity(item.headline)
    keyword_match = matcher.find_best_keyword(item.headline)
    severity = compute_severity(entity_match, keyword_match)

    if severity == 0:
        logger.info(
            "No entity or keyword match — item stays in raw_news.jsonl only, never scored",
            extra=log_extra(source_id=item.source_id, headline=item.headline),
        )
        return TrackBScoreResult(
            action="zero_severity_not_scored",
            triggers_llm=False,
            score=None,
            severity=0.0,
            entity_match=None,
            keyword_match=None,
            corroboration_factor=None,
            source_count=independent_source_count,
            reason="no_entity_or_keyword_match",
        )

    credibility = item.credibility_tier if item.credibility_tier is not None else 0.0
    if credibility <= 0:
        logger.warning(
            "Track B item has no credibility_tier — cannot score (fail-closed: unknown source "
            "trustworthiness must not silently default to a nonzero score)",
            extra=log_extra(source_id=item.source_id),
        )
        return TrackBScoreResult(
            action="zero_severity_not_scored",
            triggers_llm=False,
            score=None,
            severity=severity,
            entity_match=entity_match,
            keyword_match=keyword_match,
            corroboration_factor=None,
            source_count=independent_source_count,
            reason="missing_credibility_tier",
        )

    factor = corroboration_factor(independent_source_count)
    raw_score = credibility * severity * factor
    score = min(raw_score, MAX_SCORE)

    if score >= TRIGGER_THRESHOLD:
        return TrackBScoreResult(
            action="llm_triggered",
            triggers_llm=True,
            score=score,
            severity=severity,
            entity_match=entity_match,
            keyword_match=keyword_match,
            corroboration_factor=factor,
            source_count=independent_source_count,
            reason=f"score={score:.3f}>=threshold={TRIGGER_THRESHOLD}",
        )

    return TrackBScoreResult(
        action="below_threshold",
        triggers_llm=False,
        score=score,
        severity=severity,
        entity_match=entity_match,
        keyword_match=keyword_match,
        corroboration_factor=factor,
        source_count=independent_source_count,
        reason=f"score={score:.3f}<threshold={TRIGGER_THRESHOLD}",
    )
