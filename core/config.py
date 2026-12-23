"""Config loading.

Deliberately path-based, not CWD-based: `load_dotenv()` / relative YAML paths
resolved against the current working directory are a known Windows footgun in
this project family (see regime-trader-binance/broker/binance_client.py) —
the working directory at process start depends on how the script/dashboard
was launched (double-clicked .bat vs. terminal vs. Task Scheduler), not on
where the file lives. Every path here is resolved against __file__.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from core.logging_setup import get_logger

logger = get_logger("config")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS_PATH = PROJECT_ROOT / "config" / "settings_news.yaml"
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"


def load_env(env_path: Path | None = None) -> None:
    path = env_path or DEFAULT_ENV_PATH
    if not path.exists():
        logger.warning(
            "No .env file found — API keys (e.g. ANTHROPIC_API_KEY) must be set "
            "via real environment variables instead",
            extra={"extra_fields": {"expected_path": str(path)}},
        )
        return
    load_dotenv(dotenv_path=path, override=False)


def load_settings(path: Path | None = None) -> dict[str, Any]:
    settings_path = path or DEFAULT_SETTINGS_PATH
    if not settings_path.exists():
        raise FileNotFoundError(
            f"settings_news.yaml not found at {settings_path} — refusing to run with "
            f"no source configuration (fail-closed)"
        )
    with open(settings_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not data or "sources" not in data:
        raise ValueError(f"{settings_path} is empty or missing top-level 'sources' key")
    return data


def resolve_path(raw_path: str) -> Path:
    """Resolve a path from settings_news.yaml relative to the project root,
    not the CWD (same Windows-safety reasoning as above)."""
    p = Path(os.path.expandvars(raw_path))
    if p.is_absolute():
        return p
    return (PROJECT_ROOT / p).resolve()
