"""Arm B analysis: G7 assertion and the closed-book finding.

EVAL.md 12 as amended 2026-08-29 is the analysis plan and was frozen before the
first frame-issuer call. Nothing here reads back a report it wrote.

Two things this module does differently from src/coverage_stats.py, both forced
by EVAL.md 12.5:

  1. It scores from response_cache, not from the `extraction` table. `extraction`
     holds one row per cell from the latest response; the nested bootstrap needs
     every call, because call-level variance at temperature 0 is material
     (94.9% value-disagreement for Gemini's answered stratum) and an
     issuer-only resample would understate the interval.
  2. It reports per field. The exact-match tolerance spans EUR 0.005 to
     EUR 500,000 across the frame and the fields differ in recallability, so a
     pooled rate averages heterogeneous quantities.

    uv run python -m src.closed_book <eval-sha>
"""

from __future__ import annotations

import csv
import json
import sqlite3
import sys
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

import numpy as np

from src.extract import CORPUS_DB, RESPONSES_DB, cells, parse_payload
from src.normalise import value_correct
from src.pilot_coverage import FIELDS
from src.providers import ADAPTERS

G7_PATH: Final[Path] = Path("reports/G7.md")
CLOSED_BOOK_PATH: Final[Path] = Path("reports/CLOSED_BOOK.md")
REDACTED_DIR: Final[Path] = Path("data/redacted")
TICKER_CSV: Final[Path] = Path("scripts/lei_ticker.csv")

FIELD_KEYS: Final[tuple[str, ...]] = tuple(spec.field for spec in FIELDS)

# EVAL.md 12.5. Distinct from Arm A's 20260827: a different resampling scheme on
# a different estimand should not share a seed.
BOOTSTRAP_B: Final[int] = 10_000
BOOTSTRAP_SEED: Final[int] = 20260829
CI_ALPHA: Final[float] = 0.05

# EVAL.md 12.5. Relative error is undefined near zero; the floor excludes 24 of
# 828 gold cells (2.9%), concentrated in profit_loss and cash.
RELATIVE_FLOOR_EUR: Final[float] = 1e6
RELATIVE_BANDS: Final[tuple[float, ...]] = (0.01, 0.10)

# Provider consoles, read 2026-08-29. Hardcoded because they are measurements
# taken once, not derivable from the database -- which is the whole point of a
# reconciliation. DeepSeek reports cost to two decimals.
CONSOLE: Final[dict[str, dict[str, float]]] = {
    "deepseek": {"requests": 337, "tokens": 96_051, "cost_usd": 0.02},
    "gemini": {"requests": 479, "unavailable_503": 117},
}

# DeepSeek prefix-cache pricing, off-peak, retrieved 2026-08-28. cost_usd charges
# all input at the miss rate; hits are 31x cheaper, and 147 prompts sharing an
# 800-byte template prefix hit the cache often.
DS_CACHE_HIT_RATE: Final[float] = 0.007e-6
DS_CACHE_MISS_RATE: Final[float] = 0.22e-6
DS_OUTPUT_RATE: Final[float] = 0.66e-6

# EVAL.md 12.1(b), closed list, confirmed by inspection before scoring.
REGISTRY_NAME_DEFECT: Final[dict[str, str]] = {
    "5299000J2N45DDNE4Y28": "registry: German publishing KG; filer: Anora Group",
    "743700OO8O2N3TQKJC81": "registry: Patentti- ja Rekisterihallitus; filer: Wulff",
    "EVK05KS7XY1DEII3R011": "registry: Business Entity Data B.V.; filer: Fortum",
}

# G7 clause 1. Tokens that cannot occur in a closed-book request body.
XBRL_TOKENS: Final[tuple[str, ...]] = (
    "data-nid", "ifrs-full", "xbrli", "xbrldi", "ix:", "contextRef", "unitRef",
)


@dataclass(frozen=True)
class Gold:
    value: float
    unit: str
    decimals: int | None
    lexical: str  # value as written in fact_pilot; float(value) is lossy at decimals >= 1


@dataclass(frozen=True)
class Cell:
    provider: str
    lei: str
    call: int
    field: str
    correct: bool
    abstained: bool
    parse_error: bool
    relative: float | None  # None when no value parsed, or gold below the floor
    gold_eligible: bool  # |gold| >= RELATIVE_FLOOR_EUR; separates the two None states


@dataclass(frozen=True)
class G7Result:
    rows: int
    clause12_failures: list[str]
    clause3_failures: list[str]
    clause3_rows: int
    pilot_docs: int


def load_gold(conn: sqlite3.Connection) -> dict[tuple[str, str], Gold]:
    return {
        (str(r["lei"]), str(r["field"])): Gold(
            value=float(str(r["value"])),
            unit=str(r["unit"]),
            decimals=None if r["decimals"] is None else int(r["decimals"]),
            lexical=str(r["value"]),
        )
        for r in conn.execute(
            "SELECT lei, field, value, unit, decimals FROM fact_pilot"
        )
    }


def load_meta(conn: sqlite3.Connection) -> dict[str, str]:
    """lei -> fiscal year, with EVAL.md 12.3's single substitution applied."""
    out = {str(r["lei"]): str(r["fy_end"])[:4] for r in conn.execute(
        "SELECT lei, fy_end FROM filing"
    )}
    out["743700AL68PUX6JMS644"] = "2022"
    return out


def score_calls(
    responses: sqlite3.Connection, gold: dict[tuple[str, str], Gold]
) -> list[Cell]:
    """One Cell per (provider, lei, call, field) over every successful response."""
    seen: dict[tuple[str, str], int] = defaultdict(int)
    out: list[Cell] = []
    for row in responses.execute(
        "SELECT provider, lei, raw_response FROM response_cache "
        "WHERE http_status = 200 ORDER BY provider, lei, created_at"
    ):
        provider, lei = str(row["provider"]), str(row["lei"])
        if lei in REGISTRY_NAME_DEFECT:
            continue
        call = seen[(provider, lei)]
        seen[(provider, lei)] += 1
        parsed = ADAPTERS[provider].parse_response(str(row["raw_response"]))
        currency, doc, fatal = parse_payload(parsed.text)
        for field, value, unit, abstained, err in cells(doc, currency, fatal):
            key = (lei, field)
            if key not in gold:
                continue  # no gold: absent from the matrix, not scored zero
            g = gold[key]
            correct, _ = value_correct(
                None if abstained else value, unit, g.lexical, g.unit, g.decimals
            )
            gold_eligible = abs(g.value) >= RELATIVE_FLOOR_EUR
            relative: float | None = None
            if value is not None and gold_eligible:
                try:
                    relative = abs(float(value) - g.value) / abs(g.value)
                except ValueError:
                    relative = None
            out.append(
                Cell(provider, lei, call, field, correct, bool(abstained),
                     err is not None, relative, gold_eligible)
            )
    return out


def nested_bootstrap(
    scored: Sequence[Cell],
    predicate: str,
    field: str | None = None,
    band: float | None = None,
) -> tuple[float, float, float]:
    """EVAL.md 12.5. Resample issuers, then draw one call per resampled issuer.

    Returns (point, lo, hi). The point estimate is the mean over all calls, which
    is not the same as any single call's rate -- that is the intent.
    """
    subset = [c for c in scored if field is None or c.field == field]
    if not subset:
        return float("nan"), float("nan"), float("nan")

    def hit(c: Cell) -> bool | None:
        if predicate == "correct":
            return c.correct
        if predicate == "abstained":
            return c.abstained
        if predicate == "parse_error":
            return c.parse_error
        if predicate == "relative":
            # Ineligible gold leaves the denominator. An abstention or an
            # unparseable value does not: it is a miss, as it is for `correct`.
            if not c.gold_eligible:
                return None
            return False if c.relative is None else c.relative <= float(band or 0.0)
        msg = f"unknown predicate {predicate}"
        raise ValueError(msg)

    by_issuer_call: dict[str, dict[int, list[bool]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for c in subset:
        h = hit(c)
        if h is not None:
            by_issuer_call[c.lei][c.call].append(h)
    issuers = sorted(by_issuer_call)
    if not issuers:
        return float("nan"), float("nan"), float("nan")

    flat = [h for calls in by_issuer_call.values() for hs in calls.values() for h in hs]
    point = float(np.mean(flat))

    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = np.empty(BOOTSTRAP_B, dtype=np.float64)
    call_lists = [list(by_issuer_call[i].values()) for i in issuers]
    g = len(issuers)
    for b in range(BOOTSTRAP_B):
        idx = rng.integers(0, g, size=g)
        num = den = 0
        for i in idx:
            options = call_lists[i]
            chosen = options[int(rng.integers(0, len(options)))]
            num += sum(chosen)
            den += len(chosen)
        draws[b] = num / den if den else 0.0
    lo, hi = np.percentile(draws, [100 * CI_ALPHA / 2, 100 * (1 - CI_ALPHA / 2)])
    return point, float(lo), float(hi)


def replay_disagreement(
    responses: sqlite3.Connection, meta: dict[str, str]
) -> list[tuple[str, str, int, int, int, int]]:
    """(provider, stratum, n, abstain-flip, value-differs, always-abstained)."""
    texts: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in responses.execute(
        "SELECT provider, lei, raw_response FROM response_cache "
        "WHERE http_status = 200 ORDER BY provider, lei, created_at"
    ):
        parsed = ADAPTERS[str(row["provider"])].parse_response(str(row["raw_response"]))
        texts[(str(row["provider"]), str(row["lei"]))].append(parsed.text or "")

    acc: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for (provider, lei), runs in texts.items():
        if len(runs) < 2:
            continue
        stratum = "FY2025+" if meta.get(lei, "") >= "2025" else "pre-FY2025"
        parsed_runs = []
        for text in runs:
            currency, doc, fatal = parse_payload(text)
            parsed_runs.append({f: (v, a) for f, v, _u, a, _e in cells(doc, currency, fatal)})
        keys = list(parsed_runs[0])
        acc[(provider, stratum)][0] += 1
        if any(len({r[f][1] for r in parsed_runs}) > 1 for f in keys):
            acc[(provider, stratum)][1] += 1

        def num(v: str | None) -> float | None:
            try:
                return None if v is None else float(v)
            except ValueError:
                return None

        if any(len({num(r[f][0]) for r in parsed_runs}) > 1 for f in keys):
            acc[(provider, stratum)][2] += 1
        if all(r[f][1] for r in parsed_runs for f in keys):
            acc[(provider, stratum)][3] += 1
    return [
        (p, s, v[0], v[1], v[2], v[3]) for (p, s), v in sorted(acc.items())
    ]


def run_g7(responses: sqlite3.Connection, gold: dict[tuple[str, str], Gold]) -> G7Result:
    numeric: dict[str, set[str]] = defaultdict(set)
    for (lei, _field), g in gold.items():
        digits = str(abs(int(g.value)))
        if len(digits) >= 6:
            numeric[lei].add(digits)
    docs = {
        p.stem: p.read_text(encoding="utf-8", errors="replace")
        for p in sorted(REDACTED_DIR.glob("*.xhtml"))
    }
    c12: list[str] = []
    c3: list[str] = []
    rows = c3_rows = 0
    for row in responses.execute(
        "SELECT provider, lei, request_body FROM response_cache"
    ):
        rows += 1
        provider, lei, body = str(row["provider"]), str(row["lei"]), str(row["request_body"])
        for token in XBRL_TOKENS:
            if token in body:
                c12.append(f"{lei} {provider}: token {token!r}")
        for value in numeric.get(lei, set()):
            if value in body:
                c12.append(f"{lei} {provider}: gold value {value}")
        doc = docs.get(lei)
        if doc is None:
            continue
        c3_rows += 1
        for i in range(len(body) - 40):
            if body[i : i + 40] in doc:
                c3.append(f"{lei} {provider}: 40-char run at offset {i}")
                break
    return G7Result(rows, c12, c3, c3_rows, len(docs))


def mapped_tickers() -> int:
    """Quote-aware: one issuer name in the seed file contains a comma, and a
    naive split counts its name fragment as a ticker."""
    if not TICKER_CSV.exists():
        return 0
    with TICKER_CSV.open(encoding="utf-8", newline="") as handle:
        return sum(
            1 for row in csv.DictReader(handle) if (row.get("ticker_he") or "").strip()
        )


def reconcile(responses: sqlite3.Connection) -> dict[str, float]:
    """Recompute DeepSeek spend with the prefix-cache split, from raw_response.

    The hit/miss counters are not columns -- `parse_response` discards them --
    but they are in the persisted envelope, so no schema change is needed to
    reconcile a non-gating figure.
    """
    hit = miss = 0
    for row in responses.execute(
        "SELECT raw_response FROM response_cache "
        "WHERE provider = 'deepseek' AND http_status = 200"
    ):
        usage = json.loads(str(row[0])).get("usage", {})
        hit += int(usage.get("prompt_cache_hit_tokens", 0))
        miss += int(usage.get("prompt_cache_miss_tokens", 0))
    out: dict[str, float] = {"ds_cache_hit": hit, "ds_cache_miss": miss}
    for provider in ("deepseek", "gemini"):
        row = responses.execute(
            "SELECT COUNT(*), COALESCE(SUM(cost_usd),0), "
            "COALESCE(SUM(prompt_tokens),0) + COALESCE(SUM(completion_tokens),0) "
            "+ COALESCE(SUM(reasoning_tokens),0), "
            "SUM(CASE WHEN http_status = 503 THEN 1 ELSE 0 END) "
            "FROM response_cache WHERE provider = ?",
            (provider,),
        ).fetchone()
        out[f"{provider}_requests"] = float(row[0])
        out[f"{provider}_cost"] = float(row[1])
        out[f"{provider}_tokens"] = float(row[2])
        out[f"{provider}_503"] = float(row[3] or 0)
    completion = responses.execute(
        "SELECT COALESCE(SUM(completion_tokens),0) FROM response_cache "
        "WHERE provider = 'deepseek'"
    ).fetchone()[0]
    out["ds_cost_cache_aware"] = (
        hit * DS_CACHE_HIT_RATE
        + miss * DS_CACHE_MISS_RATE
        + float(completion) * DS_OUTPUT_RATE
    )
    return out


def pct(x: float) -> str:
    return "n/a" if np.isnan(x) else f"{x:.1%}"


def g7_report(result: G7Result, eval_sha: str) -> str:
    ok = not result.clause12_failures and not result.clause3_failures
    verdict = "PASS" if ok else "FAIL"
    lines = [
        "# G7 — no document content reached any request",
        "",
        f"EVAL.md §12 sha: {eval_sha}",
        f"Evaluated: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "",
        f"Rows asserted over: **{result.rows}** (every row of `response_cache`, not a sample)",
        f"**{verdict}**",
        "",
        "Arm B's analogue of G2. It is what makes the closed-book claim credible rather",
        "than assumed: the request body is the only channel through which document",
        "content could have reached a model, and it is asserted over in full.",
        "",
        "| Clause | Scope | Failures |",
        "| --- | --- | --- |",
        f"| 1 — no XBRL/nid token | all {result.rows} rows | {len(result.clause12_failures)} |",
        f"| 2 — no 6+ digit gold value for that issuer | all {result.rows} rows | see clause 1 |",
        f"| 3 — no 40-char run from that issuer's redacted XHTML | {result.clause3_rows} rows,"
        f" {result.pilot_docs} pilot issuers | {len(result.clause3_failures)} |",
        "",
        "## Scope of clause 3, stated rather than assumed",
        "",
        "Arm A fetched xBRL-JSON only (`EVAL.md` §11.11), so `filing.xhtml_path` is empty",
        "on all 147 rows and no redacted XHTML exists for the 127 frame members outside",
        "the Phase 2 pilot. Clause 3 therefore runs over the 20 pilot issuers only.",
        "Clauses 1 and 2 run over every row.",
        "",
        "This matters for how the verdict should be read. The request body is a constant",
        "template plus an issuer name and a date, so clauses 1 and 2 are close to",
        "vacuous by construction; clause 3 is the one with teeth against a splice defect,",
        "and it covers 14% of rows. Reporting **PASS** without that scope stated would be",
        "the failure `reports/G3.md` §3 records for G2b — a hollowed assertion still",
        "reporting PASS.",
    ]
    if not ok:
        lines += ["", "## Failures", ""]
        lines += [f"- {f}" for f in (result.clause12_failures + result.clause3_failures)[:50]]
    return "\n".join(lines) + "\n"


def closed_book_report(
    scored: Sequence[Cell],
    replay: Sequence[tuple[str, str, int, int, int, int]],
    meta: dict[str, str],
    availability: dict[str, tuple[int, int, int]],
    recon: dict[str, float],
    eval_sha: str,
) -> str:
    providers = sorted({c.provider for c in scored})
    lines = [
        "# CLOSED_BOOK — Arm B: what a frontier model recalls without the document",
        "",
        f"EVAL.md §12 sha: {eval_sha}",
        f"Evaluated: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "",
        "G4 is **reported, not gated**. `EVAL.md` §8's 5% threshold was written as a",
        "viability gate on an extraction benchmark that was declined (`reports/G3.md`),",
        "so it appears below as the pre-registered reference line and crossing it fails",
        "nothing.",
        "",
        "## Headline",
        "",
        "| Model | Exact match | Abstention | Parse error |",
        "| --- | --- | --- | --- |",
    ]
    for p in providers:
        subset = [c for c in scored if c.provider == p]
        acc = nested_bootstrap(subset, "correct")
        abst = nested_bootstrap(subset, "abstained")
        perr = nested_bootstrap(subset, "parse_error")
        lines.append(
            f"| {p} | {pct(acc[0])} ({pct(acc[1])}–{pct(acc[2])}) | "
            f"{pct(abst[0])} ({pct(abst[1])}–{pct(abst[2])}) | {pct(perr[0])} |"
        )
    lines += [
        "",
        "Intervals are the nested bootstrap of §12.5: issuers resampled with",
        f"replacement, then one call drawn per resampled issuer. B={BOOTSTRAP_B:,},",
        f"seed={BOOTSTRAP_SEED}, α={CI_ALPHA}. An issuer-only cluster bootstrap would",
        "understate, because the process is not deterministic at temperature 0 (below).",
        "",
        "**The exact-match rate is not evidence that these models hold no memory of",
        "these filings.** It is the rate at which a recalled figure lands inside the",
        "filing's own `@decimals` tolerance — as fine as EUR 0.005 for some cells. The",
        "relative-error bands are the instrument with resolution matched to the process.",
        "",
        "## Relative-error concordance",
        "",
        "| Model | within 1% | within 10% |",
        "| --- | --- | --- |",
    ]
    for p in providers:
        subset = [c for c in scored if c.provider == p]
        b1 = nested_bootstrap(subset, "relative", band=0.01)
        b10 = nested_bootstrap(subset, "relative", band=0.10)
        lines.append(
            f"| {p} | {pct(b1[0])} ({pct(b1[1])}–{pct(b1[2])}) | "
            f"{pct(b10[0])} ({pct(b10[1])}–{pct(b10[2])}) |"
        )
    lines += [
        "",
        f"Computed only where |gold| ≥ EUR {RELATIVE_FLOOR_EUR:,.0f}; relative error",
        "diverges as gold approaches zero and `profit_loss` sits near zero for several",
        "issuers in this frame.",
        "",
        "The denominator is every eligible cell, not every answered one: an abstention",
        "or an unparseable value counts as outside the band, as it does for exact match.",
        "",
        "## Per field",
        "",
        "| Field | " + " | ".join(f"{p} exact | {p} ≤10%" for p in providers) + " |",
        "| --- | " + " | ".join("--- | ---" for _ in providers) + " |",
    ]
    for field in FIELD_KEYS:
        row = [f"| {field} "]
        for p in providers:
            subset = [c for c in scored if c.provider == p]
            e = nested_bootstrap(subset, "correct", field=field)
            r = nested_bootstrap(subset, "relative", field=field, band=0.10)
            row.append(f"| {pct(e[0])} | {pct(r[0])} ")
        lines.append("".join(row) + "|")
    lines += [
        "",
        "## Answer rate by fiscal year",
        "",
        "| Year | Issuers | " + " | ".join(f"{p} abstention" for p in providers) + " |",
        "| --- | --- | " + " | ".join("---" for _ in providers) + " |",
    ]
    years = sorted({meta.get(c.lei, "?") for c in scored})
    for year in years:
        leis = {c.lei for c in scored if meta.get(c.lei) == year}
        cellrow = f"| {year} | {len(leis)} "
        for p in providers:
            subset = [c for c in scored if c.provider == p and meta.get(c.lei) == year]
            a = nested_bootstrap(subset, "abstained")
            cellrow += f"| {pct(a[0])} "
        lines.append(cellrow + "|")
    lines += [
        "",
        "Rows with fewer than five issuers are counts, not rates: 2020 (n=1), 2023",
        "(n=4) and 2026 (n=1, Puuilo Oyj, fy_end 2026-01-31) each rest on too few",
        "issuers to support a percentage. The FY2025 row carries 107 of 147 filings and",
        "is where the year effect is measured.",
        "",
        "## Temperature-0 replay disagreement",
        "",
        "Every issuer was called at least twice under identical (provider, model,",
        "prompt_sha, lei). This is a publishable number that is almost never reported.",
        "",
        "| Model | Stratum | n | abstain-flip | value-differs | always-abstained |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for provider, stratum, n, flip, val, allabs in replay:
        lines.append(
            f"| {provider} | {stratum} | {n} | {flip} ({flip / n:.1%}) | "
            f"{val} ({val / n:.1%}) | {allabs} |"
        )
    lines += [
        "",
        "## Exclusions and availability",
        "",
        "| Class | Effect |",
        "| --- | --- |",
    ]
    scored_issuers = len({c.lei for c in scored})
    for p, (ok_calls, total_calls, stranded) in sorted(availability.items()):
        lines.append(
            f"| Call-level availability, {p} | {ok_calls}/{total_calls} requests "
            f"returned 200; {stranded} issuers with no successful call |"
        )
    lines.append(
        f"| Registry-name defect | {len(REGISTRY_NAME_DEFECT)} issuers excluded, "
        f"{len(REGISTRY_NAME_DEFECT) * len(FIELD_KEYS)} cells per provider |"
    )
    for lei, detail in sorted(REGISTRY_NAME_DEFECT.items()):
        lines.append(f"| {lei} | {detail} |")
    lines.append(f"| Issuers contributing scored cells | {scored_issuers} |")
    lines += [
        "",
        "Availability is reported per call, not per issuer. One Gemini call —",
        "`743700GB29FXC0VXF414` (SRV Yhtiöt) — exhausted its retries on 503 during the",
        "primary pass and returned no parseable response; the replay pass succeeded for",
        "the same issuer. An issuer-level rate would report 147/147 and erase it.",
        "",
        "Issuers with no gold cell contribute no scored cells and are absent from the",
        "matrix rather than scored zero: `743700AL68PUX6JMS644` (Digitalist Group) is",
        "the only such case, all six of its cells being EXCLUDED by Arm A.",
    ]
    lines += [
        "",
        "## Caveats that bound every number above",
        "",
        "**The two models are not a controlled comparison on the reasoning axis.**",
        "`gemini-3.7-flash` cannot disable thinking — `thinkingLevel: low` is its floor",
        "— while DeepSeek honours `thinking: disabled`. One model reasons before",
        "answering and the other does not, so differences in abstention and",
        "`parse_error` between the columns are not attributable to memorisation alone.",
        "This is `EVAL.md` §5.3's concern on the reasoning axis and it cannot be removed,",
        "only stated.",
        "",
        "**Two Gemini responses (1.1%) truncated because reasoning consumed the output",
        "budget**, not because the model failed to answer: 496 and 492 reasoning tokens",
        "against a shared 512-token cap left 12 and 13 tokens of output. The cap was",
        "frozen before the reasoning floor was known.",
        "",
        "**Arm B is not a bound on extraction accuracy.** There is no extraction arm to",
        "bound (`reports/G3.md`).",
        "",
        "## Billing reconciliation",
        "",
        "Phase 5 §7 requires reconciling the row count against each provider's own",
        "console after the run, because on timeout the client abandons while the",
        "provider may already have billed. Consoles read 2026-08-29.",
        "",
        "| Quantity | Console | `response_cache` | Δ |",
        "| --- | --- | --- | --- |",
        f"| DeepSeek requests | {CONSOLE['deepseek']['requests']:.0f} | "
        f"{recon['deepseek_requests']:.0f} | "
        f"{CONSOLE['deepseek']['requests'] - recon['deepseek_requests']:+.0f} |",
        f"| DeepSeek tokens | {CONSOLE['deepseek']['tokens']:,.0f} | "
        f"{recon['deepseek_tokens']:,.0f} | "
        f"{CONSOLE['deepseek']['tokens'] - recon['deepseek_tokens']:+,.0f} |",
        f"| DeepSeek cost | ${CONSOLE['deepseek']['cost_usd']:.2f} | "
        f"${recon['deepseek_cost']:.4f} recorded, ${recon['ds_cost_cache_aware']:.4f} "
        f"cache-aware | — |",
        f"| Gemini requests | {CONSOLE['gemini']['requests']:.0f} | "
        f"{recon['gemini_requests']:.0f} | "
        f"{CONSOLE['gemini']['requests'] - recon['gemini_requests']:+.0f} |",
        f"| Gemini 503s | {CONSOLE['gemini']['unavailable_503']:.0f} | "
        f"{recon['gemini_503']:.0f} | "
        f"{CONSOLE['gemini']['unavailable_503'] - recon['gemini_503']:+.0f} |",
        f"| Gemini cost | not reported | ${recon['gemini_cost']:.4f} | unverified |",
        "",
        "Three things this surfaces, none of which is visible without the check:",
        "",
        "1. **Gemini's console counts 24 more requests than the database holds**, about",
        "   5% of that provider's traffic. Those attempts reached Google and were not",
        "   persisted. This is the §7 known failure mode confirmed rather than assumed,",
        "   and it means the recorded Gemini spend is a floor.",
        "2. **`cost_usd` overstates DeepSeek by ~20%** because it charges all input at",
        f"   the cache-miss rate. Of {recon['ds_cache_hit'] + recon['ds_cache_miss']:,.0f}",
        f"   input tokens, {recon['ds_cache_hit']:,.0f} were prefix-cache hits at a rate",
        "   31× lower — expected, since 147 prompts share an identical 800-byte template",
        "   prefix. The cache-aware figure is shown above; the recorded column is left",
        "   uncorrected so the defect stays visible. The residual against the console is",
        "   unexplained and is not chased: `cost_usd` gates nothing.",
        "3. **DeepSeek's +3 requests and +603 tokens are the three config probes**, which",
        "   were issued before the freeze and never written to `response_cache`.",
        "",
        "## Prominence stratification",
        "",
    ]
    mapped = mapped_tickers()
    if mapped == 0:
        lines += [
            "**Not computed.** `scripts/lei_ticker.csv` carries no mapped tickers, so no",
            "market-cap stratum exists. §12.1's trend test is pre-registered and remains",
            "so; it is reported here as not run rather than removed.",
            "",
            "Independently of the mapping, the trend is bounded by the frame: 107 of 147",
            "filings are FY2025, and Gemini abstains on all of them deterministically, so",
            "the trend is estimable only on the ~40 pre-FY2025 issuers — which are also,",
            "by construction, the delisted ones lacking a current market cap. Filing year",
            "and market cap are confounded through delisting.",
        ]
    else:
        lines.append(f"{mapped} of 147 LEIs mapped; see `scripts/lei_ticker.csv`.")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str]) -> int:
    eval_sha = argv[1] if len(argv) > 1 else "UNKNOWN"
    corpus = sqlite3.connect(CORPUS_DB)
    corpus.row_factory = sqlite3.Row
    responses = sqlite3.connect(RESPONSES_DB)
    responses.row_factory = sqlite3.Row
    try:
        gold = load_gold(corpus)
        meta = load_meta(corpus)
        total_filings = int(
            corpus.execute("SELECT COUNT(*) FROM filing").fetchone()[0]
        )
        g7 = run_g7(responses, gold)
        scored = score_calls(responses, gold)
        replay = replay_disagreement(responses, meta)
        # COUNT(DISTINCT lei) WHERE http_status=200 measures "issuers with at least
        # one success ever", which silently absorbs a primary-pass dropout that the
        # replay later recovered. Report calls, not issuers.
        availability = {}
        for r in responses.execute(
            "SELECT provider, SUM(CASE WHEN http_status = 200 THEN 1 ELSE 0 END) ok, "
            "COUNT(*) n FROM response_cache GROUP BY provider"
        ):
            provider = str(r["provider"])
            stranded = int(
                responses.execute(
                    "SELECT COUNT(DISTINCT lei) FROM response_cache WHERE provider = ? "
                    "AND lei NOT IN (SELECT lei FROM response_cache WHERE provider = ? "
                    "AND http_status = 200)",
                    (provider, provider),
                ).fetchone()[0]
            )
            availability[provider] = (int(r["ok"]), int(r["n"]), stranded)
        recon = reconcile(responses)
    finally:
        corpus.close()
        responses.close()

    G7_PATH.parent.mkdir(parents=True, exist_ok=True)
    G7_PATH.write_text(g7_report(g7, eval_sha), encoding="utf-8")
    if g7.clause12_failures or g7.clause3_failures:
        sys.stderr.write(
            f"G7 FAIL; no closed-book number computed. See {G7_PATH}.\n"
        )
        return 1
    CLOSED_BOOK_PATH.write_text(
        closed_book_report(scored, replay, meta, availability, recon, eval_sha),
        encoding="utf-8",
    )
    sys.stdout.write(
        f"G7 PASS over {g7.rows} rows | scored {len(scored)} cell-calls | "
        f"wrote {G7_PATH}, {CLOSED_BOOK_PATH}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))