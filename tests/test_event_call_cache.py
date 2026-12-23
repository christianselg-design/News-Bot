from core.event_call_cache import EventCallCache


def test_new_event_not_yet_called(tmp_path):
    cache = EventCallCache(tmp_path / "cache.json")
    assert cache.already_called("evt-1") is False


def test_marked_event_is_called(tmp_path):
    cache = EventCallCache(tmp_path / "cache.json")
    cache.mark_called("evt-1", "2026-07-08T14:00:00Z")
    assert cache.already_called("evt-1") is True


def test_different_events_are_independent(tmp_path):
    cache = EventCallCache(tmp_path / "cache.json")
    cache.mark_called("evt-1", "2026-07-08T14:00:00Z")
    assert cache.already_called("evt-2") is False


def test_persists_across_instances(tmp_path):
    path = tmp_path / "cache.json"
    cache1 = EventCallCache(path)
    cache1.mark_called("evt-1", "2026-07-08T14:00:00Z")

    cache2 = EventCallCache(path)
    assert cache2.already_called("evt-1") is True


def test_corrupt_cache_file_does_not_crash(tmp_path):
    path = tmp_path / "cache.json"
    path.write_text("{not valid", encoding="utf-8")
    cache = EventCallCache(path)
    assert cache.already_called("evt-1") is False
