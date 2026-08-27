from __future__ import annotations

import pytest

from src.power import (
    InfeasibleParametersError,
    clamp_rho,
    design_effect,
    issuers_required,
    pairs_required,
)

# PLAN.md 2.5, verbatim. (delta, p_d) -> (n_pairs, issuers at rho=0.1/0.2/0.3).
# The (0.05, 0.06) pair count is recorded as 187 in the source table; the formula
# gives 185.9977 -> 186. See EVAL.md 10, amendment dated 2026-08-27.
PUBLISHED: dict[tuple[float, float], tuple[int, tuple[int, int, int]]] = {
    (0.03, 0.06): (521, (130, 174, 217)),
    (0.03, 0.10): (870, (218, 290, 363)),
    (0.03, 0.15): (1306, (327, 435, 544)),
    (0.05, 0.06): (186, (47, 62, 78)),
    (0.05, 0.10): (312, (78, 104, 130)),
    (0.05, 0.15): (469, (117, 156, 195)),
}


@pytest.mark.parametrize(("key", "expected"), sorted(PUBLISHED.items()))
def test_power_reproduces_published_table(
    key: tuple[float, float], expected: tuple[int, tuple[int, int, int]]
) -> None:
    delta, p_d = key
    n_expected, issuers_expected = expected
    assert pairs_required(p_d, delta) == n_expected
    for rho, want in zip((0.1, 0.2, 0.3), issuers_expected, strict=True):
        assert issuers_required(p_d, delta, rho) == want


def test_published_table_cell_that_does_not_reproduce() -> None:
    """Documents the single off-by-one against the source table.

    Falsifier: if a copy of Connor (1987) shows a continuity correction or a
    different rounding that yields 187 here, this test and PUBLISHED are wrong,
    not the table.
    """
    assert pairs_required(0.06, 0.05) == 186
    # All three derived issuer counts are unaffected by the one-pair difference.
    for rho, want in zip((0.1, 0.2, 0.3), (47, 62, 78), strict=True):
        assert issuers_required(0.06, 0.05, rho) == want


def test_design_effect() -> None:
    assert design_effect(0.0, 6.0) == 1.0
    assert design_effect(0.2, 6.0) == pytest.approx(2.0)
    assert design_effect(0.2, 5.6) == pytest.approx(1.92)


def test_delta_cannot_exceed_p_d() -> None:
    with pytest.raises(InfeasibleParametersError):
        pairs_required(0.02, 0.03)


def test_negative_rho_is_clamped_before_deff() -> None:
    assert clamp_rho(-0.04) == 0.0
    assert clamp_rho(0.17) == 0.17
    assert design_effect(clamp_rho(-0.04)) == 1.0


def test_smaller_delta_needs_more_pairs() -> None:
    assert pairs_required(0.10, 0.03) > pairs_required(0.10, 0.05)


def test_more_clustering_needs_more_issuers() -> None:
    lo = issuers_required(0.10, 0.03, 0.1)
    hi = issuers_required(0.10, 0.03, 0.3)
    assert hi > lo