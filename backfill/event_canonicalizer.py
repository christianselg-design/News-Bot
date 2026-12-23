"""Normalizes raw calendar event names for matching against the mapping
table (Anhang D). Both Investing.com and ForexFactory append a trailing
period-suffix that changes every occurrence — "(Jun)", "(Q2)", "(MoM)",
"(YoY)" — which would otherwise make every monthly instance of the same
series look like a different event.
"""
from __future__ import annotations

import re

_TRAILING_PAREN_RE = re.compile(r"\s*\([^)]*\)\s*$")


def canonicalize_name(raw_name: str) -> str:
    """Strips trailing parenthetical period markers and normalizes
    whitespace/casing for comparison. Repeated because some sources double
    them up, e.g. 'Retail Sales (MoM) (Jun)'."""
    name = raw_name.strip()
    while True:
        stripped = _TRAILING_PAREN_RE.sub("", name).strip()
        if stripped == name:
            break
        name = stripped
    return re.sub(r"\s+", " ", name).lower()


def canonicalize_country(raw_country: str) -> str:
    return raw_country.strip().lower()
