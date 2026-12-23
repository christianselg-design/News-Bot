from backfill.event_canonicalizer import canonicalize_country, canonicalize_name


def test_strips_single_trailing_parenthetical():
    assert canonicalize_name("Retail Sales (MoM)") == "retail sales"


def test_strips_month_marker():
    assert canonicalize_name("ADP Nonfarm Employment Change  (Jun)") == "adp nonfarm employment change"


def test_strips_double_trailing_parenthetical():
    assert canonicalize_name("Retail Sales (MoM) (Jun)") == "retail sales"


def test_no_parenthetical_unchanged_besides_case():
    assert canonicalize_name("Crude Oil Inventories") == "crude oil inventories"


def test_normalizes_internal_whitespace():
    assert canonicalize_name("CPI   (YoY)") == "cpi"


def test_country_is_lowercased_and_stripped():
    assert canonicalize_country("  United States  ") == "united states"


def test_two_differently_worded_names_for_same_series_canonicalize_to_related_but_distinct_strings():
    # Canonicalization alone does NOT make "Nonfarm Payrolls" equal
    # "Non-Farm Employment Change" — that's what the mapping table
    # (event_mapper.py) is for. This test documents that boundary.
    a = canonicalize_name("Nonfarm Payrolls")
    b = canonicalize_name("Non-Farm Employment Change")
    assert a != b
