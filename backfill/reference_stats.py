"""Rolling 24-month reference statistics per series (Anhang E.1 + E.3).

Populated once from the Investing.com backfill (Anhang D), then maintained
by the live ForexFactory scraper (Anhang C) appending one delta per newly
observed Actual value and dropping anything older than the rolling window —
no external dependency after the initial backfill.

`delta = actual - forecast`. mean_delta/stddev_delta feed directly into the
Phase 4 Z-score formula.
"""
from __future__ import annotations

import json
import statistics
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.logging_setup import get_logger, log_extra

logger = get_logger("reference_stats")

ROLLING_WINDOW_MONTHS = 24
MIN_SAMPLE_COUNT_FOR_ZSCORE = 5  # Anhang E.2


@dataclass
class DeltaObservation:
    delta: float
    observed_at: str  # ISO 8601


@dataclass
class SeriesStats:
    series_id: str
    canonical_name: str
    investing_com_name: str
    forexfactory_name: str
    unit: str | None
    observations: list[DeltaObservation] = field(default_factory=list)

    @property
    def sample_count(self) -> int:
        return len(self.observations)

    @property
    def mean_delta(self) -> float | None:
        if not self.observations:
            return None
        return statistics.fmean(o.delta for o in self.observations)

    @property
    def stddev_delta(self) -> float | None:
        if len(self.observations) < 2:
            return None
        return statistics.stdev(o.delta for o in self.observations)

    def has_sufficient_sample(self) -> bool:
        return self.sample_count >= MIN_SAMPLE_COUNT_FOR_ZSCORE

    def to_summary_dict(self, now: datetime | None = None) -> dict:
        """Anhang E.1 output shape (without the raw observation list)."""
        return {
            "series_id": self.series_id,
            "canonical_name": self.canonical_name,
            "investing_com_name": self.investing_com_name,
            "forexfactory_name": self.forexfactory_name,
            "unit": self.unit,
            "mean_delta": self.mean_delta,
            "stddev_delta": self.stddev_delta,
            "sample_count": self.sample_count,
            "window": f"rolling_{ROLLING_WINDOW_MONTHS}_months",
            "last_updated": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    def to_storage_dict(self) -> dict:
        return {
            "series_id": self.series_id,
            "canonical_name": self.canonical_name,
            "investing_com_name": self.investing_com_name,
            "forexfactory_name": self.forexfactory_name,
            "unit": self.unit,
            "observations": [asdict(o) for o in self.observations],
        }

    @classmethod
    def from_storage_dict(cls, data: dict) -> "SeriesStats":
        return cls(
            series_id=data["series_id"],
            canonical_name=data["canonical_name"],
            investing_com_name=data["investing_com_name"],
            forexfactory_name=data["forexfactory_name"],
            unit=data.get("unit"),
            observations=[DeltaObservation(**o) for o in data.get("observations", [])],
        )


class ReferenceStatsStore:
    def __init__(self, path: Path):
        self._path = path
        self._series: dict[str, SeriesStats] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.error(
                "Reference stats file corrupt or unreadable — starting empty. This degrades "
                "every series to sample_count=0 (Anhang E.2 low-impact fallback) until the "
                "backfill or scraper repopulates it — safer than guessing stale statistics.",
                extra=log_extra(path=str(self._path), error=str(exc)),
            )
            return
        for series_id, entry in raw.items():
            self._series[series_id] = SeriesStats.from_storage_dict(entry)

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {sid: s.to_storage_dict() for sid, s in self._series.items()}
        tmp_path = self._path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp_path.replace(self._path)

    def get_or_create(self, series_id: str, canonical_name: str, investing_com_name: str, forexfactory_name: str, unit: str | None = None) -> SeriesStats:
        if series_id not in self._series:
            self._series[series_id] = SeriesStats(
                series_id=series_id,
                canonical_name=canonical_name,
                investing_com_name=investing_com_name,
                forexfactory_name=forexfactory_name,
                unit=unit,
            )
        return self._series[series_id]

    def get(self, series_id: str) -> SeriesStats | None:
        return self._series.get(series_id)

    def add_observation(self, series_id: str, delta: float, observed_at: str) -> None:
        series = self._series.get(series_id)
        if series is None:
            raise KeyError(f"Unknown series_id {series_id!r} — call get_or_create() first")
        series.observations.append(DeltaObservation(delta=delta, observed_at=observed_at))
        self._prune_series(series)

    def _prune_series(self, series: SeriesStats) -> None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=30 * ROLLING_WINDOW_MONTHS)
        cutoff_str = cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
        before = len(series.observations)
        series.observations = [o for o in series.observations if o.observed_at >= cutoff_str]
        if len(series.observations) != before:
            logger.info(
                "Pruned old observations from rolling window",
                extra=log_extra(series_id=series.series_id, removed=before - len(series.observations)),
            )

    def all_series(self) -> list[SeriesStats]:
        return list(self._series.values())
