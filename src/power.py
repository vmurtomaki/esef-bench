"""Sample size for the paired-binary non-inferiority design (EVAL.md 6.2).

Formula: Connor/Lachin normal approximation for the paired-sample design,

    n = [z_{1-a/2} * sqrt(p_d) + z_{power} * sqrt(p_d - d^2)]^2 / d^2

where p_d = P(discordant pair) and d = target detectable difference in the
marginal proportions. [unverified: Connor, R. J. (1987) Biometrics 43(1)
207-211 -- the source was not supplied; only the expression as rendered in
PLAN.md 2.5 is implemented here.]

Rounding, chosen to reproduce the PLAN.md 2.5 table exactly:
  pairs   -> ceil
  issuers -> floor(x + 0.5)
Using ceil for issuers instead changes at most one cell of that table by one
issuer (521 pairs, rho=0.1: 130 -> 131) and is otherwise identical.
"""

from __future__ import annotations

import math
from typing import Final

from scipy.stats import norm

ALPHA: Final[float] = 0.05
POWER: Final[float] = 0.80
FIELDS_PER_ISSUER: Final[int] = 6


class InfeasibleParametersError(ValueError):
    """The (p_d, delta) pair cannot arise from any 2x2 paired table."""


def _z(p: float) -> float:
    return float(norm.ppf(p))


def pairs_required(
    p_d: float,
    delta: float,
    alpha: float = ALPHA,
    power: float = POWER,
) -> int:
    """Discordant-pair sample size, in pairs (here: issuer x field cells).

    Raises InfeasibleParametersError when delta > p_d. In a paired 2x2 table
    delta = p01 - p10 and p_d = p01 + p10, so |delta| <= p_d identically. The
    published formula still returns a finite number for delta > p_d because
    only delta^2 enters under the radical, so the guard is not redundant.
    """
    if not 0.0 < p_d <= 1.0:
        msg = f"p_d must be in (0, 1], got {p_d}"
        raise ValueError(msg)
    if delta <= 0.0:
        msg = f"delta must be positive, got {delta}"
        raise ValueError(msg)
    if delta > p_d:
        msg = (
            f"delta={delta} exceeds p_d={p_d}; |p01 - p10| <= p01 + p10 makes "
            "this difference unattainable at the observed discordance rate"
        )
        raise InfeasibleParametersError(msg)
    z_alpha = _z(1.0 - alpha / 2.0)
    z_beta = _z(power)
    numerator = (z_alpha * math.sqrt(p_d) + z_beta * math.sqrt(p_d - delta**2)) ** 2
    return math.ceil(numerator / delta**2)


def design_effect(rho: float, m: float = float(FIELDS_PER_ISSUER)) -> float:
    """DEFF = 1 + (m - 1) * rho for m observations per cluster."""
    if m <= 0.0:
        msg = f"m must be positive, got {m}"
        raise ValueError(msg)
    return 1.0 + (m - 1.0) * rho


def issuers_required(
    p_d: float,
    delta: float,
    rho: float,
    m: float = float(FIELDS_PER_ISSUER),
    alpha: float = ALPHA,
    power: float = POWER,
) -> int:
    """Clusters (issuers) needed: n * DEFF / m.

    `m` is both the cluster size entering DEFF and the divisor converting pairs
    to issuers. Passing the *realised mean scorable cells per issuer* rather
    than the nominal 6 is the correct call when exclusions leave fewer than six
    scorable cells for some issuers; the nominal 6 is the default only because
    the PLAN.md 2.5 table was computed that way.
    """
    n = pairs_required(p_d, delta, alpha=alpha, power=power)
    return math.floor(n * design_effect(rho, m) / m + 0.5)


def clamp_rho(rho_hat: float) -> float:
    """Floor rho at 0 before it enters DEFF.

    A negative ANOVA ICC estimate is a sampling artifact, not evidence of
    negative intra-issuer correlation. Feeding it through gives DEFF < 1, which
    would shrink the required corpus below the i.i.d. requirement. The raw
    estimate is reported; only the power input is clamped.
    """
    return max(0.0, rho_hat)