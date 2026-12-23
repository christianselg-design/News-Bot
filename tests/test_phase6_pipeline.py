"""End-to-end Phase 6 pipeline tests. test_same_event_processed_twice_calls_
claude_only_once is the explicitly requested idempotency proof (Anhang F.5)."""
from unittest.mock import Mock

import pytest

from core.claude_client import ClaudeCallError
from core.event_call_cache import EventCallCache
from core.news_signal_models import EmpfehlungAction
from core.phase6_pipeline import Phase6Pipeline
from core.signal_writer import NewsSignalWriter

VALID_RESPONSE = {
    "headline_de": "Fed überrascht mit Zinssenkung",
    "sentiment": "bullish_equities_bearish_usd",
    "affected_assets": ["SPY"],
    "empfehlung_action": "PAUSE_BOTS",
    "empfehlung_text_de": "Bots pausieren.",
    "confidence": 0.9,
}


@pytest.fixture
def pipeline(tmp_path):
    claude = Mock()
    claude.call.return_value = dict(VALID_RESPONSE)
    writer = NewsSignalWriter(tmp_path / "news_signals.json")
    cache = EventCallCache(tmp_path / "event_cache.json")
    return Phase6Pipeline(claude, writer, cache), claude, tmp_path


def test_successful_trigger_writes_signal(pipeline):
    p, claude, tmp_path = pipeline
    signal = p.process_llm_trigger(
        event_id="evt-1", track="B", headline="Trump announces tariffs", source="trumpstruth", surprise_score=0.75
    )
    assert signal is not None
    assert signal.empfehlung_action == EmpfehlungAction.PAUSE_BOTS
    assert (tmp_path / "news_signals.json").exists()


def test_same_event_processed_twice_calls_claude_only_once(pipeline):
    """The explicitly requested idempotency test (Anhang F.5)."""
    p, claude, tmp_path = pipeline
    p.process_llm_trigger(event_id="evt-1", track="B", headline="h", source="s", surprise_score=0.7)
    result2 = p.process_llm_trigger(event_id="evt-1", track="B", headline="h", source="s", surprise_score=0.7)

    assert claude.call.call_count == 1
    assert result2 is None  # second call is a no-op, not a re-processed signal


def test_different_events_both_call_claude(pipeline):
    p, claude, tmp_path = pipeline
    p.process_llm_trigger(event_id="evt-1", track="B", headline="h1", source="s", surprise_score=0.7)
    p.process_llm_trigger(event_id="evt-2", track="B", headline="h2", source="s", surprise_score=0.7)
    assert claude.call.call_count == 2


def test_claude_call_error_writes_no_signal_and_does_not_mark_called(pipeline):
    p, claude, tmp_path = pipeline
    claude.call.side_effect = ClaudeCallError("network down")

    result = p.process_llm_trigger(event_id="evt-1", track="B", headline="h", source="s", surprise_score=0.7)
    assert result is None
    assert not (tmp_path / "news_signals.json").exists()
    assert p._cache.already_called("evt-1") is False  # must be retryable later


def test_invalid_llm_response_writes_no_signal_but_marks_called(pipeline):
    """A schema-invalid response still cost an API call -> mark it called so
    we don't keep paying to get the same bad answer, but write nothing."""
    p, claude, tmp_path = pipeline
    claude.call.return_value = {"empfehlung_action": "NOT_A_REAL_ACTION"}

    result = p.process_llm_trigger(event_id="evt-1", track="B", headline="h", source="s", surprise_score=0.7)
    assert result is None
    assert not (tmp_path / "news_signals.json").exists()
    assert p._cache.already_called("evt-1") is True


def test_surprise_score_passed_through_unmodified(pipeline):
    p, claude, tmp_path = pipeline
    signal = p.process_llm_trigger(
        event_id="evt-1", track="A", headline="h", source="forexfactory_calendar", surprise_score=1.42
    )
    assert signal.surprise_score == 1.42
