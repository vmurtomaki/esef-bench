from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from src.pilot_coverage import (
    FIELDS,
    classify_field,
    is_accepted_duration,
    parse_facts,
    write_cells,
)

LEI = "743700RSFZUIQYABYT14"
FY_END = date(2023, 12, 31)
NS = {
    "ifrs-full": "https://xbrl.ifrs.org/taxonomy/2023-03-23/ifrs-full",
    "lei": "http://standards.iso.org/iso/17442",
    "iso4217": "http://www.xbrl.org/2003/iso4217",
    "eg": "http://example.com/issuer-extension",
}
DURATION_2023 = "2023-01-01T00:00:00/2024-01-01T00:00:00"
INSTANT_2023 = "2024-01-01T00:00:00"

SPEC = {spec.field: spec for spec in FIELDS}


def report(facts: dict[str, Any]) -> dict[str, Any]:
    return {
        "documentInfo": {"documentType": "https://xbrl.org/2021/xbrl-json", "namespaces": NS},
        "facts": facts,
    }


def fact(
    concept: str,
    period: str,
    value: str,
    *,
    decimals: int | None = -3,
    unit: str | None = "iso4217:EUR",
    extra_dims: dict[str, str] | None = None,
) -> dict[str, Any]:
    dims: dict[str, str] = {"concept": concept, "entity": f"lei:{LEI}", "period": period}
    if unit is not None:
        dims["unit"] = unit
    if extra_dims:
        dims.update(extra_dims)
    out: dict[str, Any] = {"value": value, "dimensions": dims}
    if decimals is not None:
        out["decimals"] = decimals
    return out


def duration_for_days(days: int) -> str:
    from datetime import datetime, timedelta

    end = datetime(2024, 1, 1)
    return f"{(end - timedelta(days=days)).isoformat()}/{end.isoformat()}"


def test_context_selection_rejects_dimensioned_fact() -> None:
    facts = parse_facts(
        report(
            {
                "f1": fact(
                    "ifrs-full:ProfitLoss",
                    DURATION_2023,
                    "1000000",
                    extra_dims={
                        "ifrs-full:ContinuingAndDiscontinuedOperationsAxis": (
                            "ifrs-full:ContinuingOperationsMember"
                        )
                    },
                )
            }
        )
    )
    cell = classify_field(LEI, SPEC["profit_loss"], facts, FY_END)
    assert cell.classification == "EXCLUDED"
    assert cell.reason_code == "EXCL_DIMENSIONED"


def test_undimensioned_sibling_still_wins() -> None:
    facts = parse_facts(
        report(
            {
                "f1": fact(
                    "ifrs-full:ProfitLoss",
                    DURATION_2023,
                    "900000",
                    extra_dims={
                        "ifrs-full:ContinuingAndDiscontinuedOperationsAxis": (
                            "ifrs-full:ContinuingOperationsMember"
                        )
                    },
                ),
                "f2": fact("ifrs-full:ProfitLoss", DURATION_2023, "1000000"),
            }
        )
    )
    cell = classify_field(LEI, SPEC["profit_loss"], facts, FY_END)
    assert cell.classification == "STANDARD_TAG"
    assert cell.fact is not None
    assert cell.fact.value == "1000000"


@pytest.mark.parametrize("days", [355, 365, 375])
def test_period_window_accepts(days: int) -> None:
    assert is_accepted_duration(days)
    facts = parse_facts(
        report({"f1": fact("ifrs-full:Revenue", duration_for_days(days), "5000000")})
    )
    assert classify_field(LEI, SPEC["revenue"], facts, FY_END).classification == "STANDARD_TAG"


@pytest.mark.parametrize("days", [354, 376])
def test_period_window_rejects(days: int) -> None:
    assert not is_accepted_duration(days)
    facts = parse_facts(
        report({"f1": fact("ifrs-full:Revenue", duration_for_days(days), "5000000")})
    )
    cell = classify_field(LEI, SPEC["revenue"], facts, FY_END)
    assert cell.classification == "EXCLUDED"
    assert cell.reason_code == "EXCL_PERIOD_WINDOW"


def test_revenue_no_substitution() -> None:
    facts = parse_facts(
        report(
            {
                "f1": fact(
                    "ifrs-full:RevenueFromContractsWithCustomers", DURATION_2023, "5000000"
                )
            }
        )
    )
    cell = classify_field(LEI, SPEC["revenue"], facts, FY_END)
    assert cell.classification == "EXCLUDED"
    assert cell.reason_code == "EXCL_REVENUE_SUBSTITUTE_ONLY"
    assert cell.fact is None


def test_duplicate_decimals_highest_precision_wins() -> None:
    facts = parse_facts(
        report(
            {
                "f1": fact("ifrs-full:Assets", INSTANT_2023, "1234000", decimals=-3),
                "f2": fact("ifrs-full:Assets", INSTANT_2023, "1234321", decimals=0),
            }
        )
    )
    cell = classify_field(LEI, SPEC["assets"], facts, FY_END)
    assert cell.classification == "STANDARD_TAG"
    assert cell.fact is not None
    assert cell.fact.value == "1234321"


def test_duplicate_decimals_disagreement_excluded_and_logged(tmp_path: Path) -> None:
    facts = parse_facts(
        report(
            {
                "f1": fact("ifrs-full:Assets", INSTANT_2023, "1234000", decimals=-3),
                "f2": fact("ifrs-full:Assets", INSTANT_2023, "1299000", decimals=0),
            }
        )
    )
    cell = classify_field(LEI, SPEC["assets"], facts, FY_END)
    assert cell.classification == "EXCLUDED"
    assert cell.reason_code == "EXCL_DUPLICATE_DISAGREEMENT"

    db = tmp_path / "t.sqlite"
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.executescript(Path("db/schema.sql").read_text(encoding="utf-8"))
    conn.execute(
        "INSERT INTO filing (lei, country, fy_end, pkg_url, sha256, retrieved_at, "
        "chosen_reason, api_id, filing_index, package_path, json_path, xhtml_path) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (LEI, "FI", "2023-12-31", "u", "h", "t", "test", "1", "i", "p", "j", "x"),
    )
    write_cells(conn, [cell], "test.json")
    rows = conn.execute("SELECT * FROM exclusion").fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0]["reason_code"] == "EXCL_DUPLICATE_DISAGREEMENT"


def test_extension_only_is_not_standard_and_counted() -> None:
    facts = parse_facts(report({"f1": fact("eg:TotalRevenues", DURATION_2023, "5000000")}))
    cell = classify_field(LEI, SPEC["revenue"], facts, FY_END)
    assert cell.classification == "NOT_STANDARD_TAG"
    assert cell.extension_candidates == 1


def test_prior_year_fact_alone_is_period_missing() -> None:
    facts = parse_facts(
        report(
            {
                "f1": fact(
                    "ifrs-full:Assets", "2023-01-01T00:00:00", "1000000", decimals=0
                )
            }
        )
    )
    cell = classify_field(LEI, SPEC["assets"], facts, FY_END)
    assert cell.classification == "EXCLUDED"
    assert cell.reason_code == "EXCL_PERIOD_MISSING"
