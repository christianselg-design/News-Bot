"""Builds the right poller class for a source's `type` field (Anhang A.1)."""
from __future__ import annotations

from sources.api_poll_source import ApiPollSource
from sources.base import SourcePoller
from sources.calendar_xml_source import CalendarXmlSource
from sources.rss_source import RssSource

_TYPE_MAP: dict[str, type] = {
    "rss": RssSource,
    "rss_xml": CalendarXmlSource,
    "api_poll": ApiPollSource,
    # "scraper" type is intentionally not handled here — that's Phase 2
    # (Anhang C), a fundamentally different, higher-risk data path.
}


def build_poller(source_config: dict, timeout_seconds: int = 10) -> SourcePoller:
    source_type = source_config.get("type")
    cls = _TYPE_MAP.get(source_type)
    if cls is None:
        raise ValueError(
            f"Unknown source type {source_type!r} for source {source_config.get('id')!r} "
            f"— known types: {sorted(_TYPE_MAP)} (+ 'scraper', handled separately)"
        )
    return cls(source_config, timeout_seconds=timeout_seconds)
