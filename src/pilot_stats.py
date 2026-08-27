"""Pilot estimates: p_d (discordance rate) and rho (ICC of the discordance
indicator, clustered by issuer). EVAL.md 6.1.

rho is estimated by the one-way random-effects ANOVA estimator applied to the
binary discordance indicator, with the unbalanced-cluster correction m0. For a
0/1 outcome this is the standard analysis-of-variance ICC; it is not restricted
to [0, 1] in finite samples, and a negative value is reported raw and clamped
only where it feeds DEFF (src.power.clamp_rho).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


class DegenerateClusteringError(ValueError):
    """Fewer than two clusters, or zero total variance, so the ICC is undefined."""


@dataclass(frozen=True)
class PilotEstimates:
    p_d_hat: float
    rho_hat: float
    n_cells: int
    n_clusters: int
    mean_cluster_size: float


def discordance(
    a_correct: Sequence[bool], b_correct: Sequence[bool]
) -> NDArray[np.float64]:
    """d_i = 1 iff exactly one of the two models is correct on that cell."""
    a = np.asarray(a_correct, dtype=bool)
    b = np.asarray(b_correct, dtype=bool)
    if a.shape != b.shape:
        msg = f"shape mismatch: {a.shape} vs {b.shape}"
        raise ValueError(msg)
    out: NDArray[np.float64] = (a != b).astype(np.float64)
    return out


def p_d_hat(disc: NDArray[np.float64]) -> float:
    if disc.size == 0:
        msg = "no cells"
        raise DegenerateClusteringError(msg)
    return float(disc.mean())


def icc_oneway(values: NDArray[np.float64], clusters: Sequence[str]) -> float:
    """One-way ANOVA ICC with the unbalanced m0 correction.

        m0  = (N - sum(n_i^2)/N) / (k - 1)
        rho = (MSB - MSW) / (MSB + (m0 - 1) * MSW)

    Returns 1.0 exactly when within-cluster variance is zero and between-cluster
    variance is not.
    """
    y = np.asarray(values, dtype=np.float64)
    labels = np.asarray(clusters, dtype=object)
    if y.shape[0] != labels.shape[0]:
        msg = f"shape mismatch: {y.shape[0]} values vs {labels.shape[0]} cluster ids"
        raise ValueError(msg)
    uniq, inverse, counts = np.unique(labels, return_inverse=True, return_counts=True)
    k = int(uniq.size)
    n_total = int(y.size)
    if k < 2 or n_total <= k:
        msg = f"need >= 2 clusters and > k observations, got k={k}, N={n_total}"
        raise DegenerateClusteringError(msg)

    group_sums = np.bincount(inverse, weights=y, minlength=k)
    group_means = group_sums / counts
    grand_mean = float(y.mean())

    ss_between = float(np.sum(counts * (group_means - grand_mean) ** 2))
    ss_within = float(np.sum((y - group_means[inverse]) ** 2))
    ms_between = ss_between / (k - 1)
    ms_within = ss_within / (n_total - k)

    m0 = (n_total - float(np.sum(counts.astype(np.float64) ** 2)) / n_total) / (k - 1)
    denominator = ms_between + (m0 - 1.0) * ms_within
    if denominator == 0.0:
        msg = "zero total variance in the discordance indicator; rho undefined"
        raise DegenerateClusteringError(msg)
    return (ms_between - ms_within) / denominator


def estimate(
    a_correct: Sequence[bool], b_correct: Sequence[bool], clusters: Sequence[str]
) -> PilotEstimates:
    disc = discordance(a_correct, b_correct)
    uniq = set(clusters)
    return PilotEstimates(
        p_d_hat=p_d_hat(disc),
        rho_hat=icc_oneway(disc, clusters),
        n_cells=int(disc.size),
        n_clusters=len(uniq),
        mean_cluster_size=float(disc.size) / len(uniq),
    )