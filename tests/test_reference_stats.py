from datetime import datetime, timedelta, timezone

from backfill.reference_stats import MIN_SAMPLE_COUNT_FOR_ZSCORE, ReferenceStatsStore


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_new_series_has_zero_sample_count(tmp_path):
    store = ReferenceStatsStore(tmp_path / "ref.json")
    series = store.get_or_create("us_nonfarm_payrolls", "US NFP", "Nonfarm Payrolls", "Non-Farm Employment Change")
    assert series.sample_count == 0
    assert series.mean_delta is None
    assert series.stddev_delta is None


def test_insufficient_sample_flagged_below_five(tmp_path):
    """Anhang E.2: sample_count < 5 must NOT produce a Z-score-ready series."""
    store = ReferenceStatsStore(tmp_path / "ref.json")
    store.get_or_create("us_nonfarm_payrolls", "US NFP", "Nonfarm Payrolls", "Non-Farm Employment Change")
    now = datetime.now(timezone.utc)
    for i in range(MIN_SAMPLE_COUNT_FOR_ZSCORE - 1):  # 4 observations
        store.add_observation("us_nonfarm_payrolls", delta=10.0 + i, observed_at=_iso(now - timedelta(days=i)))

    series = store.get("us_nonfarm_payrolls")
    assert series.sample_count == 4
    assert series.has_sufficient_sample() is False


def test_sufficient_sample_at_exactly_five(tmp_path):
    store = ReferenceStatsStore(tmp_path / "ref.json")
    store.get_or_create("us_nonfarm_payrolls", "US NFP", "Nonfarm Payrolls", "Non-Farm Employment Change")
    now = datetime.now(timezone.utc)
    for i in range(MIN_SAMPLE_COUNT_FOR_ZSCORE):  # exactly 5
        store.add_observation("us_nonfarm_payrolls", delta=10.0 + i, observed_at=_iso(now - timedelta(days=i)))

    series = store.get("us_nonfarm_payrolls")
    assert series.sample_count == 5
    assert series.has_sufficient_sample() is True


def test_four_is_not_five_off_by_one(tmp_path):
    store = ReferenceStatsStore(tmp_path / "ref.json")
    store.get_or_create("x", "X", "X", "X")
    now = datetime.now(timezone.utc)
    for i in range(4):
        store.add_observation("x", delta=1.0, observed_at=_iso(now))
    assert store.get("x").has_sufficient_sample() is False
    store.add_observation("x", delta=1.0, observed_at=_iso(now))  # 5th
    assert store.get("x").has_sufficient_sample() is True


def test_mean_and_stddev_computed_correctly(tmp_path):
    store = ReferenceStatsStore(tmp_path / "ref.json")
    store.get_or_create("x", "X", "X", "X")
    now = datetime.now(timezone.utc)
    for delta in [10.0, 20.0, 30.0, 40.0, 50.0]:
        store.add_observation("x", delta=delta, observed_at=_iso(now))
    series = store.get("x")
    assert series.mean_delta == 30.0
    assert round(series.stddev_delta, 4) == round(15.811388300841896, 4)


def test_add_observation_unknown_series_raises(tmp_path):
    store = ReferenceStatsStore(tmp_path / "ref.json")
    import pytest

    with pytest.raises(KeyError):
        store.add_observation("does_not_exist", delta=1.0, observed_at=_iso(datetime.now(timezone.utc)))


def test_observations_older_than_24_months_are_pruned(tmp_path):
    store = ReferenceStatsStore(tmp_path / "ref.json")
    store.get_or_create("x", "X", "X", "X")
    now = datetime.now(timezone.utc)
    old = now - timedelta(days=30 * 25)  # 25 months ago
    store.add_observation("x", delta=999.0, observed_at=_iso(old))
    store.add_observation("x", delta=1.0, observed_at=_iso(now))
    series = store.get("x")
    assert series.sample_count == 1
    assert series.mean_delta == 1.0


def test_persists_and_reloads(tmp_path):
    path = tmp_path / "ref.json"
    store1 = ReferenceStatsStore(path)
    store1.get_or_create("x", "X Name", "Inv Name", "FF Name", unit="K")
    store1.add_observation("x", delta=5.0, observed_at=_iso(datetime.now(timezone.utc)))
    store1.save()

    store2 = ReferenceStatsStore(path)
    series = store2.get("x")
    assert series is not None
    assert series.canonical_name == "X Name"
    assert series.sample_count == 1


def test_corrupt_file_does_not_crash(tmp_path):
    path = tmp_path / "ref.json"
    path.write_text("{not valid", encoding="utf-8")
    store = ReferenceStatsStore(path)
    assert store.all_series() == []


def test_to_summary_dict_matches_anhang_e1_shape(tmp_path):
    store = ReferenceStatsStore(tmp_path / "ref.json")
    store.get_or_create("us_nonfarm_payrolls", "US Non-Farm Payrolls", "Nonfarm Payrolls", "Non-Farm Employment Change", unit="K")
    now = datetime.now(timezone.utc)
    for delta in [1.0, 2.0, 3.0, 4.0, 5.0]:
        store.add_observation("us_nonfarm_payrolls", delta=delta, observed_at=_iso(now))

    summary = store.get("us_nonfarm_payrolls").to_summary_dict(now=now)
    assert set(summary.keys()) == {
        "series_id", "canonical_name", "investing_com_name", "forexfactory_name",
        "unit", "mean_delta", "stddev_delta", "sample_count", "window", "last_updated",
    }
    assert summary["window"] == "rolling_24_months"
    assert summary["sample_count"] == 5
