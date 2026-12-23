from unittest.mock import Mock, patch

import pytest
import requests

from core.models import RawNewsItem
from sources.api_poll_source import ApiPollSource
from sources.base import SourceFetchError

SOURCE_CFG = {
    "id": "gdelt_doc",
    "url": "https://api.gdeltproject.org/api/v2/doc/doc",
    "query_params": {"query": "finance", "mode": "artlist", "format": "json"},
    "track": "B",
    "asset_scope": "both",
    "credibility_tier": 0.5,
    "language": "multi",
}


def _mock_response(json_payload=None, status_code=200, raise_on_json=False):
    resp = Mock()
    resp.status_code = status_code
    resp.raise_for_status = Mock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status_code} error")
    if raise_on_json:
        resp.json = Mock(side_effect=ValueError("not json"))
    else:
        resp.json = Mock(return_value=json_payload or {})
    return resp


def test_parses_valid_gdelt_response():
    payload = {
        "articles": [
            {
                "title": "Central bank surprises markets",
                "url": "https://example.com/story",
                "seendate": "20260702T143200Z",
                "language": "English",
            }
        ]
    }
    with patch("sources.api_poll_source.requests.get", return_value=_mock_response(payload)):
        source = ApiPollSource(SOURCE_CFG)
        items = source.poll()

    assert len(items) == 1
    assert isinstance(items[0], RawNewsItem)
    assert items[0].headline == "Central bank surprises markets"
    assert items[0].published_at == "20260702T143200Z"


def test_missing_articles_key_raises():
    with patch("sources.api_poll_source.requests.get", return_value=_mock_response({"status": "ok"})):
        source = ApiPollSource(SOURCE_CFG)
        with pytest.raises(SourceFetchError):
            source.poll()


def test_empty_articles_list_is_not_an_error():
    with patch("sources.api_poll_source.requests.get", return_value=_mock_response({"articles": []})):
        source = ApiPollSource(SOURCE_CFG)
        assert source.poll() == []


def test_non_json_response_raises():
    with patch("sources.api_poll_source.requests.get", return_value=_mock_response(raise_on_json=True)):
        source = ApiPollSource(SOURCE_CFG)
        with pytest.raises(SourceFetchError):
            source.poll()


def test_http_error_raises():
    with patch("sources.api_poll_source.requests.get", return_value=_mock_response(status_code=429)):
        source = ApiPollSource(SOURCE_CFG)
        with pytest.raises(SourceFetchError):
            source.poll()


def test_article_missing_url_is_skipped():
    payload = {"articles": [{"title": "No url here"}]}
    with patch("sources.api_poll_source.requests.get", return_value=_mock_response(payload)):
        source = ApiPollSource(SOURCE_CFG)
        assert source.poll() == []
