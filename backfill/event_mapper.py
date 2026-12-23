"""Investing.com <-> ForexFactory event-name mapping (Anhang D, key risk).

Without this, the 24-month backfill (Investing.com names, e.g. "Nonfarm
Payrolls") would never match the live ForexFactory scraper's events (e.g.
"Non-Farm Employment Change") — same underlying series, different label per
source. `resolve_canonical_id()` is the join key both the backfill and the
live scorer (Phase 4) must go through; nothing should compare raw names
directly.

Fail-closed: an event with no mapping entry resolves to None, not a guess —
callers must treat that as "insufficient reference data", i.e. the same
low-impact/no-LLM fallback as sample_count < 5 (Anhang E.2).
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml

from backfill.event_canonicalizer import canonicalize_country, canonicalize_name
from core.logging_setup import get_logger, log_extra

logger = get_logger("event_mapper")

SourceName = Literal["investing_com", "forexfactory"]


class EventMapper:
    def __init__(self, mapping_path: Path):
        self._by_source: dict[str, dict[tuple[str, str], str]] = {"investing_com": {}, "forexfactory": {}}
        self._impact_by_id: dict[str, str] = {}
        self._entry_by_id: dict[str, dict] = {}
        self._load(mapping_path)

    def _load(self, mapping_path: Path) -> None:
        if not mapping_path.exists():
            raise FileNotFoundError(f"Event mapping table not found at {mapping_path} (Anhang D) — refusing to run with no mapping (fail-closed)")
        data = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))
        events = data.get("events", [])
        if not events:
            raise ValueError(f"{mapping_path} has no 'events' entries")

        for entry in events:
            canonical_id = entry["canonical_id"]
            country_key = canonicalize_country(entry["country"])
            self._impact_by_id[canonical_id] = entry.get("impact", "unknown")

            inv_key = (country_key, canonicalize_name(entry["investing_com_name"]))
            ff_key = (country_key, canonicalize_name(entry["forexfactory_name"]))

            if inv_key in self._by_source["investing_com"]:
                logger.warning(
                    "Duplicate investing_com mapping key — later entry wins",
                    extra=log_extra(key=inv_key, canonical_id=canonical_id),
                )
            if ff_key in self._by_source["forexfactory"]:
                logger.warning(
                    "Duplicate forexfactory mapping key — later entry wins",
                    extra=log_extra(key=ff_key, canonical_id=canonical_id),
                )

            self._by_source["investing_com"][inv_key] = canonical_id
            self._by_source["forexfactory"][ff_key] = canonical_id
            self._entry_by_id[canonical_id] = entry

    def resolve_canonical_id(self, source: SourceName, country: str, raw_name: str) -> str | None:
        key = (canonicalize_country(country), canonicalize_name(raw_name))
        canonical_id = self._by_source[source].get(key)
        if canonical_id is None:
            logger.info(
                "No mapping found for event — will not contribute to reference statistics",
                extra=log_extra(source=source, country=country, raw_name=raw_name),
            )
        return canonical_id

    def impact_for(self, canonical_id: str) -> str:
        return self._impact_by_id.get(canonical_id, "unknown")

    def known_canonical_ids(self) -> list[str]:
        return sorted(self._impact_by_id)

    def entry_for(self, canonical_id: str) -> dict | None:
        return self._entry_by_id.get(canonical_id)
