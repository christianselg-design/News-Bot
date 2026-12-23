"""Atomic-write tests for news_signals.json (Anhang F.6). The critical test
is test_crash_during_replace_leaves_target_file_intact — it simulates an
interruption mid-write and proves the target is never left corrupt."""
import json
from unittest.mock import patch

import pytest

from core.news_signal_models import EmpfehlungAction, NewsSignal
from core.signal_writer import NewsSignalWriter


def _signal(event_id="evt-1"):
    return NewsSignal(
        timestamp="2026-07-08T14:00:00Z",
        event_id=event_id,
        track="B",
        source="Federal Reserve",
        headline_de="Fed überrascht mit Zinssenkung",
        surprise_score=0.87,
        sentiment="bullish_equities_bearish_usd",
        affected_assets=["SPY", "BTC"],
        empfehlung_action=EmpfehlungAction.PAUSE_BOTS,
        empfehlung_text_de="Bots pausieren.",
        confidence=0.9,
    )


def test_write_signal_creates_file_with_one_entry(tmp_path):
    path = tmp_path / "news_signals.json"
    writer = NewsSignalWriter(path)
    writer.write_signal(_signal())

    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data) == 1
    assert data[0]["event_id"] == "evt-1"
    assert data[0]["empfehlung_action"] == "PAUSE_BOTS"


def test_write_signal_appends_to_existing(tmp_path):
    path = tmp_path / "news_signals.json"
    writer = NewsSignalWriter(path)
    writer.write_signal(_signal("evt-1"))
    writer.write_signal(_signal("evt-2"))

    data = json.loads(path.read_text(encoding="utf-8"))
    assert [d["event_id"] for d in data] == ["evt-1", "evt-2"]


def test_write_signal_prunes_to_max_signals(tmp_path):
    path = tmp_path / "news_signals.json"
    writer = NewsSignalWriter(path, max_signals=3)
    for i in range(5):
        writer.write_signal(_signal(f"evt-{i}"))

    data = json.loads(path.read_text(encoding="utf-8"))
    assert [d["event_id"] for d in data] == ["evt-2", "evt-3", "evt-4"]


def test_no_temp_file_left_behind_after_successful_write(tmp_path):
    path = tmp_path / "news_signals.json"
    writer = NewsSignalWriter(path)
    writer.write_signal(_signal())

    leftover = list(tmp_path.glob("*.tmp*"))
    assert leftover == []


def test_corrupt_existing_file_is_treated_as_empty_not_crashed(tmp_path):
    path = tmp_path / "news_signals.json"
    path.write_text("{not valid json", encoding="utf-8")
    writer = NewsSignalWriter(path)
    writer.write_signal(_signal())

    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data) == 1  # corrupt content was discarded, not appended to


def test_non_array_existing_file_is_treated_as_empty(tmp_path):
    path = tmp_path / "news_signals.json"
    path.write_text('{"not": "an array"}', encoding="utf-8")
    writer = NewsSignalWriter(path)
    writer.write_signal(_signal())

    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert len(data) == 1


# --- The critical crash-simulation tests ---


def test_crash_during_tmp_write_leaves_target_file_untouched(tmp_path):
    """Simulates a crash while writing the temp file (e.g. disk full) —
    before os.replace() is ever called. The original file (if any) must be
    completely unaffected."""
    path = tmp_path / "news_signals.json"
    writer = NewsSignalWriter(path)
    writer.write_signal(_signal("evt-1"))  # establish a known-good baseline
    original_content = path.read_text(encoding="utf-8")

    with patch("core.signal_writer.Path.write_text", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            writer.write_signal(_signal("evt-2"))

    assert path.read_text(encoding="utf-8") == original_content  # unchanged, not truncated/corrupt
    assert json.loads(path.read_text(encoding="utf-8"))  # still valid JSON


def test_crash_during_replace_leaves_target_file_intact(tmp_path):
    """Simulates a crash exactly at the os.replace() step (the narrowest
    possible window). Target file must end up as either the complete OLD
    content or the complete NEW content — never partially written."""
    path = tmp_path / "news_signals.json"
    writer = NewsSignalWriter(path)
    writer.write_signal(_signal("evt-1"))
    original_content = path.read_text(encoding="utf-8")

    with patch("core.signal_writer.os.replace", side_effect=OSError("simulated crash during rename")):
        with pytest.raises(OSError):
            writer.write_signal(_signal("evt-2"))

    # os.replace() never completed -> target must be exactly the old content.
    current_content = path.read_text(encoding="utf-8")
    assert current_content == original_content
    parsed = json.loads(current_content)
    assert [d["event_id"] for d in parsed] == ["evt-1"]  # old data, evt-2 never made it in


def test_write_succeeds_normally_after_a_previous_crash(tmp_path):
    """A crashed write must not permanently break subsequent writes."""
    path = tmp_path / "news_signals.json"
    writer = NewsSignalWriter(path)
    writer.write_signal(_signal("evt-1"))

    with patch("core.signal_writer.os.replace", side_effect=OSError("simulated crash")):
        with pytest.raises(OSError):
            writer.write_signal(_signal("evt-2"))

    # No crash this time -> should succeed and leave a clean file.
    writer.write_signal(_signal("evt-3"))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert [d["event_id"] for d in data] == ["evt-1", "evt-3"]


def test_target_file_never_contains_a_tmp_suffixed_leftover_as_valid_data(tmp_path):
    """After a crash mid-write, no stray .tmp file should be mistaken for
    or merged into the real target on the next run."""
    path = tmp_path / "news_signals.json"
    writer = NewsSignalWriter(path)
    writer.write_signal(_signal("evt-1"))

    with patch("core.signal_writer.os.replace", side_effect=OSError("simulated crash")):
        with pytest.raises(OSError):
            writer.write_signal(_signal("evt-2"))

    # The stray tmp file is cleaned up by the writer itself (best-effort).
    leftover = list(tmp_path.glob("*.tmp*"))
    assert leftover == []
