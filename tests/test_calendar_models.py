import pytest

from core.calendar_models import CalendarEvent


def _event(**overrides):
    defaults = dict(
        source_id="forexfactory_calendar",
        fetched_at="2026-07-02T14:00:00Z",
        country="USD",
        event_title="Non-Farm Employment Change",
        event_datetime="2026-07-03 12:30",
        impact="High",
        forecast="180K",
        previous="150K",
    )
    defaults.update(overrides)
    return CalendarEvent(**defaults)


def test_impact_is_lowercased():
    event = _event(impact="High")
    assert event.impact == "high"


def test_unknown_impact_value_falls_back_to_unknown():
    event = _event(impact="super-critical")
    assert event.impact == "unknown"


def test_empty_title_raises():
    with pytest.raises(ValueError):
        _event(event_title="")


def test_event_id_stable_across_recurring_instances():
    """Same recurring series (e.g. monthly NFP) must map to the same series
    id regardless of which month's instance it is (Anhang D mapping table)."""
    jan = _event(event_datetime="2026-01-03 12:30")
    feb = _event(event_datetime="2026-02-06 12:30")
    assert jan.event_id() == feb.event_id()


def test_event_id_differs_for_different_country():
    us = _event(country="USD")
    eu = _event(country="EUR")
    assert us.event_id() != eu.event_id()


def test_instance_key_differs_per_occurrence():
    jan = _event(event_datetime="2026-01-03 12:30")
    feb = _event(event_datetime="2026-02-06 12:30")
    assert jan.instance_key() != feb.instance_key()


def test_to_raw_news_item_carries_track_a_and_forecast_in_headline():
    event = _event()
    raw = event.to_raw_news_item(asset_scope="both")
    assert raw.track == "A"
    assert "180K" in raw.headline
    assert raw.url.startswith("calendar://forexfactory_calendar/")


def test_roundtrip_dict():
    event = _event()
    restored = CalendarEvent.from_dict(event.to_dict())
    assert restored == event
