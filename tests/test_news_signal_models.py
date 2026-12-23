"""The most important test file for Phase 6: proves free-text LLM output
can never masquerade as a valid bot action (Anhang F.2)."""
import pytest

from core.news_signal_models import EmpfehlungAction, NewsSignal, SignalValidationError

VALID_RAW = {
    "headline_de": "Fed überrascht mit Zinssenkung",
    "sentiment": "bullish_equities_bearish_usd",
    "affected_assets": ["SPY", "BTC"],
    "empfehlung_action": "PAUSE_BOTS",
    "empfehlung_text_de": "Empfehlung: Bots vorsichtshalber pausieren.",
    "confidence": 0.9,
}

COMMON_KWARGS = dict(
    event_id="evt-123",
    track="B",
    source="Federal Reserve",
    surprise_score=0.87,
    timestamp="2026-07-08T14:00:00Z",
)


def test_valid_response_constructs_signal():
    signal = NewsSignal.from_llm_response(VALID_RAW, **COMMON_KWARGS)
    assert signal.empfehlung_action == EmpfehlungAction.PAUSE_BOTS
    assert signal.surprise_score == 0.87  # passed through, not read from raw
    assert signal.event_id == "evt-123"


def test_all_enum_values_are_accepted():
    for action in EmpfehlungAction:
        raw = dict(VALID_RAW, empfehlung_action=action.value)
        signal = NewsSignal.from_llm_response(raw, **COMMON_KWARGS)
        assert signal.empfehlung_action == action


# --- The core requirement: invalid/unknown action must never produce a signal ---


def test_unknown_action_value_is_rejected():
    raw = dict(VALID_RAW, empfehlung_action="SELL_EVERYTHING_NOW")
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


def test_free_text_action_is_rejected():
    """The literal failure mode this design prevents: the LLM writing a
    sentence instead of picking from the closed enum."""
    raw = dict(VALID_RAW, empfehlung_action="Ich empfehle, die Bots zu pausieren, da die Situation unklar ist.")
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


def test_lowercase_variant_of_valid_action_is_rejected():
    """Enum values are exact-match, not case-normalized — no silent coercion."""
    raw = dict(VALID_RAW, empfehlung_action="pause_bots")
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


def test_empty_action_is_rejected():
    raw = dict(VALID_RAW, empfehlung_action="")
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


def test_none_action_is_rejected():
    raw = dict(VALID_RAW, empfehlung_action=None)
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


# --- Other required-field validation ---


def test_missing_required_field_is_rejected():
    raw = {k: v for k, v in VALID_RAW.items() if k != "empfehlung_text_de"}
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


def test_confidence_out_of_range_is_rejected():
    raw = dict(VALID_RAW, confidence=1.5)
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


def test_negative_confidence_is_rejected():
    raw = dict(VALID_RAW, confidence=-0.1)
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


def test_confidence_boundary_values_accepted():
    for c in (0.0, 1.0):
        raw = dict(VALID_RAW, confidence=c)
        signal = NewsSignal.from_llm_response(raw, **COMMON_KWARGS)
        assert signal.confidence == c


def test_affected_assets_not_a_list_is_rejected():
    raw = dict(VALID_RAW, affected_assets="SPY")
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


def test_affected_assets_with_non_string_entries_is_rejected():
    raw = dict(VALID_RAW, affected_assets=["SPY", 123])
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


def test_empty_headline_de_is_rejected():
    raw = dict(VALID_RAW, headline_de="   ")
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(raw, **COMMON_KWARGS)


def test_response_not_a_dict_is_rejected():
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response("not a dict", **COMMON_KWARGS)


def test_response_list_instead_of_dict_is_rejected():
    with pytest.raises(SignalValidationError):
        NewsSignal.from_llm_response(["headline_de"], **COMMON_KWARGS)


# --- surprise_score is never taken from the LLM response ---


def test_surprise_score_in_raw_response_is_ignored():
    """Even if a model hallucinates its own surprise_score field, it must
    have zero effect — the caller-supplied value is the only source of truth
    (Anhang F.1)."""
    raw = dict(VALID_RAW, surprise_score=0.01)
    signal = NewsSignal.from_llm_response(raw, **COMMON_KWARGS)
    assert signal.surprise_score == 0.87  # from COMMON_KWARGS, not the raw dict's 0.01


def test_to_dict_serializes_enum_as_plain_string():
    signal = NewsSignal.from_llm_response(VALID_RAW, **COMMON_KWARGS)
    d = signal.to_dict()
    assert d["empfehlung_action"] == "PAUSE_BOTS"
    assert isinstance(d["empfehlung_action"], str)
