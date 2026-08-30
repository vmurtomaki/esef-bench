"""Numeric normalisation and value-correctness comparison (EVAL.md 2.3, PLAN.md 3.4).

The gold value is the xBRL-JSON fact value. Per SCHEMA.md there is no scale
aspect in the OIM and no sign flip is applied to gold: the fact value is already
signed and already in base units. `apply_scale_sign` therefore exists to model
the *Inline XBRL display -> fact value* transform, which is what the fixture
tests assert; it is not applied to gold at scoring time.

The model's answer is required to be a base-unit decimal. Parsing is strict:
grouping separators, parentheses and unit suffixes are rejected as parse errors
rather than silently interpreted, because every tolerant rule for them requires
a locale assumption that is not pre-registered. Rejections are recorded in
`extraction.parse_error` and count as incorrect for the primary endpoint, while
remaining separable as a diagnostic (EVAL.md 2.5).
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Final

# Space-class characters that survive copy-paste out of an ESEF document.
_SPACE_CLASS: Final[str] = " \t\n\r\u00a0\u2007\u202f\u2009"

_STRICT_DECIMAL: Final[re.Pattern[str]] = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


class ValueParseError(ValueError):
    """The model's value string is not a bare base-unit decimal."""


def parse_model_value(text: str) -> float:
    """Parse a model-supplied value. Space-class characters are stripped; all
    other formatting is a parse error.

    Parentheses are rejected rather than negated. PLAN.md 3.4 forbids inferring
    sign from display parentheses, and a parenthesised model answer is
    ambiguous between "the document showed (1 234)" and "the value is -1234".
    """
    stripped = text.translate({ord(c): None for c in _SPACE_CLASS})
    if not stripped:
        msg = "empty value"
        raise ValueParseError(msg)
    if not _STRICT_DECIMAL.match(stripped):
        msg = f"not a bare base-unit decimal: {text!r}"
        raise ValueParseError(msg)
    return float(stripped)


def apply_scale_sign(value: float, scale: int | None, sign: str | None) -> float:
    """Inline XBRL transform: multiply by 10**scale, then negate if sign is '-'.

    Order matters and is fixed by PLAN.md 3.4: sign is applied after scale.
    """
    scaled = value * (10.0 ** (0 if scale is None else scale))
    return -scaled if sign == "-" else scaled


def tolerance(decimals: int | None) -> float:
    """Half a unit in the last reported place. None (infinite precision) is exact."""
    if decimals is None:
        return 0.0
    return 0.5 * 10.0 ** (-decimals)


def decimal_tolerance(decimals: int | None) -> Decimal:
    """`tolerance` in base 10. 0.5 * 10**(-decimals) has no exact binary form for
    decimals >= 1, so the float rule decides boundary cases by representation
    error; and at decimals=None it calls two distinct decimal strings equal when
    they round to the same double."""
    if decimals is None:
        return Decimal(0)
    return Decimal(5) * Decimal(10) ** (-decimals - 1)


def values_match(model_value: float, gold_value: float, decimals: int | None) -> bool:
    """|v_model - v_gold| <= 0.5 * 10**(-decimals)."""
    return abs(model_value - gold_value) <= tolerance(decimals)


def unit_local_name(unit: str) -> str:
    """'iso4217:EUR' -> 'EUR'. Bare 'EUR' passes through."""
    return unit.rsplit(":", 1)[-1].strip().upper()


def units_match(model_unit: str | None, gold_unit: str | None) -> bool:
    """Currency codes must agree. A missing model unit is a mismatch."""
    if model_unit is None or gold_unit is None:
        return False
    return unit_local_name(model_unit) == unit_local_name(gold_unit)


def value_correct(
    model_value: str | None,
    model_unit: str | None,
    gold_value: str,
    gold_unit: str | None,
    decimals: int | None,
) -> tuple[bool, str | None]:
    """Binary value correctness for one (issuer, field, model) cell.

    Returns (correct, parse_error). An abstention (model_value is None) is
    (False, None); a malformed value is (False, reason).
    """
    if model_value is None:
        return False, None
    try:
        parse_model_value(model_value)  # validates only; the comparison is base 10
    except ValueParseError as exc:
        return False, str(exc)
    if not units_match(model_unit, gold_unit):
        return False, None
    stripped = model_value.translate({ord(c): None for c in _SPACE_CLASS})
    return (
        abs(Decimal(stripped) - Decimal(gold_value)) <= decimal_tolerance(decimals),
        None,
    )