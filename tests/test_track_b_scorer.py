"""Track B scorer tests (Anhang B + Abschnitt 5). The most important test
here is test_multiple_entity_hits_do_not_score_higher_than_a_single_hit —
it proves the "Maximum statt Summe" rule from Anhang B.3 actually holds.
"""
from pathlib import Path

import pytest

from core.models import RawNewsItem
from core.track_b_scorer import (
    EntityKeywordMatcher,
    TRIGGER_THRESHOLD,
    compute_severity,
    corroboration_factor,
    score_track_b_event,
)

ENTITIES_PATH = Path(__file__).parent.parent / "config" / "track_b_entities.yaml"
KEYWORDS_PATH = Path(__file__).parent.parent / "config" / "track_b_keywords.yaml"


@pytest.fixture
def matcher():
    return EntityKeywordMatcher(ENTITIES_PATH, KEYWORDS_PATH)


def _item(headline, credibility_tier=1.0, source_id="trumpstruth"):
    return RawNewsItem(
        source_id=source_id,
        track="B",
        asset_scope="both",
        credibility_tier=credibility_tier,
        fetched_at="2026-07-03T12:00:00Z",
        published_at=None,
        headline=headline,
        url="https://example.com/a",
        language="en",
    )


# --- Entity / keyword matching ---


def test_finds_trump_entity(matcher):
    match = matcher.find_best_entity("Trump announces new tariffs on China")
    assert match is not None
    assert match.name == "Trump"
    assert match.weight == 1.0


def test_finds_tier1_keyword(matcher):
    match = matcher.find_best_keyword("Exchange hack drains millions from hot wallet")
    assert match is not None
    assert match.tier == 1


def test_no_entity_match_returns_none(matcher):
    assert matcher.find_best_entity("Local bakery wins award") is None


def test_no_keyword_match_returns_none(matcher):
    assert matcher.find_best_keyword("Local bakery wins award") is None


def test_entity_matching_is_case_insensitive(matcher):
    assert matcher.find_best_entity("trump threatens new sanctions") is not None


def test_entity_word_boundary_avoids_false_positive(matcher):
    # "OPEC" should not match inside an unrelated longer word
    assert matcher.find_best_entity("The opeceffect was minimal") is None


# --- Severity: MAX not SUM (Anhang B.3, explicitly requested test) ---


def test_severity_is_average_of_entity_and_keyword_when_both_present(matcher):
    entity = matcher.find_best_entity("Trump threatens new sanctions")
    keyword = matcher.find_best_keyword("Trump threatens new sanctions")
    severity = compute_severity(entity, keyword)
    assert severity == (entity.weight + keyword.weight) / 2


def test_severity_uses_only_entity_weight_when_no_keyword(matcher):
    entity = matcher.find_best_entity("Trump gives a speech")
    keyword = matcher.find_best_keyword("Trump gives a speech")
    assert keyword is None
    severity = compute_severity(entity, keyword)
    assert severity == entity.weight


def test_multiple_entity_hits_do_not_score_higher_than_a_single_hit(matcher):
    """The concrete regression test the task asked for: a headline naming
    BOTH Trump (1.0) and Fed-Chair (1.0) must NOT score higher than a
    headline naming just one of them — severity uses the max, not the sum."""
    single_entity_headline = "Trump indicted over campaign finance case"
    multi_entity_headline = "Trump and Fed-Chair Powell clash over indicted campaign finance case"

    single_entity = matcher.find_best_entity(single_entity_headline)
    single_keyword = matcher.find_best_keyword(single_entity_headline)
    single_severity = compute_severity(single_entity, single_keyword)

    multi_entity = matcher.find_best_entity(multi_entity_headline)
    multi_keyword = matcher.find_best_keyword(multi_entity_headline)
    multi_severity = compute_severity(multi_entity, multi_keyword)

    assert single_severity == multi_severity  # both entities weigh 1.0 -> same max, not 2.0


def test_zero_matches_gives_zero_severity(matcher):
    assert compute_severity(None, None) == 0.0


# --- Corroboration factor table ---


def test_corroboration_factor_single_source():
    assert corroboration_factor(1) == 0.5


def test_corroboration_factor_two_sources():
    assert corroboration_factor(2) == 1.0


def test_corroboration_factor_three_sources():
    assert corroboration_factor(3) == 1.0


def test_corroboration_factor_four_sources():
    assert corroboration_factor(4) == 1.3


def test_corroboration_factor_many_sources_still_1_3():
    assert corroboration_factor(10) == 1.3


def test_corroboration_factor_zero_sources_is_zero():
    assert corroboration_factor(0) == 0.0


# --- score_track_b_event end-to-end ---


def test_high_credibility_high_severity_strong_corroboration_triggers(matcher):
    item = _item("Trump declares war, halts trading immediately", credibility_tier=1.0)
    result = score_track_b_event(item, matcher, independent_source_count=4)
    assert result.triggers_llm is True
    assert result.action == "llm_triggered"
    assert result.score >= TRIGGER_THRESHOLD


def test_low_credibility_low_corroboration_does_not_trigger(matcher):
    item = _item("Sources say Trump could consider tariffs", credibility_tier=0.5)
    result = score_track_b_event(item, matcher, independent_source_count=1)
    assert result.triggers_llm is False
    assert result.action == "below_threshold"


def test_score_capped_at_one_even_with_max_inputs(matcher):
    item = _item("Trump declares war, halts trading immediately", credibility_tier=1.0)
    result = score_track_b_event(item, matcher, independent_source_count=10)  # factor 1.3
    assert result.score <= 1.0


def test_pure_keyword_match_scores_as_expected(matcher):
    item = _item("Market halts trading after exploit drains funds", credibility_tier=1.0)
    result = score_track_b_event(item, matcher, independent_source_count=2)  # factor 1.0
    assert result.score == pytest.approx(0.95, rel=1e-6)  # severity = tier-1 keyword weight only, no entity
    assert result.triggers_llm is True


def test_score_exactly_at_threshold_triggers(matcher):
    # entity-only severity=1.0 (Trump), credibility=0.6, factor=1.0 (2 sources) -> score == 0.6 exactly
    item = _item("Trump gives a speech at rally", credibility_tier=0.6)
    result = score_track_b_event(item, matcher, independent_source_count=2)
    assert result.score == pytest.approx(0.6, rel=1e-9)
    assert result.triggers_llm is True
    assert result.action == "llm_triggered"


def test_score_just_below_threshold_does_not_trigger(matcher):
    item = _item("Trump gives a speech at rally", credibility_tier=0.59)
    result = score_track_b_event(item, matcher, independent_source_count=2)
    assert result.score < TRIGGER_THRESHOLD
    assert result.triggers_llm is False
    assert result.action == "below_threshold"


# --- Fail-closed: severity == 0 must never be scored ---


def test_zero_severity_item_is_not_scored(matcher):
    item = _item("Local bakery wins regional award")
    result = score_track_b_event(item, matcher, independent_source_count=1)
    assert result.triggers_llm is False
    assert result.action == "zero_severity_not_scored"
    assert result.score is None
    assert result.reason == "no_entity_or_keyword_match"


def test_missing_credibility_tier_is_not_scored(matcher):
    item = _item("Trump declares war on trading partners", credibility_tier=None)
    result = score_track_b_event(item, matcher, independent_source_count=1)
    assert result.triggers_llm is False
    assert result.score is None
    assert result.reason == "missing_credibility_tier"


def test_zero_credibility_tier_is_not_scored(matcher):
    item = _item("Trump declares war on trading partners", credibility_tier=0.0)
    result = score_track_b_event(item, matcher, independent_source_count=1)
    assert result.triggers_llm is False
    assert result.reason == "missing_credibility_tier"


def test_track_a_item_rejected():
    item = RawNewsItem(
        source_id="forexfactory_calendar",
        track="A",
        asset_scope="both",
        credibility_tier=None,
        fetched_at="2026-07-03T12:00:00Z",
        published_at=None,
        headline="USD Non-Farm Employment Change",
        url="calendar://x/1",
        language="en",
    )
    matcher = EntityKeywordMatcher(ENTITIES_PATH, KEYWORDS_PATH)
    with pytest.raises(ValueError):
        score_track_b_event(item, matcher)


# --- Config loading fail-closed ---


def test_missing_entities_file_fails_closed(tmp_path):
    with pytest.raises(FileNotFoundError):
        EntityKeywordMatcher(tmp_path / "missing.yaml", KEYWORDS_PATH)


def test_missing_keywords_file_fails_closed(tmp_path):
    with pytest.raises(FileNotFoundError):
        EntityKeywordMatcher(ENTITIES_PATH, tmp_path / "missing.yaml")


def test_empty_entities_list_fails_closed(tmp_path):
    path = tmp_path / "entities.yaml"
    path.write_text("entities: []\n", encoding="utf-8")
    with pytest.raises(ValueError):
        EntityKeywordMatcher(path, KEYWORDS_PATH)
