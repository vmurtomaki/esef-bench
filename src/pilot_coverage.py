"""Classify each (issuer, field) cell from xBRL-JSON and evaluate gate G1."""

from __future__ import annotations

import json
import sqlite3
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal  # Any: xBRL-JSON is arbitrary JSON, typed only at parse boundary

DB_PATH = Path("data/corpus.sqlite")
G1_PATH = Path("reports/G1.md")
G1_THRESHOLD = 0.90

IFRS_FULL_NS_HEAD = ("https://xbrl.ifrs.org/taxonomy/", "http://xbrl.ifrs.org/taxonomy/")
IFRS_FULL_NS_TAIL = "/ifrs-full"
ESMA_NS_HEADS = ("https://www.esma.europa.eu/", "http://www.esma.europa.eu/")
XBRL_ORG_NS_HEADS = ("http://www.xbrl.org/", "https://xbrl.org/", "http://xbrl.org/")
ISO4217_NS = "http://www.xbrl.org/2003/iso4217"
LEI_SCHEME_NS = "http://standards.iso.org/iso/17442"

BUILT_IN_DIMENSIONS = frozenset({"concept", "entity", "period", "unit", "language", "noteId"})
MIN_FY_DAYS = 355
MAX_FY_DAYS = 375

REVENUE_SUBSTITUTE_LOCAL_NAME = "RevenueFromContractsWithCustomers"

PeriodType = Literal["duration", "instant"]
Classification = Literal["STANDARD_TAG", "NOT_STANDARD_TAG", "EXCLUDED"]


@dataclass(frozen=True)
class FieldSpec:
    field: str
    local_name: str
    period_type: PeriodType
    balance: Literal["debit", "credit"]


# Concept strings verified against Commission Delegated Regulation (EU) 2019/815 as amended,
# consolidated text 2025-01-01, Annex VI. See SCHEMA.md.
FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("revenue", "Revenue", "duration", "credit"),
    FieldSpec("profit_loss", "ProfitLoss", "duration", "credit"),
    FieldSpec("assets", "Assets", "instant", "debit"),
    FieldSpec("equity", "Equity", "instant", "credit"),
    FieldSpec("liabilities", "Liabilities", "instant", "credit"),
    FieldSpec("cash_and_cash_equivalents", "CashAndCashEquivalents", "instant", "debit"),
)

REASON_CODES = (
    "EXCL_PERIOD_MISSING",
    "EXCL_PERIOD_WINDOW",
    "EXCL_ENTITY_MISMATCH",
    "EXCL_DIMENSIONED",
    "EXCL_UNIT_NOT_MONETARY",
    "EXCL_UNIT_MISMATCH",
    "EXCL_DUPLICATE_DISAGREEMENT",
    "EXCL_REVENUE_SUBSTITUTE_ONLY",
    "EXCL_NIL_VALUE",
)


@dataclass(frozen=True)
class Fact:
    fact_id: str
    concept_qname: str
    concept_ns: str | None
    local_name: str
    entity_id: str | None
    period_start: datetime | None
    period_end: datetime | None
    unit_qname: str | None
    unit_ns: str | None
    value: str | None
    decimals: int | None
    dims: Mapping[str, str]
    taxonomy_dims: tuple[str, ...]


@dataclass(frozen=True)
class Cell:
    lei: str
    field: str
    classification: Classification
    reason_code: str | None
    detail: str | None
    fact: Fact | None
    extension_candidates: int


def split_qname(qname: str, namespaces: Mapping[str, str]) -> tuple[str | None, str]:
    prefix, sep, local = qname.partition(":")
    if not sep:
        return None, qname
    return namespaces.get(prefix), local


def parse_datetime(text: str) -> datetime:
    """xBRL-JSON requires an explicit time component; 24:00:00 is normalised to the next day."""
    if text.endswith("T24:00:00"):
        return datetime.fromisoformat(text[:-9]) + timedelta(days=1)
    return datetime.fromisoformat(text)


def parse_period(value: str | None) -> tuple[datetime | None, datetime | None]:
    if value is None:
        return None, None
    start, sep, end = value.partition("/")
    if not sep:
        return None, parse_datetime(start)
    return parse_datetime(start), parse_datetime(end)


def is_ifrs_full(ns: str | None) -> bool:
    return ns is not None and ns.startswith(IFRS_FULL_NS_HEAD) and ns.endswith(IFRS_FULL_NS_TAIL)


def is_core_namespace(ns: str | None) -> bool:
    if ns is None:
        return False
    return (
        ns.startswith(IFRS_FULL_NS_HEAD)
        or ns.startswith(ESMA_NS_HEADS)
        or ns.startswith(XBRL_ORG_NS_HEADS)
        or ns == LEI_SCHEME_NS
    )


def parse_facts(report: Mapping[str, Any]) -> list[Fact]:
    doc_info: Mapping[str, Any] = report.get("documentInfo", {})
    namespaces: Mapping[str, str] = doc_info.get("namespaces", {})
    facts: list[Fact] = []
    raw_facts: Mapping[str, Any] = report.get("facts", {})
    for fact_id, raw in raw_facts.items():
        dims: Mapping[str, Any] = raw.get("dimensions", {})
        concept_qname = str(dims.get("concept", ""))
        concept_ns, local_name = split_qname(concept_qname, namespaces)
        entity_raw = dims.get("entity")
        entity_id = None if entity_raw is None else split_qname(str(entity_raw), namespaces)[1]
        unit_raw = dims.get("unit")
        unit_ns = None if unit_raw is None else split_qname(str(unit_raw), namespaces)[0]
        period_raw = dims.get("period")
        start, end = parse_period(None if period_raw is None else str(period_raw))
        decimals_raw = raw.get("decimals")
        value_raw = raw.get("value")
        facts.append(
            Fact(
                fact_id=fact_id,
                concept_qname=concept_qname,
                concept_ns=concept_ns,
                local_name=local_name,
                entity_id=entity_id,
                period_start=start,
                period_end=end,
                unit_qname=None if unit_raw is None else str(unit_raw),
                unit_ns=unit_ns,
                value=None if value_raw is None else str(value_raw),
                decimals=None if decimals_raw is None else int(decimals_raw),
                dims={k: str(v) for k, v in dims.items()},
                taxonomy_dims=tuple(sorted(k for k in dims if k not in BUILT_IN_DIMENSIONS)),
            )
        )
    return facts


def is_accepted_duration(days: int) -> bool:
    return MIN_FY_DAYS <= days <= MAX_FY_DAYS


def period_matches_end(fact: Fact, spec: FieldSpec, fy_end: date) -> bool:
    expected = datetime.combine(fy_end + timedelta(days=1), datetime.min.time())
    if fact.period_end != expected:
        return False
    if spec.period_type == "instant":
        return fact.period_start is None
    return fact.period_start is not None


def values_consistent(
    value_a: str, decimals_a: int | None, value_b: str, decimals_b: int | None
) -> bool:
    """Duplicate consistency: round both to the coarser @decimals and compare."""
    number_a = float(value_a)
    number_b = float(value_b)
    if decimals_a is None and decimals_b is None:
        return number_a == number_b
    coarser = min(d for d in (decimals_a, decimals_b) if d is not None)
    return round(number_a, coarser) == round(number_b, coarser)


def most_precise(facts: Sequence[Fact]) -> Fact:
    return max(facts, key=lambda f: (f.decimals is None, f.decimals if f.decimals is not None else 0))


def duration_in_window(fact: Fact) -> bool:
    """True for instant facts; for durations, true iff the span is within [355, 375] days."""
    if fact.period_start is None or fact.period_end is None:
        return True
    return is_accepted_duration((fact.period_end - fact.period_start).days)


def count_extension_candidates(facts: Sequence[Fact], spec: FieldSpec, fy_end: date) -> int:
    """Dimensionless monetary facts in an issuer namespace with the current-period context.

    Diagnostic only. It does not identify which field an extension represents; doing so would
    require anchor resolution, which is out of scope (PLAN.md 6).
    """
    hits = [
        f
        for f in facts
        if not is_core_namespace(f.concept_ns)
        and not f.taxonomy_dims
        and f.unit_ns == ISO4217_NS
        and period_matches_end(f, spec, fy_end)
        and duration_in_window(f)
    ]
    return len(hits)


def classify_field(lei: str, spec: FieldSpec, facts: Sequence[Fact], fy_end: date) -> Cell:
    extensions = count_extension_candidates(facts, spec, fy_end)

    def excluded(code: str, detail: str) -> Cell:
        return Cell(lei, spec.field, "EXCLUDED", code, detail, None, extensions)

    core = [f for f in facts if is_ifrs_full(f.concept_ns) and f.local_name == spec.local_name]
    if not core:
        if spec.local_name == "Revenue" and any(
            is_ifrs_full(f.concept_ns) and f.local_name == REVENUE_SUBSTITUTE_LOCAL_NAME
            for f in facts
        ):
            return excluded(
                "EXCL_REVENUE_SUBSTITUTE_ONLY",
                f"only ifrs-full:{REVENUE_SUBSTITUTE_LOCAL_NAME} present; no substitution",
            )
        return Cell(lei, spec.field, "NOT_STANDARD_TAG", None, None, None, extensions)

    current = [f for f in core if period_matches_end(f, spec, fy_end)]
    if not current:
        return excluded(
            "EXCL_PERIOD_MISSING",
            f"concept present but no {spec.period_type} fact ending {fy_end.isoformat()}",
        )

    if spec.period_type == "duration":
        windowed = [
            f
            for f in current
            if f.period_start is not None
            and f.period_end is not None
            and is_accepted_duration((f.period_end - f.period_start).days)
        ]
        if not windowed:
            spans = sorted(
                (f.period_end - f.period_start).days
                for f in current
                if f.period_start is not None and f.period_end is not None
            )
            return excluded("EXCL_PERIOD_WINDOW", f"duration days {spans} outside [355, 375]")
        current = windowed

    entity_matched = [f for f in current if f.entity_id == lei]
    if not entity_matched:
        found = sorted({str(f.entity_id) for f in current})
        return excluded("EXCL_ENTITY_MISMATCH", f"entity aspect {found} != {lei}")

    undimensioned = [f for f in entity_matched if not f.taxonomy_dims]
    if not undimensioned:
        dims = sorted({d for f in entity_matched for d in f.taxonomy_dims})
        return excluded("EXCL_DIMENSIONED", f"only dimensioned facts: {dims}")

    monetary = [f for f in undimensioned if f.unit_ns == ISO4217_NS]
    if not monetary:
        units = sorted({str(f.unit_qname) for f in undimensioned})
        return excluded("EXCL_UNIT_NOT_MONETARY", f"units {units}")
    if len({f.unit_qname for f in monetary}) > 1:
        units = sorted({str(f.unit_qname) for f in monetary})
        return excluded("EXCL_UNIT_MISMATCH", f"conflicting units {units}")

    valued = [f for f in monetary if f.value is not None]
    if not valued:
        return excluded("EXCL_NIL_VALUE", "current-period fact reported as nil")

    winner = most_precise(valued)
    for other in valued:
        if other is winner:
            continue
        if not values_consistent(
            str(winner.value), winner.decimals, str(other.value), other.decimals
        ):
            return excluded(
                "EXCL_DUPLICATE_DISAGREEMENT",
                f"{winner.fact_id}={winner.value}@{winner.decimals} vs "
                f"{other.fact_id}={other.value}@{other.decimals}",
            )
    return Cell(lei, spec.field, "STANDARD_TAG", None, None, winner, extensions)


def classify_filing(lei: str, report: Mapping[str, Any], fy_end: date) -> list[Cell]:
    facts = parse_facts(report)
    return [classify_field(lei, spec, facts, fy_end) for spec in FIELDS]


def write_cells(conn: sqlite3.Connection, cells: Sequence[Cell], source_name: str) -> None:
    for cell in cells:
        conn.execute(
            "INSERT OR REPLACE INTO cell (lei, field, classification, reason_code, "
            "extension_candidates, detail) VALUES (?,?,?,?,?,?)",
            (
                cell.lei,
                cell.field,
                cell.classification,
                cell.reason_code,
                cell.extension_candidates,
                cell.detail,
            ),
        )
        if cell.classification == "EXCLUDED":
            conn.execute(
                "INSERT OR REPLACE INTO exclusion (lei, field, reason_code, detail) "
                "VALUES (?,?,?,?)",
                (cell.lei, cell.field, cell.reason_code, cell.detail),
            )
        if cell.classification == "STANDARD_TAG" and cell.fact is not None:
            fact = cell.fact
            conn.execute(
                "INSERT OR REPLACE INTO fact_pilot (lei, field, concept, value, unit, decimals, "
                "scale, period_start, period_end, dims_json, source) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    cell.lei,
                    cell.field,
                    fact.concept_qname,
                    fact.value,
                    fact.unit_qname,
                    fact.decimals,
                    None,
                    None if fact.period_start is None else fact.period_start.isoformat(),
                    "" if fact.period_end is None else fact.period_end.isoformat(),
                    json.dumps(dict(fact.dims), sort_keys=True),
                    f"{source_name}#{fact.fact_id}",
                ),
            )
    conn.commit()


def run_pilot(conn: sqlite3.Connection) -> list[Cell]:
    rows = conn.execute("SELECT lei, fy_end, json_path FROM filing ORDER BY lei").fetchall()
    cells: list[Cell] = []
    for row in rows:
        json_path = Path(row["json_path"])
        report: Mapping[str, Any] = json.loads(json_path.read_text(encoding="utf-8"))
        filing_cells = classify_filing(row["lei"], report, date.fromisoformat(row["fy_end"]))
        write_cells(conn, filing_cells, json_path.name)
        cells.extend(filing_cells)
    return cells


def g1_verdict(cells: Sequence[Cell], issuer_count: int) -> tuple[str, float]:
    """Single definition of the gate. Returns (PASS|FAIL|VOID, pooled coverage)."""
    denominator = issuer_count * len(FIELDS)
    standard = sum(1 for c in cells if c.classification == "STANDARD_TAG")
    coverage = standard / denominator if denominator else 0.0
    if issuer_count < 20:
        return "VOID", coverage
    return ("PASS" if coverage >= G1_THRESHOLD else "FAIL"), coverage


def g1_report(cells: Sequence[Cell], issuer_count: int, schema_commit: str) -> str:
    denominator = issuer_count * len(FIELDS)
    standard = sum(1 for c in cells if c.classification == "STANDARD_TAG")
    verdict, coverage = g1_verdict(cells, issuer_count)
    void = verdict == "VOID"
    lines = [
        "# G1 — standard-tag coverage",
        "",
        f"SCHEMA.md commit: {schema_commit}",
        f"Evaluated: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "",
        f"Issuers fetched: {issuer_count} | cells: {denominator} | "
        f"STANDARD_TAG: {standard}",
        f"**Pooled standard-tag coverage: {coverage:.1%}** (threshold {G1_THRESHOLD:.0%}) — "
        f"**{verdict}**",
    ]
    if void:
        lines.append("")
        lines.append("VOID, not failed: fewer than 20 issuers were successfully fetched.")
    not_standard = sum(1 for c in cells if c.classification == "NOT_STANDARD_TAG")
    excluded = sum(1 for c in cells if c.classification == "EXCLUDED")
    lines += [
        "",
        "## Headline rates",
        "",
        "| Class | Cells | Rate |",
        "| --- | --- | --- |",
        f"| STANDARD_TAG | {standard} | {standard / denominator:.1%} |",
        f"| NOT_STANDARD_TAG (ABSENT or EXTENSION_TAG, not separable) | {not_standard} | "
        f"{not_standard / denominator:.1%} |",
        f"| EXCLUDED (all reason codes) | {excluded} | {excluded / denominator:.1%} |",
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
        rate = s / issuer_count if issuer_count else 0.0
        lines.append(f"| {spec.field} | {s} | {n} | {e} | {rate:.1%} |")
    lines += ["", "## Exclusion table", "", "| Reason code | Cells |", "| --- | --- |"]
    for code in REASON_CODES:
        lines.append(f"| {code} | {sum(1 for c in cells if c.reason_code == code)} |")
    extension_cells = sum(
        1 for c in cells if c.classification == "NOT_STANDARD_TAG" and c.extension_candidates > 0
    )
    lines += [
        "",
        "## Diagnostic (non-gating)",
        "",
        f"NOT_STANDARD_TAG cells whose report contains at least one dimensionless monetary "
        f"issuer-namespace fact in the current-period context: {extension_cells}. This bounds "
        "EXTENSION_TAG from above; it does not identify it.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str]) -> int:
    schema_commit = argv[1] if len(argv) > 1 else "UNKNOWN"
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        cells = run_pilot(conn)
        issuer_count = int(conn.execute("SELECT COUNT(*) AS n FROM filing").fetchone()["n"])
    finally:
        conn.close()
    G1_PATH.parent.mkdir(parents=True, exist_ok=True)
    G1_PATH.write_text(g1_report(cells, issuer_count, schema_commit), encoding="utf-8")
    verdict, _ = g1_verdict(cells, issuer_count)
    return {"PASS": 0, "FAIL": 1, "VOID": 2}[verdict]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
