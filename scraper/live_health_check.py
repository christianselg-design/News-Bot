"""Live health check for the scrapers (Anhang C.5).

NOT part of the pytest suite on purpose — this hits the real ForexFactory
and Binance endpoints. It only checks "is the expected HTML element / JSON
key still found", it does not validate values. Run manually or via a daily
scheduled task, as an early-warning system that fires *before* the circuit
breaker would trip in production (5 consecutive real failures).

Usage:
    py scraper/live_health_check.py
"""
from __future__ import annotations

import sys

import requests

from core.config import load_settings
from core.logging_setup import get_logger, log_extra

logger = get_logger("live_health_check")


def check_forexfactory(settings: dict) -> bool:
    cfg = settings["scraper"]["forexfactory"]
    try:
        response = requests.get(cfg["detail_page_url"], timeout=10, headers={"User-Agent": "news-bot-health-check/1.0"})
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.error("ForexFactory health check: HTTP request failed", extra=log_extra(error=str(exc)))
        return False

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(response.text, "html.parser")
    row_found = bool(soup.select(cfg["row_selector"]))
    if not row_found:
        logger.error(
            "ForexFactory health check: row_selector matched nothing — page structure likely changed",
            extra=log_extra(row_selector=cfg["row_selector"]),
        )
        return False

    actual_cell_found = bool(soup.select(cfg["primary_selector"])) or bool(soup.select(cfg["fallback_selector"]))
    if not actual_cell_found:
        logger.error(
            "ForexFactory health check: neither primary nor fallback actual-value selector matched",
            extra=log_extra(primary=cfg["primary_selector"], fallback=cfg["fallback_selector"]),
        )
        return False

    logger.info("ForexFactory health check: OK")
    return True


def check_binance_announcements(settings: dict) -> bool:
    cfg = settings["scraper"]["binance_announcements"]
    try:
        response = requests.get(cfg["api_url"], timeout=10, headers={"User-Agent": "news-bot-health-check/1.0"})
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.error("Binance announcements health check: request/JSON failed", extra=log_extra(error=str(exc)))
        return False

    try:
        catalogs = payload["data"]["catalogs"]
        ok = isinstance(catalogs, list)
    except (KeyError, TypeError):
        ok = False

    if not ok:
        logger.error("Binance announcements health check: data.catalogs missing or malformed")
        return False

    logger.info("Binance announcements health check: OK", extra=log_extra(catalog_count=len(catalogs)))
    return True


def main() -> int:
    settings = load_settings()
    results = {
        "forexfactory": check_forexfactory(settings),
        "binance_announcements": check_binance_announcements(settings),
    }
    for name, ok in results.items():
        print(f"{'OK  ' if ok else 'FAIL'}  {name}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
