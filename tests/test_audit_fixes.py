"""Falsifiers for the three audit fixes. Each asserts the defective behaviour is
gone, not that a particular line is present."""
from __future__ import annotations

from decimal import Decimal

import pytest

from src.closed_book import Cell, nested_bootstrap
from src.normalise import parse_model_value, value_correct


def cell(**kw: object) -> Cell:
    base = dict(
        provider="p", lei="L", call=0, field="revenue",
        correct=False, abstained=False, parse_error=False,
        relative=None, gold_eligible=True,
    )
    base.update(kw)
    return Cell(**base)  # type: ignore[arg-type]


# ---------------------------------------------------------------- Severity 1

def test_abstention_on_eligible_gold_stays_in_relative_denominator() -> None:
    """The defect: hit() returned None for an abstention, dropping the cell from
    `den`. One hit and one abstention over eligible gold is 50%, not 100%."""
    scored = [
        cell(lei="A", relative=0.01),
        cell(lei="B", relative=None, abstained=True),
    ]
    point, _, _ = nested_bootstrap(scored, "relative", band=0.10)
    assert point == pytest.approx(0.5)


def test_parse_error_on_eligible_gold_stays_in_denominator() -> None:
    scored = [
        cell(lei="A", relative=0.01),
        cell(lei="B", relative=None, parse_error=True),
    ]
    point, _, _ = nested_bootstrap(scored, "relative", band=0.10)
    assert point == pytest.approx(0.5)


def test_ineligible_gold_still_leaves_the_denominator() -> None:
    """The converse. EVAL.md 12.5 restricts the band to |gold| >= EUR 1M, so a
    below-floor cell must not be counted as a miss."""
    scored = [
        cell(lei="A", relative=0.01),
        cell(lei="B", relative=None, gold_eligible=False),
    ]
    point, _, _ = nested_bootstrap(scored, "relative", band=0.10)
    assert point == pytest.approx(1.0)


def test_relative_denominator_is_not_the_answered_subset() -> None:
    """Three answered hits and seven abstentions is 30%, which is what the
    headline claimed as 43.6% before the fix."""
    scored = [cell(lei=f"A{i}", relative=0.01) for i in range(3)]
    scored += [cell(lei=f"B{i}", relative=None, abstained=True) for i in range(7)]
    point, _, _ = nested_bootstrap(scored, "relative", band=0.10)
    assert point == pytest.approx(0.3)


# ---------------------------------------------------------------- Severity 2

def test_exact_boundary_at_decimals_two_is_a_match() -> None:
    """1234.005 vs 1234.000 at decimals=2 is exactly on the 0.005 tolerance.
    Binary float subtraction yields 0.005000000000109139 and rejects it."""
    correct, err = value_correct("1234.005", "EUR", "1234.000", "iso4217:EUR", 2)
    assert err is None
    assert correct


def test_just_outside_boundary_is_still_rejected() -> None:
    """Guards against a fix that widens the tolerance instead of exactifying it."""
    correct, _ = value_correct("1234.0051", "EUR", "1234.000", "iso4217:EUR", 2)
    assert not correct


def test_infinite_precision_does_not_collapse_distinct_decimals() -> None:
    """decimals=None means exact. Two strings that round to the same double are
    not equal in base 10 and must not score correct."""
    a, b = "0.1", "0.1000000000000000000001"
    assert float(a) == float(b)
    assert Decimal(a) != Decimal(b)
    correct, err = value_correct(b, "EUR", a, "iso4217:EUR", None)
    assert err is None
    assert not correct


def test_negative_decimals_unchanged() -> None:
    """decimals <= 0 was already exact under binary float; the published Arm B
    figures must not move for these cells."""
    assert value_correct("1234500", "EUR", "1234000", "iso4217:EUR", -3)[0]
    assert not value_correct("1234501", "EUR", "1234000", "iso4217:EUR", -3)[0]


def test_parse_model_value_still_returns_float() -> None:
    """apply_scale_sign multiplies by a float and src/extract.py uses this as a
    validator only. Returning Decimal would raise TypeError there."""
    assert isinstance(parse_model_value("1 234"), float)


def test_parse_errors_and_unit_mismatch_unchanged() -> None:
    assert value_correct("(1234)", "EUR", "1234", "iso4217:EUR", 0)[1] is not None
    assert value_correct("1234", "USD", "1234", "iso4217:EUR", 0) == (False, None)
    assert value_correct(None, None, "1234", "iso4217:EUR", 0) == (False, None)