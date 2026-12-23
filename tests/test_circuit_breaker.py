"""Off-by-one is the classic bug here — explicitly pin the exact trip point."""
import pytest

from core.circuit_breaker import CircuitBreaker


@pytest.fixture
def breaker(tmp_path):
    return CircuitBreaker(tmp_path / "cb_state.json", threshold=5)


def test_starts_enabled(breaker):
    assert breaker.is_disabled("forexfactory_calendar") is False


def test_four_failures_still_enabled(breaker):
    for _ in range(4):
        breaker.record_failure("forexfactory_calendar", "timeout")
    assert breaker.is_disabled("forexfactory_calendar") is False


def test_fifth_failure_trips_breaker(breaker):
    for _ in range(5):
        breaker.record_failure("forexfactory_calendar", "timeout")
    assert breaker.is_disabled("forexfactory_calendar") is True


def test_sixth_failure_stays_disabled(breaker):
    for _ in range(6):
        breaker.record_failure("forexfactory_calendar", "timeout")
    assert breaker.is_disabled("forexfactory_calendar") is True


def test_success_resets_consecutive_counter(breaker):
    for _ in range(4):
        breaker.record_failure("forexfactory_calendar", "timeout")
    breaker.record_success("forexfactory_calendar")
    for _ in range(4):
        breaker.record_failure("forexfactory_calendar", "timeout")
    # 4 + reset + 4 = never reaches 5 consecutive
    assert breaker.is_disabled("forexfactory_calendar") is False


def test_success_does_not_auto_reenable_after_trip(breaker):
    for _ in range(5):
        breaker.record_failure("forexfactory_calendar", "timeout")
    assert breaker.is_disabled("forexfactory_calendar") is True
    breaker.record_success("forexfactory_calendar")
    assert breaker.is_disabled("forexfactory_calendar") is True


def test_manual_reactivate_clears_disabled(breaker):
    for _ in range(5):
        breaker.record_failure("forexfactory_calendar", "timeout")
    assert breaker.is_disabled("forexfactory_calendar") is True
    breaker.reactivate("forexfactory_calendar")
    assert breaker.is_disabled("forexfactory_calendar") is False


def test_sources_are_independent(breaker):
    for _ in range(5):
        breaker.record_failure("forexfactory_calendar", "timeout")
    assert breaker.is_disabled("forexfactory_calendar") is True
    assert breaker.is_disabled("yahoo_finance") is False


def test_state_persists_across_instances(tmp_path):
    state_path = tmp_path / "cb_state.json"
    breaker1 = CircuitBreaker(state_path, threshold=5)
    for _ in range(5):
        breaker1.record_failure("forexfactory_calendar", "timeout")
    assert breaker1.is_disabled("forexfactory_calendar") is True

    breaker2 = CircuitBreaker(state_path, threshold=5)
    assert breaker2.is_disabled("forexfactory_calendar") is True


def test_corrupt_state_file_does_not_crash(tmp_path):
    state_path = tmp_path / "cb_state.json"
    state_path.write_text("{not valid json", encoding="utf-8")
    breaker = CircuitBreaker(state_path, threshold=5)
    assert breaker.is_disabled("forexfactory_calendar") is False


def test_threshold_below_one_rejected(tmp_path):
    with pytest.raises(ValueError):
        CircuitBreaker(tmp_path / "cb_state.json", threshold=0)
