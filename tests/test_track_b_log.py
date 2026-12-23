import json

from core.track_b_log import TrackBLogWriter, TrackBNote


def _note(**overrides):
    defaults = dict(
        timestamp="2026-07-03T12:00:00Z",
        source_id="trumpstruth",
        headline="Trump announces new tariffs",
        entity_matched="Trump",
        keyword_matched=None,
        severity=1.0,
        credibility_tier=1.0,
        corroboration_factor=1.0,
        source_count=2,
        score=1.0,
        action="llm_triggered",
        reason="score=1.000>=threshold=0.6",
    )
    defaults.update(overrides)
    return TrackBNote(**defaults)


def test_append_writes_one_json_line(tmp_path):
    path = tmp_path / "track_b_scores.jsonl"
    writer = TrackBLogWriter(path)
    writer.append(_note())
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["entity_matched"] == "Trump"
    assert record["action"] == "llm_triggered"


def test_append_twice_appends(tmp_path):
    path = tmp_path / "track_b_scores.jsonl"
    writer = TrackBLogWriter(path)
    writer.append(_note())
    writer.append(_note(headline="Second story"))
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2


def test_none_fields_are_serializable(tmp_path):
    path = tmp_path / "track_b_scores.jsonl"
    writer = TrackBLogWriter(path)
    writer.append(_note(score=None, severity=None, entity_matched=None, keyword_matched=None, action="zero_severity_not_scored"))
    record = json.loads(path.read_text(encoding="utf-8").strip())
    assert record["score"] is None
