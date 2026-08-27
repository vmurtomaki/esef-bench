"""Value correctness only, as a binary matrix over (issuer, field, model).

Evidence correctness is defined in EVAL.md 2.4 but is not required to estimate
p_d, and scoring it needs the nid map joined per cell; it is not implemented
here (PLAN.md dependency [3]).

Gold comes from corpus.sqlite.fact_pilot, which holds exactly the cells
classified STANDARD_TAG. Cells that are EXCLUDED or NOT_STANDARD_TAG have no
gold value and are not scored at all -- they are absent from the matrix, not
scored zero. That is what makes the realised mean cluster size 5.6 rather than
6 on the pilot (112 gold cells / 20 issuers, reports/G1.md).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from src.normalise import value_correct

CORPUS_DB: Final[Path] = Path("data/corpus.sqlite")
RESPONSES_DB: Final[Path] = Path("data/responses.sqlite")


@dataclass(frozen=True)
class Score:
    model: str
    lei: str
    field: str
    correct: bool
    is_abstention: bool
    parse_error: str | None


@dataclass(frozen=True)
class Gold:
    value: str
    unit: str | None
    decimals: int | None


def load_gold(conn: sqlite3.Connection) -> dict[tuple[str, str], Gold]:
    rows = conn.execute("SELECT lei, field, value, unit, decimals FROM fact_pilot").fetchall()
    return {
        (str(r["lei"]), str(r["field"])): Gold(
            value=str(r["value"]),
            unit=None if r["unit"] is None else str(r["unit"]),
            decimals=None if r["decimals"] is None else int(r["decimals"]),
        )
        for r in rows
    }


def score_extractions(
    conn: sqlite3.Connection, gold: Mapping[tuple[str, str], Gold]
) -> list[Score]:
    """Score every extraction row that has a gold counterpart."""
    rows = conn.execute(
        "SELECT model, lei, field, value, unit, is_abstention, parse_error "
        "FROM extraction ORDER BY model, lei, field"
    ).fetchall()
    scores: list[Score] = []
    for row in rows:
        key = (str(row["lei"]), str(row["field"]))
        if key not in gold:
            continue
        g = gold[key]
        abstained = bool(row["is_abstention"])
        raw_value = None if abstained or row["value"] is None else str(row["value"])
        correct, parse_error = value_correct(
            raw_value,
            None if row["unit"] is None else str(row["unit"]),
            g.value,
            g.unit,
            g.decimals,
        )
        scores.append(
            Score(
                model=str(row["model"]),
                lei=key[0],
                field=key[1],
                correct=correct,
                is_abstention=abstained,
                parse_error=parse_error
                if row["parse_error"] is None
                else str(row["parse_error"]),
            )
        )
    return scores


def score_matrix(
    corpus_path: Path = CORPUS_DB, responses_path: Path = RESPONSES_DB
) -> list[Score]:
    corpus = sqlite3.connect(corpus_path)
    corpus.row_factory = sqlite3.Row
    responses = sqlite3.connect(responses_path)
    responses.row_factory = sqlite3.Row
    try:
        gold = load_gold(corpus)
        return score_extractions(responses, gold)
    finally:
        corpus.close()
        responses.close()