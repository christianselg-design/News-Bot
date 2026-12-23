"""ClaudeClient tests — the real Anthropic SDK is always replaced by a Mock
via the `sdk_client` constructor param, so these tests make zero real API
calls (same fail-closed-testing spirit as every other external-I/O module
in this project)."""
from unittest.mock import Mock

import anthropic
import pytest

from core.circuit_breaker import CircuitBreaker
from core.claude_client import ClaudeCallError, ClaudeClient


def _mock_sdk_response(text: str):
    block = Mock()
    block.text = text
    response = Mock()
    response.content = [block]
    return response


def _client(tmp_path, sdk_client, max_retries=3, sleep_fn=None):
    cb = CircuitBreaker(tmp_path / "cb.json", threshold=5)
    return ClaudeClient(
        api_key="fake-key-not-used",
        circuit_breaker=cb,
        max_retries=max_retries,
        sleep_fn=sleep_fn or (lambda seconds: None),
        sdk_client=sdk_client,
    ), cb


def test_successful_call_returns_parsed_json(tmp_path):
    sdk = Mock()
    sdk.messages.create.return_value = _mock_sdk_response('{"empfehlung_action": "PAUSE_BOTS"}')
    client, cb = _client(tmp_path, sdk)

    result = client.call("some prompt")
    assert result == {"empfehlung_action": "PAUSE_BOTS"}
    assert cb.is_disabled("claude_api") is False


def test_extracts_json_from_surrounding_text():
    sdk = Mock()
    sdk.messages.create.return_value = _mock_sdk_response(
        'Here is the JSON:\n```json\n{"a": 1}\n```\nHope that helps!'
    )
    from core.claude_client import _extract_json

    text = sdk.messages.create.return_value.content[0].text
    assert _extract_json(text) == {"a": 1}


def test_retries_on_transient_error_then_succeeds(tmp_path):
    sdk = Mock()
    sdk.messages.create.side_effect = [
        anthropic.APIConnectionError(request=Mock()),
        _mock_sdk_response('{"ok": true}'),
    ]
    sleeps = []
    client, cb = _client(tmp_path, sdk, sleep_fn=sleeps.append)

    result = client.call("prompt")
    assert result == {"ok": True}
    assert sleeps == [1]  # one backoff before the second (successful) attempt
    assert sdk.messages.create.call_count == 2


def test_exhausts_retries_and_raises(tmp_path):
    sdk = Mock()
    sdk.messages.create.side_effect = anthropic.APIConnectionError(request=Mock())
    sleeps = []
    client, cb = _client(tmp_path, sdk, max_retries=3, sleep_fn=sleeps.append)

    with pytest.raises(ClaudeCallError):
        client.call("prompt")

    assert sdk.messages.create.call_count == 3
    assert sleeps == [1, 2]  # backoff between attempts 1->2 and 2->3, none after the last


def test_exhausted_retries_records_circuit_breaker_failure(tmp_path):
    sdk = Mock()
    sdk.messages.create.side_effect = anthropic.APIConnectionError(request=Mock())
    client, cb = _client(tmp_path, sdk, max_retries=1, sleep_fn=lambda s: None)

    with pytest.raises(ClaudeCallError):
        client.call("prompt")

    assert cb._get("claude_api").consecutive_failures == 1


def test_circuit_breaker_disabled_blocks_call_without_hitting_sdk(tmp_path):
    sdk = Mock()
    cb = CircuitBreaker(tmp_path / "cb.json", threshold=1)
    cb.record_failure("claude_api", "boom")  # threshold=1 -> immediately disabled
    client = ClaudeClient(
        api_key="fake", circuit_breaker=cb, sdk_client=sdk, sleep_fn=lambda s: None
    )

    with pytest.raises(ClaudeCallError):
        client.call("prompt")
    sdk.messages.create.assert_not_called()


def test_empty_response_content_is_treated_as_failure(tmp_path):
    sdk = Mock()
    empty_response = Mock()
    empty_response.content = []
    sdk.messages.create.return_value = empty_response
    client, cb = _client(tmp_path, sdk, max_retries=1)

    with pytest.raises(ClaudeCallError):
        client.call("prompt")


def test_non_json_response_text_is_treated_as_failure(tmp_path):
    sdk = Mock()
    sdk.messages.create.return_value = _mock_sdk_response("Sorry, I cannot help with that.")
    client, cb = _client(tmp_path, sdk, max_retries=1)

    with pytest.raises(ClaudeCallError):
        client.call("prompt")


def test_successful_call_resets_consecutive_failure_counter(tmp_path):
    sdk = Mock()
    cb = CircuitBreaker(tmp_path / "cb.json", threshold=5)
    cb.record_failure("claude_api", "earlier failure")
    cb.record_failure("claude_api", "earlier failure")
    sdk.messages.create.return_value = _mock_sdk_response('{"ok": true}')
    client = ClaudeClient(api_key="fake", circuit_breaker=cb, sdk_client=sdk, sleep_fn=lambda s: None)

    client.call("prompt")
    assert cb._get("claude_api").consecutive_failures == 0


def test_never_constructs_a_real_anthropic_client_when_sdk_client_provided(tmp_path):
    """Guard rail: ensure passing sdk_client bypasses real client construction."""
    sdk = Mock()
    sdk.messages.create.return_value = _mock_sdk_response('{"ok": true}')
    client, _ = _client(tmp_path, sdk)
    assert client._client is sdk
