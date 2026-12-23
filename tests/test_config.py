"""Regression tests for the Windows load_dotenv/CWD footgun seen in the
Binance bot (ai_trading_ops_master.md changelog) — paths here must resolve
against the project root / __file__, never against the process CWD."""
import os

import pytest

from core.config import load_env, load_settings, resolve_path


def test_load_settings_missing_file_fails_closed(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_settings(tmp_path / "does_not_exist.yaml")


def test_load_settings_empty_file_rejected(tmp_path):
    settings_file = tmp_path / "settings_news.yaml"
    settings_file.write_text("", encoding="utf-8")
    with pytest.raises(ValueError):
        load_settings(settings_file)


def test_load_settings_missing_sources_key_rejected(tmp_path):
    settings_file = tmp_path / "settings_news.yaml"
    settings_file.write_text("pipeline:\n  raw_news_path: data/x.jsonl\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_settings(settings_file)


def test_load_settings_reads_real_config():
    settings = load_settings()
    assert "sources" in settings
    assert any(s["id"] == "forexfactory_calendar" for s in settings["sources"])


def test_resolve_path_absolute_passthrough(tmp_path):
    abs_path = tmp_path / "raw_news.jsonl"
    assert resolve_path(str(abs_path)) == abs_path.resolve()


def test_resolve_path_relative_is_project_root_relative_not_cwd_relative(tmp_path, monkeypatch):
    """The classic Windows bug: launching from a .bat file / Task Scheduler /
    a different terminal cwd must not change where config files resolve."""
    monkeypatch.chdir(tmp_path)  # simulate being launched from a totally different directory
    resolved = resolve_path("data/raw_news.jsonl")
    assert "news-bot" in str(resolved).replace("\\", "/")
    assert str(tmp_path) not in str(resolved)


def test_load_env_missing_file_does_not_crash(tmp_path, caplog):
    load_env(tmp_path / "does_not_exist.env")  # must warn, not raise


def test_load_env_reads_file_regardless_of_cwd(tmp_path, monkeypatch):
    env_file = tmp_path / "test.env"
    env_file.write_text("NEWS_BOT_TEST_VAR=hello_from_dotenv\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path.parent if tmp_path.parent != tmp_path else tmp_path)
    monkeypatch.delenv("NEWS_BOT_TEST_VAR", raising=False)

    load_env(env_file)

    assert os.environ.get("NEWS_BOT_TEST_VAR") == "hello_from_dotenv"
    del os.environ["NEWS_BOT_TEST_VAR"]
