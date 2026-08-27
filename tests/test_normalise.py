from __future__ import annotations

import pytest

from src.normalise import (
    ValueParseError,
    apply_scale_sign,
    parse_model_value,
    tolerance,
    units_match,
    value_correct,
    values_match,
)


def test_scale_six_on_1234() -> None:
    """PLAN.md 3.4: displayed 1 234 with scale='6' is 1.234e9."""
    displayed = parse_model_value("1 234")
    assert apply_scale_sign(displayed, 6, None) == pytest.approx(1.234e9)


def test_sign_applied_after_scale() -> None:
    """Negating before scaling gives the same magnitude here, so the assertion
    that discriminates is order with a non-multiplicative step absent: use the
    explicit two-step check instead."""
    assert apply_scale_sign(1234.0, 6, "-") == pytest.approx(-1.234e9)
    # sign is not applied when absent, and scale=None is a no-op.
    assert apply_scale_sign(1234.0, None, None) == pytest.approx(1234.0)
    assert apply_scale_sign(1234.0, None, "-") == pytest.approx(-1234.0)


def test_display_parentheses_do_not_flip_gold_sign() -> None:
    """A figure shown as '(1 234)' may carry a positive XBRL value. A model
    answer of 1234 against that positive gold is a match."""
    gold_value = "1234"
    correct, parse_error = value_correct("1234", "EUR", gold_value, "iso4217:EUR", 0)
    assert correct
    assert parse_error is None


def test_parenthesised_model_answer_is_a_parse_error_not_a_negation() -> None:
    with pytest.raises(ValueParseError):
        parse_model_value("(1234)")
    correct, parse_error = value_correct("(1234)", "EUR", "1234", "iso4217:EUR", 0)
    assert not correct
    assert parse_error is not None


@pytest.mark.parametrize("text", ["1 234", "1\u00a0234", "1\u202f234", " 1234 "])
def test_space_class_separators_are_stripped(text: str) -> None:
    assert parse_model_value(text) == pytest.approx(1234.0)


@pytest.mark.parametrize("text", ["1,234", "1.234.567", "1234 EUR", "1e6", "", "abc"])
def test_ambiguous_or_malformed_values_are_rejected(text: str) -> None:
    with pytest.raises(ValueParseError):
        parse_model_value(text)


def test_decimals_tolerance() -> None:
    assert tolerance(-3) == pytest.approx(500.0)
    assert tolerance(0) == pytest.approx(0.5)
    assert tolerance(None) == 0.0
    assert values_match(1234500.0, 1234000.0, -3)
    assert not values_match(1234501.0, 1234000.0, -3)
    assert values_match(1234.0, 1234.0, None)
    assert not values_match(1234.0001, 1234.0, None)


def test_unit_matching() -> None:
    assert units_match("EUR", "iso4217:EUR")
    assert units_match("iso4217:eur", "iso4217:EUR")
    assert not units_match("USD", "iso4217:EUR")
    assert not units_match(None, "iso4217:EUR")


def test_currency_mismatch_is_incorrect_not_a_parse_error() -> None:
    correct, parse_error = value_correct("1234", "USD", "1234", "iso4217:EUR", 0)
    assert not correct
    assert parse_error is None


def test_abstention_is_incorrect_with_no_parse_error() -> None:
    correct, parse_error = value_correct(None, None, "1234", "iso4217:EUR", 0)
    assert not correct
    assert parse_error is None