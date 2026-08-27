from __future__ import annotations

import numpy as np
import pytest

from src.pilot_stats import DegenerateClusteringError, discordance, estimate, icc_oneway


def _cluster_ids(k: int, m: int) -> list[str]:
    return [f"LEI{i:04d}" for i in range(k) for _ in range(m)]


def test_icc_binary_perfectly_clustered_is_one() -> None:
    """All six cells identical within issuer, varying across issuers."""
    k, m = 40, 6
    rng = np.random.default_rng(0)
    per_cluster = rng.integers(0, 2, size=k).astype(np.float64)
    values = np.repeat(per_cluster, m)
    assert icc_oneway(values, _cluster_ids(k, m)) == pytest.approx(1.0)


def test_icc_binary_independent_is_near_zero() -> None:
    """Falsifier: if this returns something far from 0, the estimator is
    picking up cluster structure that the generator did not put in."""
    k, m = 400, 6
    rng = np.random.default_rng(1)
    values = rng.integers(0, 2, size=k * m).astype(np.float64)
    rho = icc_oneway(values, _cluster_ids(k, m))
    assert abs(rho) < 0.05


def test_icc_binary_recovers_intermediate_clustering() -> None:
    """Mixture: with probability 0.5 a cell copies its issuer's value, else it
    is an independent coin flip. Monotone in the mixing weight is the property
    under test, not an exact target value."""
    k, m = 600, 6
    rng = np.random.default_rng(2)

    def sample(weight: float) -> float:
        base = rng.integers(0, 2, size=k)
        noise = rng.integers(0, 2, size=k * m)
        copy = rng.random(size=k * m) < weight
        values = np.where(copy, np.repeat(base, m), noise).astype(np.float64)
        return icc_oneway(values, _cluster_ids(k, m))

    low, mid, high = sample(0.2), sample(0.5), sample(0.8)
    assert low < mid < high
    assert 0.0 < low < 1.0
    assert 0.0 < high < 1.0


def test_icc_unbalanced_clusters() -> None:
    """Exclusions leave some issuers with fewer than six scorable cells."""
    labels = ["A"] * 6 + ["B"] * 4 + ["C"] * 5 + ["D"] * 6
    values = np.array([1.0] * 6 + [0.0] * 4 + [1.0] * 5 + [0.0] * 6)
    assert icc_oneway(values, labels) == pytest.approx(1.0)


def test_icc_zero_variance_raises() -> None:
    labels = _cluster_ids(10, 6)
    with pytest.raises(DegenerateClusteringError):
        icc_oneway(np.zeros(60), labels)


def test_discordance_indicator() -> None:
    a = [True, True, False, False]
    b = [True, False, True, False]
    assert list(discordance(a, b)) == [0.0, 1.0, 1.0, 0.0]


def test_estimate_reports_realised_cluster_size() -> None:
    labels = ["A"] * 6 + ["B"] * 4 + ["C"] * 5 + ["D"] * 6
    a = [True] * 21
    b = [False] * 6 + [True] * 4 + [False] * 5 + [True] * 6
    out = estimate(a, b, labels)
    assert out.n_cells == 21
    assert out.n_clusters == 4
    assert out.mean_cluster_size == pytest.approx(5.25)
    assert out.p_d_hat == pytest.approx(11 / 21)