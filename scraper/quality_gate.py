"""Data-quality gate for scraped Actual-values (Anhang C.3).

No scraped value reaches the Z-score scorer (Phase 4) without passing all
three checks. This is the single most important module in Phase 2: the
bots trade with real capital and currently have zero ability to question a
news signal (Anhang C.6) — everything protecting them lives here, not in
the bots.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.logging_setup import get_logger, log_extra

logger = get_logger("quality_gate")

_SUFFIX_MULTIPLIERS = {"K": 1e3, "M": 1e6, "B": 1e9}

# Fallback bounds used when a series has no specific plausibility range
# configured. Intentionally wide — this is a last-resort sanity check, not
# the primary defense (that's per-series bounds + the stddev consistency
# check).
_DEFAULT_PLAUSIBILITY_BOUNDS = (-1e9, 1e9)

# Illustrative per-series bounds (Anhang C.3 example: NFP realistically
# between -2,000,000 and +2,000,000). Extend as more series are tracked.
SERIES_PLAUSIBILITY_BOUNDS: dict[str, tuple[float, float]] = {
    "us_nonfarm_payrolls": (-2_000_000, 2_000_000),
}


@dataclass
class QualityGateResult:
    passed: bool
    numeric_value: float | None = None
    flags: list[str] = field(default_factory=list)
    reason: str | None = None


def parse_numeric(raw_value: str) -> float | None:
    """Parses economic-data strings like '180K', '4.1%', '-2.3M', '1,234'
    into a float. Returns None if the string isn't numeric-parsable at all
    (check 1: type-check, Anhang C.3)."""
    if raw_value is None:
        return None
    text = raw_value.strip().replace(",", "")
    if not text:
        return None

    is_percent = text.endswith("%")
    if is_percent:
        text = text[:-1]

    multiplier = 1.0
    if text and text[-1].upper() in _SUFFIX_MULTIPLIERS:
        multiplier = _SUFFIX_MULTIPLIERS[text[-1].upper()]
        text = text[:-1]

    if not re.fullmatch(r"[+-]?\d+(\.\d+)?", text):
        return None

    try:
        value = float(text) * multiplier
    except ValueError:
        return None
    return value


def run_quality_gate(
    raw_value: str,
    series_id: str | None = None,
    reference_mean: float | None = None,
    reference_stddev: float | None = None,
) -> QualityGateResult:
    # Check 1: type check
    numeric_value = parse_numeric(raw_value)
    if numeric_value is None:
        logger.warning(
            "Quality gate: value not numeric-parsable — rejecting",
            extra=log_extra(series_id=series_id, raw_value=raw_value),
        )
        return QualityGateResult(passed=False, reason="not_numeric", flags=["type_check_failed"])

    # Check 2: plausibility bounds
    low, high = SERIES_PLAUSIBILITY_BOUNDS.get(series_id or "", _DEFAULT_PLAUSIBILITY_BOUNDS)
    if not (low <= numeric_value <= high):
        logger.warning(
            "Quality gate: value outside plausibility bounds — rejecting",
            extra=log_extra(series_id=series_id, raw_value=raw_value, numeric_value=numeric_value, bounds=(low, high)),
        )
        return QualityGateResult(
            passed=False,
            numeric_value=numeric_value,
            reason="implausible_value",
            flags=["plausibility_check_failed"],
        )

    # Check 3: consistency vs. historical stddev — flag, don't reject
    flags: list[str] = []
    if reference_mean is not None and reference_stddev is not None and reference_stddev > 0:
        deviation = abs(numeric_value - reference_mean)
        if deviation > 10 * reference_stddev:
            flags.append("extreme_deviation_flagged_for_manual_review")
            logger.warning(
                "Quality gate: value deviates >10x historical stddev — flagged, not rejected",
                extra=log_extra(
                    series_id=series_id,
                    numeric_value=numeric_value,
                    reference_mean=reference_mean,
                    reference_stddev=reference_stddev,
                ),
            )

    return QualityGateResult(passed=True, numeric_value=numeric_value, flags=flags)
