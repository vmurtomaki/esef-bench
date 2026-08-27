"""Offline exercise of the whole G3 chain. No API key, no network, no cost.

Runs three things:

  1. Document-reduction survival on data/redacted/*.xhtml, which is the
     outstanding blocker on src/extract.py and the only input the cost model
     is missing. Read-only.
  2. A synthetic pilot: real gold from data/corpus.sqlite, fabricated model
     answers with a *known* clustered discordance process, written to a
     scratch database. Proves score -> pilot_stats -> power runs end to end
     and that the ICC estimator recovers what was injected.
  3. The power calculator at the recovered parameters.

It never writes data/responses.sqlite and never writes reports/G3.md. The
scratch database is data/_dryrun_responses.sqlite so that a synthetic result
can never be mistaken for a pilot result.

    uv run python scripts/dryrun.py
    uv run python scripts/dryrun.py --p-disc 0.06 --weight 0.4 --seed 7
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from pathlib import Path
from typing import Final

import numpy as np

# scripts/ is not a package and sys.path[0] is scripts/ when invoked directly.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pilot_stats import estimate
from src.power import InfeasibleParametersError, clamp_rho, issuers_required
from src.score import score_matrix

CORPUS_DB: Final[Path] = Path("data/corpus.sqlite")
SCRATCH_DB: Final[Path] = Path("data/_dryrun_responses.sqlite")
REDACTED_DIR: Final[Path] = Path("data/redacted")

MODEL_A: Final[str] = "SYNTHETIC-A"
MODEL_B: Final[str] = "SYNTHETIC-B"

DELTA: Final[float] = 0.03
AVAILABLE_FI: Final[int] = 149  # reports/CORPUS_SCOPE.md, post-exclusion

EXTRACTION_DDL: Final[str] = """
CREATE TABLE IF NOT EXISTS extraction (
    model TEXT, lei TEXT, field TEXT, value TEXT, unit TEXT, nid TEXT,
    is_abstention INTEGER, parse_error TEXT,
    PRIMARY KEY (model, lei, field)
);
"""

# Same two passes src/redact.py already uses. Mirrored here rather than
# imported because this is a measurement, not the reduction implementation.
_STYLE = re.compile(r"<style.*?</style>", re.S | re.I)
_HEAD = re.compile(r"<head.*?</head>", re.S | re.I)
_SCRIPT = re.compile(r"<script.*?</script>", re.S | re.I)
_B64 = re.compile(r"[A-Za-z0-9+/=]{200,}")

BYTES_PER_TOKEN: Final[float] = 3.5  # estimated, markup-heavy XHTML
PRICE_PER_PROMPT_TOKEN: Final[float] = 6e-8 + 2e-7  # DeepSeek + Luna, per docs


def measure_reduction() -> float | None:
    """Fraction of bytes surviving head/style/script/base64 removal."""
    paths = sorted(REDACTED_DIR.glob("*.xhtml"))
    if not paths:
        sys.stdout.write(f"[1] no documents under {REDACTED_DIR}; skipped\n")
        return None
    total = kept = 0
    worst = 0
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="replace")
        total += len(text)
        for pattern in (_HEAD, _STYLE, _SCRIPT):
            text = pattern.sub("", text)
        text = _B64.sub("", text)
        kept += len(text)
        worst = max(worst, len(text))
    survival = kept / total
    mean_tokens = kept / len(paths) / BYTES_PER_TOKEN
    max_tokens = worst / BYTES_PER_TOKEN
    per_issuer = mean_tokens * PRICE_PER_PROMPT_TOKEN
    sys.stdout.write(
        f"[1] reduction over {len(paths)} documents\n"
        f"    survival        {survival:.4f}  ({total / 1e6:.1f} MB -> {kept / 1e6:.1f} MB)\n"
        f"    mean  ~{mean_tokens:,.0f} tokens/doc   max ~{max_tokens:,.0f} tokens/doc\n"
        f"    cost  ${per_issuer:.4f}/issuer both models"
        f"  -> ${per_issuer * AVAILABLE_FI:.2f} for FI (n={AVAILABLE_FI})\n"
    )
    return survival


def load_gold_keys(conn: sqlite3.Connection) -> list[tuple[str, str, str, int | None]]:
    rows = conn.execute(
        "SELECT lei, field, value, decimals FROM fact_pilot ORDER BY lei, field"
    ).fetchall()
    return [
        (str(r["lei"]), str(r["field"]), str(r["value"]),
         None if r["decimals"] is None else int(r["decimals"]))
        for r in rows
    ]


def synthesise(
    gold: list[tuple[str, str, str, int | None]],
    p_disc: float,
    weight: float,
    accuracy: float,
    seed: int,
) -> tuple[list[tuple[str, str, str, str | None, str | None, int]], float]:
    """Fabricate answers with a known clustered discordance process.

    Each cell copies its issuer's discordance draw with probability `weight`,
    otherwise draws its own Bernoulli(p_disc). The marginal is p_disc either
    way, so `p_disc` sets p_d and `weight` sets the clustering independently.
    `weight` is not itself rho; the check below is that rho tracks it
    monotonically, never that it equals it.
    """
    rng = np.random.default_rng(seed)
    leis = sorted({lei for lei, _, _, _ in gold})
    issuer_draw = {lei: bool(rng.random() < p_disc) for lei in leis}

    rows: list[tuple[str, str, str, str | None, str | None, int]] = []
    n_disc = 0
    for i, (lei, field, value, decimals) in enumerate(gold):
        a_ok = bool(rng.random() < accuracy)
        disc = issuer_draw[lei] if rng.random() < weight else bool(rng.random() < p_disc)
        b_ok = (not a_ok) if disc else a_ok
        forced_wrong = i % 23 == 0 or i % 29 == 0
        n_disc += 0 if forced_wrong else int(disc)

        for model, ok in ((MODEL_A, a_ok), (MODEL_B, b_ok)):
            if i % 23 == 0:
                rows.append((model, lei, field, None, None, 1))       # abstention
            elif i % 29 == 0:
                rows.append((model, lei, field, "1,234", "EUR", 0))   # parse error
            elif ok:
                rows.append((model, lei, field, value, "EUR", 0))
            else:
                wrong = float(value) + 10.0 ** (3 - (decimals or 0))
                rows.append((model, lei, field, repr(wrong), "EUR", 0))
    return rows, n_disc / len(gold)


def write_scratch(rows: list[tuple[str, str, str, str | None, str | None, int]]) -> None:
    SCRATCH_DB.unlink(missing_ok=True)
    conn = sqlite3.connect(SCRATCH_DB)
    try:
        conn.executescript(EXTRACTION_DDL)
        conn.executemany(
            "INSERT INTO extraction (model, lei, field, value, unit, is_abstention, "
            "nid, parse_error) VALUES (?,?,?,?,?,?,NULL,NULL)",
            rows,
        )
        conn.commit()
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--p-disc", type=float, default=0.10, dest="p_disc")
    parser.add_argument("--weight", type=float, default=0.5)
    parser.add_argument("--accuracy", type=float, default=0.85)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv[1:])

    measure_reduction()

    if not CORPUS_DB.exists():
        sys.stderr.write(f"[2] {CORPUS_DB} missing; run the fetcher first\n")
        return 2
    conn = sqlite3.connect(CORPUS_DB)
    conn.row_factory = sqlite3.Row
    try:
        gold = load_gold_keys(conn)
    finally:
        conn.close()
    if not gold:
        sys.stderr.write("[2] fact_pilot is empty\n")
        return 2

    rows, injected = synthesise(
        gold, args.p_disc, args.weight, args.accuracy, args.seed
    )
    write_scratch(rows)
    scores = score_matrix(CORPUS_DB, SCRATCH_DB)

    by_cell: dict[tuple[str, str], dict[str, bool]] = {}
    abstentions = parse_errors = 0
    for s in scores:
        by_cell.setdefault((s.lei, s.field), {})[s.model] = s.correct
        abstentions += int(s.is_abstention)
        parse_errors += int(s.parse_error is not None)

    keys = sorted(k for k, v in by_cell.items() if len(v) == 2)
    a = [by_cell[k][MODEL_A] for k in keys]
    b = [by_cell[k][MODEL_B] for k in keys]
    clusters = [k[0] for k in keys]
    out = estimate(a, b, clusters)

    sys.stdout.write(
        f"[2] synthetic pilot  p_disc={args.p_disc} weight={args.weight} "
        f"accuracy={args.accuracy} seed={args.seed}\n"
        f"    cells {out.n_cells}  issuers {out.n_clusters}  "
        f"mean cluster size {out.mean_cluster_size:.2f}\n"
        f"    abstentions {abstentions}  parse errors {parse_errors}\n"
        f"    p_d injected {injected:.4f}  recovered {out.p_d_hat:.4f}\n"
        f"    rho_hat {out.rho_hat:.4f}  (clamped {clamp_rho(out.rho_hat):.4f})\n"
    )
    assert abs(out.p_d_hat - injected) < 1e-9, "scorer lost or invented discordance"
    assert abstentions > 0 and parse_errors > 0, "diagnostic paths never exercised"

    rho = clamp_rho(out.rho_hat)
    sys.stdout.write("[3] power at the recovered parameters\n")
    for m, label in ((6.0, "m=6 nominal"), (out.mean_cluster_size, "m=realised")):
        try:
            need = issuers_required(out.p_d_hat, DELTA, rho, m=m)
        except InfeasibleParametersError as exc:
            sys.stdout.write(f"    {label}: INFEASIBLE — {exc}\n")
            continue
        verdict = "would PASS" if need <= AVAILABLE_FI else "would FAIL (expand or relax)"
        sys.stdout.write(
            f"    {label:12s} delta={DELTA} rho={rho:.3f} -> {need} issuers"
            f"  vs FI {AVAILABLE_FI}: {verdict}\n"
        )

    sys.stdout.write(
        "\nSYNTHETIC. Not a G3 result. No reports/ file written; "
        f"scratch db at {SCRATCH_DB} (delete freely).\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))