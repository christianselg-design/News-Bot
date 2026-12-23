from core.watchlist import _load_symbols, load_watchlists


def test_load_symbols_reads_broker_symbols(tmp_path):
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(
        "broker:\n  symbols:\n    - spy\n    - aapl\n", encoding="utf-8"
    )
    symbols = _load_symbols(settings_file, ("broker", "symbols"))
    assert symbols == ["SPY", "AAPL"]


def test_load_symbols_missing_file_returns_empty(tmp_path):
    symbols = _load_symbols(tmp_path / "does_not_exist.yaml", ("broker", "symbols"))
    assert symbols == []


def test_load_symbols_malformed_yaml_returns_empty(tmp_path):
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text("broker:\n  symbols: not_a_list\n", encoding="utf-8")
    symbols = _load_symbols(settings_file, ("broker", "symbols"))
    assert symbols == []


def test_load_symbols_missing_key_returns_empty(tmp_path):
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text("broker:\n  other_key: 1\n", encoding="utf-8")
    symbols = _load_symbols(settings_file, ("broker", "symbols"))
    assert symbols == []


def test_load_watchlists_reads_real_project_configs():
    """Integration check against the actual sibling bot configs this project
    depends on (Anhang A.3) — fails loudly if their path or schema changes."""
    settings = {
        "watchlists": {
            "alpaca_settings_path": "../regime-trader/config/settings.yaml",
            "binance_settings_path": "../regime-trader-binance/config/settings_binance.yaml",
        }
    }
    watchlists = load_watchlists(settings)
    assert "SPY" in watchlists["alpaca"]
    assert any(s.startswith("BTC") for s in watchlists["binance"])
