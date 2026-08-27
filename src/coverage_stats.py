"""Arm A: pooled standard-tag coverage over the drawn frame, with a cluster
bootstrap interval over issuers. Reads data/corpus.sqlite only; makes no network
call and no model call.

EVAL.md 11 is the analysis plan and is frozen before this module is first run.
Nothing here reads back a report it wrote (Milestone 10).

    uv run python -m src.coverage_stats <eval-sha>
"""

from __future__ import annotations

import sqlite3
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

import numpy as np
from numpy.typing import NDArray
from scipy.stats import norm

from src.fetcher import EXPECTED_FRAME_SIZE
from src.pilot_coverage import FIELDS, REASON_CODES
from src.pilot_stats import DegenerateClusteringError, icc_oneway

DB_PATH: Final[Path] = Path("data/corpus.sqlite")
COVERAGE_PATH: Final[Path] = Path("reports/COVERAGE.md")
G5_PATH: Final[Path] = Path("reports/G5.md")
G6_PATH: Final[Path] = Path("reports/G6.md")

# EVAL.md 11.5. Frozen before the first scaled run.
BOOTSTRAP_B: Final[int] = 10_000
BOOTSTRAP_SEED: Final[int] = 20260827
CI_ALPHA: Final[float] = 0.05

# EVAL.md 11.3 / 11.8.
MAX_FETCH_FAILURE_RATE: Final[float] = 0.10
MAX_EXCLUSION_RATE: Final[float] = 0.25


@dataclass(frozen=True)
class CellRow:
    lei: str
    field: str
    classification: str
    reason_code: str | None
    country: str


@dataclass(frozen=True)
class Clusters:
    """One entry per issuer: cells classified STANDARD_TAG, and cells total."""

    leis: tuple[str, ...]
    successes: NDArray[np.int64]
    sizes: NDArray[np.int64]


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class Failure:
    lei: str
    stage: str
    exception_type: str
    detail: str | None


def load_cells(conn: sqlite3.Connection) -> list[CellRow]:
    rows = conn.execute(
        "SELECT c.lei AS lei, c.field AS field, c.classification AS classification, "
        "c.reason_code AS reason_code, f.country AS country "
        "FROM cell c JOIN filing f ON f.lei = c.lei ORDER BY c.lei, c.field"
    ).fetchall()
    return [
        CellRow(
            lei=str(r["lei"]),
            field=str(r["field"]),
            classification=str(r["classification"]),
            reason_code=None if r["reason_code"] is None else str(r["reason_code"]),
            country=str(r["country"]),
        )
        for r in rows
    ]


def load_failures(conn: sqlite3.Connection) -> list[Failure]:
    rows = conn.execute(
        "SELECT lei, stage, exception_type, detail FROM fetch_failure ORDER BY lei"
    ).fetchall()
    return [
        Failure(
            lei=str(r["lei"]),
            stage=str(r["stage"]),
            exception_type=str(r["exception_type"]),
            detail=None if r["detail"] is None else str(r["detail"]),
        )
        for r in rows
    ]


def scalar(conn: sqlite3.Connection, sql: str) -> int:
    return int(conn.execute(sql).fetchone()[0])


def cluster_counts(cells: Sequence[CellRow]) -> Clusters:
    """Collapse cells to per-issuer (successes, size). The cluster is the issuer."""
    leis = tuple(sorted({c.lei for c in cells}))
    index = {lei: i for i, lei in enumerate(leis)}
    successes = np.zeros(len(leis), dtype=np.int64)
    sizes = np.zeros(len(leis), dtype=np.int64)
    for cell in cells:
        i = index[cell.lei]
        sizes[i] += 1
        if cell.classification == "STANDARD_TAG":
            successes[i] += 1
    return Clusters(leis=leis, successes=successes, sizes=sizes)


def pooled_rate(clusters: Clusters) -> float:
    total = int(clusters.sizes.sum())
    if total == 0:
        return 0.0
    return float(clusters.successes.sum()) / float(total)


def cluster_bootstrap_ci(
    clusters: Clusters,
    *,
    b: int = BOOTSTRAP_B,
    seed: int = BOOTSTRAP_SEED,
    alpha: float = CI_ALPHA,
) -> tuple[float, float]:
    """Percentile CI from resampling issuers with replacement, each contributing
    all of its cells. Degenerate resamples are kept, not discarded (EVAL.md 11.5).
    """
    g = int(clusters.successes.size)
    if g < 2:
        msg = f"cluster bootstrap needs >= 2 issuers, got {g}"
        raise DegenerateClusteringError(msg)
    rng = np.random.default_rng(seed)
    draw = rng.integers(0, g, size=(b, g))
    numerator = clusters.successes[draw].sum(axis=1)
    denominator = clusters.sizes[draw].sum(axis=1)
    rates = numerator / denominator
    lo, hi = np.percentile(rates, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
    return float(lo), float(hi)


def wilson_ci(successes: int, n: int, alpha: float = CI_ALPHA) -> tuple[float, float]:
    """i.i.d. binomial interval. Reported nowhere; it exists so the pre-registered
    widening assertion (EVAL.md 9.1) has something to compare against."""
    if n <= 0:
        msg = "no cells"
        raise DegenerateClusteringError(msg)
    z = float(norm.ppf(1.0 - alpha / 2.0))
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = (z / (1 + z * z / n)) * float(np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)))
    return centre - half, centre + half


def standard_tag_icc(cells: Sequence[CellRow]) -> float | None:
    """rho-hat of the STANDARD_TAG indicator, clustered by issuer. None when the
    indicator has zero total variance (every cell the same class)."""
    values = np.array(
        [1.0 if c.classification == "STANDARD_TAG" else 0.0 for c in cells],
        dtype=np.float64,
    )
    labels = [c.lei for c in cells]
    try:
        return icc_oneway(values, labels)
    except DegenerateClusteringError:
        return None


def g5_checks(conn: sqlite3.Connection) -> list[Check]:
    n_frame = scalar(conn, "SELECT COUNT(*) FROM frame")
    n_filing = scalar(conn, "SELECT COUNT(*) FROM filing")
    n_fail = scalar(conn, "SELECT COUNT(*) FROM fetch_failure")
    n_cell = scalar(conn, "SELECT COUNT(*) FROM cell")
    n_distinct = scalar(conn, "SELECT COUNT(DISTINCT lei) FROM filing")
    n_fact = scalar(conn, "SELECT COUNT(*) FROM fact_pilot")
    n_std = scalar(
        conn, "SELECT COUNT(*) FROM cell WHERE classification = 'STANDARD_TAG'"
    )
    orphan_facts = scalar(
        conn,
        "SELECT COUNT(*) FROM fact_pilot f LEFT JOIN cell c "
        "ON c.lei = f.lei AND c.field = f.field "
        "WHERE c.classification IS NULL OR c.classification <> 'STANDARD_TAG'",
    )
    overlap = scalar(
        conn, "SELECT COUNT(*) FROM filing WHERE lei IN (SELECT lei FROM fetch_failure)"
    )
    unframed = scalar(
        conn, "SELECT COUNT(*) FROM filing WHERE lei NOT IN (SELECT lei FROM frame)"
    )
    return [
        Check(
            "frame drawn at the pre-registered size",
            n_frame == EXPECTED_FRAME_SIZE,
            f"frame={n_frame}, expected={EXPECTED_FRAME_SIZE}",
        ),
        Check(
            "every frame member is either indexed or recorded as a failure",
            n_filing + n_fail == n_frame and overlap == 0,
            f"filing={n_filing} + fetch_failure={n_fail} vs frame={n_frame}; "
            f"leis in both tables={overlap}",
        ),
        Check(
            "no filing outside the drawn frame",
            unframed == 0,
            f"filing rows with no frame row={unframed}",
        ),
        Check(
            "cells == filings x fields",
            n_cell == n_filing * len(FIELDS),
            f"cell={n_cell}, filing x {len(FIELDS)}={n_filing * len(FIELDS)}",
        ),
        Check(
            "no issuer indexed twice",
            n_distinct == n_filing,
            f"distinct lei={n_distinct}, filing rows={n_filing} "
            "(vacuous: filing.lei is the primary key)",
        ),
        Check(
            "fact_pilot rows match STANDARD_TAG cells one for one",
            n_fact == n_std and orphan_facts == 0,
            f"fact_pilot={n_fact}, STANDARD_TAG cells={n_std}, "
            f"fact rows without a STANDARD_TAG cell={orphan_facts}",
        ),
    ]


def g5_verdict(checks: Sequence[Check], n_frame: int, n_fail: int) -> str:
    if n_frame > 0 and n_fail > MAX_FETCH_FAILURE_RATE * n_frame:
        return "VOID"
    return "PASS" if all(c.ok for c in checks) else "FAIL"


def exclusion_rate(cells: Sequence[CellRow]) -> float:
    if not cells:
        return 0.0
    return sum(1 for c in cells if c.classification == "EXCLUDED") / len(cells)


def g6_verdict(cells: Sequence[CellRow]) -> str:
    if not cells:
        return "VOID"
    return "PASS" if exclusion_rate(cells) <= MAX_EXCLUSION_RATE else "FAIL"


def g5_report(
    checks: Sequence[Check],
    verdict: str,
    n_frame: int,
    n_filing: int,
    failures: Sequence[Failure],
    eval_sha: str,
) -> str:
    rate = len(failures) / n_frame if n_frame else 0.0
    lines = [
        "# G5 — frame integrity",
        "",
        f"EVAL.md §11 sha: {eval_sha}",
        f"Evaluated: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "",
        f"Frame drawn: {n_frame} | indexed: {n_filing} | "
        f"fetch/parse failures: {len(failures)} ({rate:.1%}, VOID above "
        f"{MAX_FETCH_FAILURE_RATE:.0%})",
        f"**{verdict}**",
        "",
        "| Assertion | Result | Detail |",
        "| --- | --- | --- |",
    ]
    lines += [
        f"| {c.name} | {'ok' if c.ok else 'FAILED'} | {c.detail} |" for c in checks
    ]
    lines += ["", "## Fetch and parse failures", ""]
    if failures:
        lines += ["| LEI | Stage | Exception | Detail |", "| --- | --- | --- | --- |"]
        lines += [
            f"| {f.lei} | {f.stage} | {f.exception_type} | {f.detail or ''} |"
            for f in failures
        ]
    else:
        lines.append("None.")
    return "\n".join(lines) + "\n"


def g6_report(cells: Sequence[CellRow], verdict: str, eval_sha: str) -> str:
    rate = exclusion_rate(cells)
    lines = [
        "# G6 — exclusion rate",
        "",
        f"EVAL.md §11 sha: {eval_sha}",
        f"Evaluated: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "",
        f"Pooled EXCLUDED rate: **{rate:.1%}** over {len(cells)} cells "
        f"(threshold {MAX_EXCLUSION_RATE:.0%})",
        f"**{verdict}**",
        "",
        "| Reason code | Cells | Rate |",
        "| --- | --- | --- |",
    ]
    for code in REASON_CODES:
        n = sum(1 for c in cells if c.reason_code == code)
        lines.append(f"| {code} | {n} | {n / len(cells):.1%} |" if cells else f"| {code} | 0 | — |")
    if verdict == "FAIL":
        lines += [
            "",
            "EVAL.md §9, second falsifier: above this threshold the estimand is defined "
            "on a subpopulation too narrow to generalise. Per the phase rule the field "
            "list is **not** narrowed to raise coverage; COVERAGE.md carries the "
            "exclusion rate in its headline.",
        ]
    return "\n".join(lines) + "\n"


def coverage_report(
    cells: Sequence[CellRow],
    clusters: Clusters,
    failures: Sequence[Failure],
    n_frame: int,
    g6: str,
    eval_sha: str,
) -> str:
    total = len(cells)
    standard = sum(1 for c in cells if c.classification == "STANDARD_TAG")
    not_standard = sum(1 for c in cells if c.classification == "NOT_STANDARD_TAG")
    excluded = sum(1 for c in cells if c.classification == "EXCLUDED")
    rate = pooled_rate(clusters)
    lo, hi = cluster_bootstrap_ci(clusters)
    rho = standard_tag_icc(cells)
    issuers = len(clusters.leis)

    headline = (
        f"**Pooled standard-tag coverage: {rate:.1%}** "
        f"(95% cluster-bootstrap CI {lo:.1%}–{hi:.1%}, {issuers} issuer clusters)"
    )
    lines = [
        "# COVERAGE — standard-tag coverage at frame scale (Arm A)",
        "",
        f"EVAL.md §11 sha: {eval_sha}",
        f"Evaluated: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "",
        f"Frame drawn: {n_frame} issuers | indexed: {issuers} | "
        f"fetch/parse failures: {len(failures)} | cells: {total}",
        "",
    ]
    if g6 == "FAIL":
        lines += [
            f"**Exclusion rate {excluded / total:.1%} exceeds the pre-registered "
            f"{MAX_EXCLUSION_RATE:.0%} ceiling (EVAL.md §9). The estimand is defined on "
            "a subpopulation too narrow to generalise, and the coverage rate below must "
            "be read subject to that.**",
            "",
            headline,
        ]
    else:
        lines.append(headline)
    lines += [
        "",
        "The rate is conditional on the filing being fetchable and parseable; "
        f"{len(failures)} of {n_frame} frame members are not in the denominator and are "
        "enumerated in `reports/G5.md`.",
        "",
        "## Headline rates",
        "",
        "| Class | Cells | Rate |",
        "| --- | --- | --- |",
        f"| STANDARD_TAG | {standard} | {standard / total:.1%} |",
        f"| NOT_STANDARD_TAG (ABSENT or EXTENSION_TAG, not separable) | {not_standard} | "
        f"{not_standard / total:.1%} |",
        f"| EXCLUDED (all reason codes) | {excluded} | {excluded / total:.1%} |",
        "",
        "## Per field",
        "",
        "| Field | STANDARD_TAG | NOT_STANDARD_TAG | EXCLUDED | Coverage |",
        "| --- | --- | --- | --- | --- |",
    ]
    for spec in FIELDS:
        subset = [c for c in cells if c.field == spec.field]
        s = sum(1 for c in subset if c.classification == "STANDARD_TAG")
        n = sum(1 for c in subset if c.classification == "NOT_STANDARD_TAG")
        e = sum(1 for c in subset if c.classification == "EXCLUDED")
        denom = len(subset) or 1
        lines.append(f"| {spec.field} | {s} | {n} | {e} | {s / denom:.1%} |")

    lines += [
        "",
        "## Per country",
        "",
        "| Country | Issuers | Cells | STANDARD_TAG | Coverage |",
        "| --- | --- | --- | --- | --- |",
    ]
    for country in sorted({c.country for c in cells}):
        subset = [c for c in cells if c.country == country]
        s = sum(1 for c in subset if c.classification == "STANDARD_TAG")
        lines.append(
            f"| {country} | {len({c.lei for c in subset})} | {len(subset)} | {s} | "
            f"{s / len(subset):.1%} |"
        )
    lines += [
        "",
        "The frame is FI-only by the 2026-08-27 scope resolution, so this table has one "
        "row by construction. It is not evidence of cross-country homogeneity.",
        "",
        "## Exclusion table",
        "",
        "| Reason code | Cells | Rate |",
        "| --- | --- | --- |",
    ]
    for code in REASON_CODES:
        n = sum(1 for c in cells if c.reason_code == code)
        lines.append(f"| {code} | {n} | {n / total:.1%} |")

    rho_text = "UNDEFINED (zero total variance in the indicator)" if rho is None else f"{rho:.4f}"
    lines += [
        "",
        "## Clustering",
        "",
        f"ρ̂ of the STANDARD_TAG indicator, one-way ANOVA ICC clustered by issuer: "
        f"**{rho_text}** (reported raw, never clamped; the clamp in `src.power` exists "
        "only to protect DEFF, which Arm A does not use).",
        "",
        f"Cluster bootstrap: B={BOOTSTRAP_B:,}, seed={BOOTSTRAP_SEED}, issuers resampled "
        f"with replacement, percentile interval at α={CI_ALPHA}. Mean cells per issuer: "
        f"{float(clusters.sizes.mean()):.2f}.",
        "",
        "ρ̂ near 1 means coverage is an issuer-level property rather than a field-level "
        "one. It does not invalidate the rate; it means the effective sample size is "
        "closer to the issuer count than the cell count, which is what the interval "
        "above already reflects.",
        "",
        "## Failed issuers",
        "",
        f"{len(failures)} of {n_frame} frame members failed to fetch or parse. "
        "Enumerated by LEI with exception type in `reports/G5.md`.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str]) -> int:
    eval_sha = argv[1] if len(argv) > 1 else "UNKNOWN"
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        checks = g5_checks(conn)
        n_frame = scalar(conn, "SELECT COUNT(*) FROM frame")
        n_filing = scalar(conn, "SELECT COUNT(*) FROM filing")
        failures = load_failures(conn)
        verdict5 = g5_verdict(checks, n_frame, len(failures))
        cells = load_cells(conn)
    finally:
        conn.close()

    G5_PATH.parent.mkdir(parents=True, exist_ok=True)
    G5_PATH.write_text(
        g5_report(checks, verdict5, n_frame, n_filing, failures, eval_sha),
        encoding="utf-8",
    )
    if verdict5 != "PASS":
        sys.stderr.write(
            f"G5 {verdict5}; no coverage number computed. See {G5_PATH}.\n"
        )
        return 1 if verdict5 == "FAIL" else 2

    verdict6 = g6_verdict(cells)
    G6_PATH.write_text(g6_report(cells, verdict6, eval_sha), encoding="utf-8")
    clusters = cluster_counts(cells)
    COVERAGE_PATH.write_text(
        coverage_report(cells, clusters, failures, n_frame, verdict6, eval_sha),
        encoding="utf-8",
    )
    sys.stdout.write(
        f"G5 {verdict5} | G6 {verdict6} | wrote {COVERAGE_PATH}, {G5_PATH}, {G6_PATH}\n"
    )
    return 0 if verdict6 == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))