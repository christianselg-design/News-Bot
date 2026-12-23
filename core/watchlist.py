"""Loads asset watchlists from the existing bot configs (Anhang A.3):
"aus settings.yaml / settings_binance.yaml auslesen, keine Dopplung der
Asset-Liste pflegen".

Fail-closed here means: if a watchlist file is missing or malformed, that
watchlist is empty rather than crashing the whole pipeline — Track B items
for that asset_scope simply won't match anything (safe: fewer signals, not
wrong ones) and it is logged loudly so it doesn't go unnoticed.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from core.logging_setup import get_logger, log_extra

logger = get_logger("watchlist")


def _load_symbols(path: Path, yaml_key_path: tuple[str, str]) -> list[str]:
    section, key = yaml_key_path
    if not path.exists():
        logger.error(
            "Watchlist source file not found — returning empty watchlist for this scope",
            extra=log_extra(path=str(path)),
        )
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        symbols = data[section][key]
        if not isinstance(symbols, list):
            raise TypeError(f"expected list at {section}.{key}, got {type(symbols)}")
        return [str(s).upper() for s in symbols]
    except (yaml.YAMLError, KeyError, TypeError, OSError) as exc:
        logger.error(
            "Failed to parse watchlist file — returning empty watchlist for this scope",
            extra=log_extra(path=str(path), error=str(exc)),
        )
        return []


def load_watchlists(settings: dict) -> dict[str, list[str]]:
    """Returns {"alpaca": [...], "binance": [...]} of uppercased tickers."""
    from core.config import resolve_path

    wl_cfg = settings.get("watchlists", {})
    alpaca_path = resolve_path(wl_cfg.get("alpaca_settings_path", ""))
    binance_path = resolve_path(wl_cfg.get("binance_settings_path", ""))

    alpaca_symbols = _load_symbols(alpaca_path, ("broker", "symbols")) if wl_cfg.get("alpaca_settings_path") else []
    binance_symbols = (
        _load_symbols(binance_path, ("broker", "symbols")) if wl_cfg.get("binance_settings_path") else []
    )
    return {"alpaca": alpaca_symbols, "binance": binance_symbols}
