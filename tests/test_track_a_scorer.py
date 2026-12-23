from backfill.reference_stats import MIN_SAMPLE_COUNT_FOR_ZSCORE, ReferenceStatsStore
from core.track_a_scorer import score_track_a_event


def _series_with_samples(tmp_path, deltas, series_id="us_nonfarm_payrolls"):
    store = ReferenceStatsStore(tmp_path / "ref.json")
    store.get_or_create(series_id, "US NFP", "Nonfarm Payrolls", "Non-Farm Employment Change")
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for d in deltas:
        store.add_observation(series_id, delta=d, observed_at=now)
    return store.get(series_id)


# --- Low impact: never scored, never triggers ---


def test_low_impact_never_triggers_regardless_of_deviation(tmp_path):
    series = _series_with_samples(tmp_path, [1, 2, 3, 4, 5])
    result = score_track_a_event(actual=999_000, forecast=1, impact="low", series_stats=series)
    assert result.triggers_llm is False
    assert result.action == "low_impact_note"
    assert result.z_score is None


def test_low_impact_never_triggers_even_with_no_series_stats():
    result = score_track_a_event(actual=999_000, forecast=1, impact="low", series_stats=None)
    assert result.triggers_llm is False
    assert result.action == "low_impact_note"


# --- Anhang E.2: sample_count < 5 fallback ---


def test_sample_count_four_falls_back_no_trigger(tmp_path):
    series = _series_with_samples(tmp_path, [10, 20, 30, 40])  # 4 samples
    assert series.sample_count == MIN_SAMPLE_COUNT_FOR_ZSCORE - 1
    result = score_track_a_event(actual=1_000_000, forecast=1, impact="high", series_stats=series)
    assert result.triggers_llm is False
    assert result.action == "insufficient_sample_note"
    assert result.z_score is None
    assert "sample_count=4" in result.reason


def test_sample_count_five_is_scored_normally(tmp_path):
    series = _series_with_samples(tmp_path, [10, 20, 30, 40, 50])  # exactly 5
    assert series.sample_count == MIN_SAMPLE_COUNT_FOR_ZSCORE
    result = score_track_a_event(actual=1_000_000, forecast=1, impact="high", series_stats=series)
    assert result.action != "insufficient_sample_note"
    assert result.z_score is not None


def test_no_series_stats_at_all_falls_back(tmp_path):
    result = score_track_a_event(actual=1_000_000, forecast=1, impact="high", series_stats=None)
    assert result.triggers_llm is False
    assert result.action == "insufficient_sample_note"


# --- High impact threshold: z >= 1.0 ---


def test_high_impact_triggers_at_exactly_threshold(tmp_path):
    # deltas: mean=0, stddev=1 (via [-1,-1,1,1,0]) -> stdev computed by stdlib
    series = _series_with_samples(tmp_path, [-2, -1, 0, 1, 2])  # stdev = sqrt(2.5) ~= 1.5811
    stddev = series.stddev_delta
    # choose actual/forecast so |actual-forecast| == exactly 1.0 * stddev
    result = score_track_a_event(actual=stddev, forecast=0, impact="high", series_stats=series)
    assert abs(result.z_score - 1.0) < 1e-9
    assert result.triggers_llm is True
    assert result.action == "llm_triggered"


def test_high_impact_just_below_threshold_does_not_trigger(tmp_path):
    series = _series_with_samples(tmp_path, [-2, -1, 0, 1, 2])
    stddev = series.stddev_delta
    result = score_track_a_event(actual=stddev * 0.99, forecast=0, impact="high", series_stats=series)
    assert result.z_score < 1.0
    assert result.triggers_llm is False
    assert result.action == "below_threshold_note"


# --- Medium impact threshold: z >= 1.5 ---


def test_medium_impact_triggers_at_exactly_threshold(tmp_path):
    series = _series_with_samples(tmp_path, [-2, -1, 0, 1, 2])
    stddev = series.stddev_delta
    result = score_track_a_event(actual=stddev * 1.5, forecast=0, impact="medium", series_stats=series)
    assert abs(result.z_score - 1.5) < 1e-9
    assert result.triggers_llm is True


def test_medium_impact_at_high_threshold_does_not_trigger(tmp_path):
    """z=1.2 clears the High threshold (1.0) but not Medium (1.5) —
    threshold selection must key off the event's own impact, not a global."""
    series = _series_with_samples(tmp_path, [-2, -1, 0, 1, 2])
    stddev = series.stddev_delta
    result = score_track_a_event(actual=stddev * 1.2, forecast=0, impact="medium", series_stats=series)
    assert result.triggers_llm is False
    assert result.action == "below_threshold_note"


# --- Edge cases ---


def test_zero_stddev_and_nonzero_actual_forecast_diff_triggers(tmp_path):
    series = _series_with_samples(tmp_path, [5, 5, 5, 5, 5])  # stddev == 0
    assert series.stddev_delta == 0
    result = score_track_a_event(actual=5, forecast=0, impact="high", series_stats=series)
    assert result.triggers_llm is True  # actual != forecast -> any deviation is a surprise when stddev=0


def test_zero_stddev_and_zero_actual_forecast_diff_does_not_trigger(tmp_path):
    series = _series_with_samples(tmp_path, [5, 5, 5, 5, 5])
    result = score_track_a_event(actual=3, forecast=3, impact="high", series_stats=series)
    assert result.z_score == 0.0
    assert result.triggers_llm is False


def test_unknown_impact_treated_as_low_fail_closed(tmp_path):
    series = _series_with_samples(tmp_path, [1, 2, 3, 4, 5])
    result = score_track_a_event(actual=999_000, forecast=1, impact="banana", series_stats=series)
    assert result.triggers_llm is False
    assert result.action == "low_impact_note"
    assert result.reason == "unknown_impact_treated_as_low"
