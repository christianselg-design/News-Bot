from unittest.mock import Mock, patch

import pytest
import requests

from core.calendar_models import CalendarEvent
from sources.base import SourceFetchError
from sources.calendar_xml_source import CalendarXmlSource

VALID_CALENDAR_XML = b"""<?xml version="1.0"?>
<weeklyevents>
  <event>
    <title>Non-Farm Employment Change</title>
    <country>USD</country>
    <date>07-03-2026</date>
    <time>12:30pm</time>
    <impact>High</impact>
    <forecast>180K</forecast>
    <previous>150K</previous>
  </event>
  <event>
    <title>Unemployment Rate</title>
    <country>USD</country>
    <date>07-03-2026</date>
    <time>12:30pm</time>
    <impact>High</impact>
    <forecast>4.1%</forecast>
    <previous>4.0%</previous>
  </event>
</weeklyevents>
"""

SOURCE_CFG = {
    "id": "forexfactory_calendar",
    "url": "https://nfs.faireconomy.media/ff_calendar_thisweek.xml",
    "track": "A",
    "asset_scope": "both",
    "credibility_tier": None,
    "language": "en",
}


def _mock_response(content: bytes, status_code: int = 200):
    resp = Mock()
    resp.content = content
    resp.status_code = status_code
    resp.raise_for_status = Mock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status_code} error")
    return resp


def test_parses_valid_calendar_xml():
    with patch("sources.calendar_xml_source.requests.get", return_value=_mock_response(VALID_CALENDAR_XML)):
        source = CalendarXmlSource(SOURCE_CFG)
        events = source.poll()

    assert len(events) == 2
    assert all(isinstance(e, CalendarEvent) for e in events)
    assert events[0].event_title == "Non-Farm Employment Change"
    assert events[0].country == "USD"
    assert events[0].forecast == "180K"
    assert events[0].impact == "high"
    assert events[0].event_datetime == "07-03-2026 12:30pm"


def test_empty_week_with_short_response_is_not_an_error():
    empty = b"<weeklyevents></weeklyevents>"
    with patch("sources.calendar_xml_source.requests.get", return_value=_mock_response(empty)):
        source = CalendarXmlSource(SOURCE_CFG)
        events = source.poll()
    assert events == []


def test_schema_change_with_no_event_tags_raises():
    # Well-formed XML, substantial payload, but no <event> elements anywhere —
    # smells like ForexFactory changed their structure, must fail closed.
    padding = "<!-- " + ("x" * 300) + " -->"
    changed_schema = f"<weeklyevents>{padding}<row><name>foo</name></row></weeklyevents>".encode()
    with patch("sources.calendar_xml_source.requests.get", return_value=_mock_response(changed_schema)):
        source = CalendarXmlSource(SOURCE_CFG)
        with pytest.raises(SourceFetchError):
            source.poll()


def test_malformed_xml_raises_source_fetch_error():
    with patch(
        "sources.calendar_xml_source.requests.get",
        return_value=_mock_response(b"<weeklyevents><event><title>Unclosed"),
    ):
        source = CalendarXmlSource(SOURCE_CFG)
        with pytest.raises(SourceFetchError):
            source.poll()


def test_http_error_raises_source_fetch_error():
    with patch("sources.calendar_xml_source.requests.get", return_value=_mock_response(b"", status_code=500)):
        source = CalendarXmlSource(SOURCE_CFG)
        with pytest.raises(SourceFetchError):
            source.poll()


def test_event_missing_title_is_skipped_not_crashed():
    xml = b"""<weeklyevents>
      <event><country>USD</country><date>07-03-2026</date></event>
    </weeklyevents>"""
    with patch("sources.calendar_xml_source.requests.get", return_value=_mock_response(xml)):
        source = CalendarXmlSource(SOURCE_CFG)
        events = source.poll()
    assert events == []


def test_xxe_payload_does_not_leak_local_file():
    """defusedxml must reject external entity expansion outright."""
    xxe_payload = b"""<?xml version="1.0"?>
<!DOCTYPE weeklyevents [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
<weeklyevents><event><title>&xxe;</title><country>USD</country></event></weeklyevents>"""
    with patch("sources.calendar_xml_source.requests.get", return_value=_mock_response(xxe_payload)):
        source = CalendarXmlSource(SOURCE_CFG)
        with pytest.raises(SourceFetchError):
            source.poll()
