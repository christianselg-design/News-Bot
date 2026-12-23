from core.news_signal_models import EmpfehlungAction
from core.prompt_builder import build_prompt


def test_prompt_contains_all_enum_values():
    prompt = build_prompt("B", "Trump announces tariffs", 0.87, "trumpstruth")
    for action in EmpfehlungAction:
        assert action.value in prompt


def test_prompt_contains_headline_and_score():
    prompt = build_prompt("A", "Fed cuts rates unexpectedly", 1.23, "forexfactory_calendar")
    assert "Fed cuts rates unexpectedly" in prompt
    assert "1.230" in prompt or "1.23" in prompt


def test_prompt_instructs_json_only_output():
    prompt = build_prompt("B", "headline", 0.6, "source")
    assert "JSON" in prompt


def test_prompt_instructs_not_to_recompute_surprise():
    prompt = build_prompt("B", "headline", 0.6, "source")
    assert "nicht" in prompt.lower()


def test_prompt_includes_candidate_assets_when_provided():
    prompt = build_prompt("B", "headline", 0.6, "source", affected_assets_candidates=["SPY", "BTC"])
    assert "SPY" in prompt
    assert "BTC" in prompt


def test_prompt_handles_no_candidate_assets():
    prompt = build_prompt("B", "headline", 0.6, "source", affected_assets_candidates=None)
    assert "keine" in prompt.lower() or "Keine" in prompt
