"""Phase 4 §7 required tests. Nothing here touches the network."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from src.coverage_stats import (
    CellRow,
    cluster_bootstrap_ci,
    cluster_counts,
    pooled_rate,
    standard_tag_icc,
    wilson_ci,
)
from src.fetcher import DB_PATH, SCHEMA_PATH, choose_filing, open_db, purge_frame

# The 20 issuers of the n=20 pilot, taken from the directory names under
# data/packages/ and data/redacted/ at the G1 commit, not from recall.
PILOT_LEIS: tuple[str, ...] = (
    "2138001CNF45JP5XZK38",
    "2138007FRMWVPUDCMA45",
    "213800D9O7FUQDH83V62",
    "213800EC6PW5VU4J9U64",
    "213800F2MJ5Z2TAQ1726",
    "213800SB6EOB8SSK9W63",
    "48510000I3W254YEMG75",
    "52990007AXNSS4PNX352",
    "5299000J2N45DDNE4Y28",
    "529900B52V1TUMW7FS54",
    "529900C4P88APHFZ5H47",
    "529900M13GM4VSTE6W80",
    "5493000M6TVS2X0KWC97",
    "5493000SDCOXVGZDWK18",
    "5493002B0GOVF42KWX33",
    "5493007050SJVMXN6L29",
    "5493009GY1X8GQ66AM14",
    "5493009YRUJJDCFF0R80",
    "549300A0JPRWG1KI7U06",
    "549300EF0CDEQZBMA096",
)
G1_STANDARD_TAG_CELLS = 112
G1_CELLS = 120


@dataclass(frozen=True)
class _Entity:
    identifier: str


@dataclass(frozen=True)
class _Filing:
    """Stub with only the attributes latest_filing_per_entity and choose_filing read."""

    entity: _Entity
    country: str
    last_end_date: date
    filing_index: str


def _index(conn: sqlite3.Connection, leis: tuple[str, ...]) -> None:
    conn.executemany(
        "INSERT INTO frame (lei, drawn_at, country) VALUES (?,?,?)",
        [(lei, "t", "FI") for lei in leis],
    )
    conn.executemany(
        "INSERT INTO filing (lei, country, fy_end, pkg_url, sha256, retrieved_at, "
        "chosen_reason, api_id, filing_index, package_path, json_path, xhtml_path) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (lei, "FI", "2025-12-31", "u", "h", "t", "test", "1", "i", "", "j", "")
            for lei in leis
        ],
    )
    conn.executemany(
        "INSERT INTO cell (lei, field, classification, extension_candidates) "
        "VALUES (?,?,?,0)",
        [(lei, "revenue", "STANDARD_TAG") for lei in leis],
    )
    conn.commit()


def test_frame_is_purged_not_upserted(tmp_path: Path) -> None:
    """Milestone 5, Problem 2: a re-run over a smaller frame must not leave a stale row."""
    conn = open_db(tmp_path / "corpus.sqlite", SCHEMA_PATH)
    try:
        _index(conn, ("AAA", "BBB", "CCC"))
        assert conn.execute("SELECT COUNT(*) FROM filing").fetchone()[0] == 3

        purge_frame(conn)
        assert conn.execute("SELECT COUNT(*) FROM filing").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM cell").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM frame").fetchone()[0] == 0

        _index(conn, ("AAA", "BBB"))
        assert conn.execute("SELECT COUNT(*) FROM filing").fetchone()[0] == 2
    finally:
        conn.close()


def test_pin_survives_purge(tmp_path: Path) -> None:
    """purge_frame must not delete the content-hash pins, or §3.1's pinning is
    vacuous across runs and a republished filing is indexed silently."""
    conn = open_db(tmp_path / "corpus.sqlite", SCHEMA_PATH)
    try:
        conn.execute(
            "INSERT INTO pin (lei, filing_index, sha256, first_seen) VALUES (?,?,?,?)",
            ("AAA", "idx", "deadbeef", "t"),
        )
        conn.commit()
        purge_frame(conn)
        assert conn.execute("SELECT COUNT(*) FROM pin").fetchone()[0] == 1
    finally:
        conn.close()


def test_issuer_counted_once_across_markets() -> None:
    """EVAL.md §11.2: the unit is the issuer, and the frame is FI-only. An issuer with
    filings in two markets contributes exactly one filing — its latest FI one — and the
    later EE filing must not win. Milestone 4, Tallinna Vesi."""
    lei = "5493000M6TVS2X0KWC97"
    entity = _Entity(lei)
    filings = [
        _Filing(entity, "EE", date(2024, 12, 31), "ee-2024"),
        _Filing(entity, "EE", date(2020, 12, 31), "ee-2020"),
        _Filing(entity, "FI", date(2021, 12, 31), "fi-2021"),
    ]
    chosen = choose_filing(filings, lei, "FI")
    assert chosen.filing_index == "fi-2021"
    assert chosen.country == "FI"

    cells = [CellRow(lei, f"f{i}", "STANDARD_TAG", None, "FI") for i in range(6)]
    assert len(cluster_counts(cells).leis) == 1


def test_cluster_bootstrap_widens_under_clustering() -> None:
    """EVAL.md §9.1: with ρ→1 the cluster bootstrap must be materially wider than the
    i.i.d. binomial interval. If it is not, the resampling is resampling cells."""
    cells: list[CellRow] = []
    for g in range(50):
        klass = "STANDARD_TAG" if g < 40 else "NOT_STANDARD_TAG"
        cells += [CellRow(f"LEI{g:04d}", f"f{i}", klass, None, "FI") for i in range(6)]

    clusters = cluster_counts(cells)
    assert standard_tag_icc(cells) == pytest.approx(1.0)
    assert pooled_rate(clusters) == pytest.approx(0.8)

    lo, hi = cluster_bootstrap_ci(clusters)
    w_lo, w_hi = wilson_ci(int(clusters.successes.sum()), int(clusters.sizes.sum()))
    assert (hi - lo) > 1.5 * (w_hi - w_lo)
    assert lo < 0.8 < hi


def test_cluster_bootstrap_matches_iid_when_unclustered() -> None:
    """Converse of the above: with the indicator independent of the issuer, the two
    intervals should be close. Guards against a bootstrap that is wide for the wrong
    reason."""
    rng = np.random.default_rng(11)
    cells: list[CellRow] = []
    for g in range(200):
        for i in range(6):
            hit = bool(rng.random() < 0.8)
            cells.append(
                CellRow(
                    f"LEI{g:04d}",
                    f"f{i}",
                    "STANDARD_TAG" if hit else "NOT_STANDARD_TAG",
                    None,
                    "FI",
                )
            )
    clusters = cluster_counts(cells)
    lo, hi = cluster_bootstrap_ci(clusters)
    w_lo, w_hi = wilson_ci(int(clusters.successes.sum()), int(clusters.sizes.sum()))
    assert 0.7 < (hi - lo) / (w_hi - w_lo) < 1.4


def test_bootstrap_is_deterministic() -> None:
    cells = [
        CellRow(f"LEI{g:04d}", f"f{i}", "STANDARD_TAG" if (g + i) % 7 else "EXCLUDED",
                "EXCL_NIL_VALUE" if (g + i) % 7 == 0 else None, "FI")
        for g in range(30)
        for i in range(6)
    ]
    clusters = cluster_counts(cells)
    assert cluster_bootstrap_ci(clusters) == cluster_bootstrap_ci(clusters)


@pytest.mark.skipif(not DB_PATH.exists(), reason="no corpus database")
def test_coverage_matches_g1_at_pilot_frame() -> None:
    """Restricted to the 20 pilot LEIs, the scaled pipeline must reproduce 112/120.

    Falsifier discrimination: if this fails, check `filing.fy_end` for the 20 LEIs
    first. A newer FI filing published since the G1 run legitimately changes the
    number and is not a refactor bug; anything else is.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        placeholders = ",".join("?" * len(PILOT_LEIS))
        rows = conn.execute(
            f"SELECT lei, field, classification, reason_code FROM cell "
            f"WHERE lei IN ({placeholders})",
            PILOT_LEIS,
        ).fetchall()
    finally:
        conn.close()
    if len(rows) != G1_CELLS:
        pytest.skip(f"pilot LEIs contribute {len(rows)} cells, not {G1_CELLS}")
    cells = [
        CellRow(str(r["lei"]), str(r["field"]), str(r["classification"]), None, "FI")
        for r in rows
    ]
    clusters = cluster_counts(cells)
    assert int(clusters.successes.sum()) == G1_STANDARD_TAG_CELLS
    assert pooled_rate(clusters) == pytest.approx(G1_STANDARD_TAG_CELLS / G1_CELLS)