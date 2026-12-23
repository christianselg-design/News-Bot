import json

from core.low_impact_log import LowImpactLogWriter, LowImpactNote


def _note(**overrides):
    defaults = dict(
        timestamp="2026-07-03T12:35:00Z",
        source_id="forexfactory_actual_scraper",
        country="USD",
        event_title="Non-Farm Employment Change",
        actual="180K",
        forecast="180K",
        previous="150K",
        z_score=0.02,
        action="below_threshold_note",
        reason="z=0.02<threshold=1.0",
    )
    defaults.update(overrides)
    return LowImpactNote(**defaults)


def test_append_writes_one_json_line(tmp_path):
    path = tmp_path / "low_impact_log.jsonl"
    writer = LowImpactLogWriter(path)
    writer.append(_note())
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["event_title"] == "Non-Farm Employment Change"
    assert record["z_score"] == 0.02


def test_append_twice_appends_not_overwrites(tmp_path):
    path = tmp_path / "low_impact_log.jsonl"
    writer = LowImpactLogWriter(path)
    writer.append(_note())
    writer.append(_note(event_title="Unemployment Rate"))
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2


def test_z_score_none_is_serializable(tmp_path):
    path = tmp_path / "low_impact_log.jsonl"
    writer = LowImpactLogWriter(path)
    writer.append(_note(z_score=None, action="insufficient_sample_note"))
    record = json.loads(path.read_text(encoding="utf-8").strip())
    assert record["z_score"] is None
