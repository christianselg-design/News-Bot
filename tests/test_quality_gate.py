from scraper.quality_gate import parse_numeric, run_quality_gate


def test_parse_numeric_plain_integer():
    assert parse_numeric("42") == 42.0


def test_parse_numeric_thousands_suffix():
    assert parse_numeric("180K") == 180_000.0


def test_parse_numeric_millions_suffix():
    assert parse_numeric("2.3M") == 2_300_000.0


def test_parse_numeric_negative_with_suffix():
    assert parse_numeric("-2.3M") == -2_300_000.0


def test_parse_numeric_percent():
    assert parse_numeric("4.1%") == 4.1


def test_parse_numeric_thousands_separator():
    assert parse_numeric("1,234") == 1234.0


def test_parse_numeric_garbage_returns_none():
    assert parse_numeric("not a number") is None


def test_parse_numeric_empty_returns_none():
    assert parse_numeric("") is None
    assert parse_numeric("   ") is None


def test_parse_numeric_none_returns_none():
    assert parse_numeric(None) is None


# --- run_quality_gate: check 1 (type check) ---


def test_gate_rejects_non_numeric():
    result = run_quality_gate("garbage")
    assert result.passed is False
    assert result.reason == "not_numeric"


def test_gate_accepts_plain_numeric_with_no_series_bounds():
    result = run_quality_gate("42", series_id=None)
    assert result.passed is True
    assert result.numeric_value == 42.0


# --- run_quality_gate: check 2 (plausibility bounds) ---


def test_gate_rejects_implausible_nfp_value():
    # Anhang C.3 example: NFP realistically between -2,000,000 and +2,000,000
    result = run_quality_gate("999999999", series_id="us_nonfarm_payrolls")
    assert result.passed is False
    assert result.reason == "implausible_value"


def test_gate_accepts_plausible_nfp_value():
    result = run_quality_gate("180K", series_id="us_nonfarm_payrolls")
    assert result.passed is True
    assert result.numeric_value == 180_000.0


def test_gate_boundary_value_is_accepted():
    result = run_quality_gate("2000000", series_id="us_nonfarm_payrolls")
    assert result.passed is True


def test_gate_just_past_boundary_is_rejected():
    result = run_quality_gate("2000001", series_id="us_nonfarm_payrolls")
    assert result.passed is False


# --- run_quality_gate: check 3 (consistency vs. stddev, flag not reject) ---


def test_gate_flags_extreme_deviation_but_still_passes():
    result = run_quality_gate(
        "180K", series_id="us_nonfarm_payrolls", reference_mean=2_300.0, reference_stddev=45_700.0
    )
    # deviation = |180000 - 2300| = 177700, 10x stddev = 457000 -> not flagged
    assert result.passed is True
    assert result.flags == []


def test_gate_flags_when_deviation_exceeds_10x_stddev():
    result = run_quality_gate(
        "2000000", series_id="us_nonfarm_payrolls", reference_mean=2_300.0, reference_stddev=1_000.0
    )
    # deviation ~= 1,997,700, 10x stddev = 10,000 -> way over -> flagged, but still passes
    assert result.passed is True
    assert "extreme_deviation_flagged_for_manual_review" in result.flags


def test_gate_zero_stddev_does_not_crash():
    result = run_quality_gate("180K", series_id="us_nonfarm_payrolls", reference_mean=180_000.0, reference_stddev=0.0)
    assert result.passed is True
    assert result.flags == []
