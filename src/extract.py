"""Arm B: closed-book extraction. Issuer name and fiscal year only, no document.

EVAL.md 12 is frozen at commit f6b6a6e and pins the prompt, both model strings,
both generation configs, the date-substitution rule and the pricing used here.
This module refuses to run if the prompt file has drifted from that freeze.

No document bytes are read, constructed or sent. The only per-issuer inputs are
`filing.name` and `filing.fy_end`, which is what makes G7 assertable over the
persisted request bodies rather than merely asserted in prose.

    uv run python -m src.extract            # full frame, 147 issuers x 2 models
    uv run python -m src.extract --limit 5  # smoke subset, recorded as such
    uv run python -m src.extract --replay   # second pass for test_temperature_zero_replay
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final  # model output is arbitrary JSON; typed at the parse boundary

from src.pilot_coverage import FIELDS
from src.providers import ADAPTERS, Adapter, ProviderResponse, call
from src.normalise import ValueParseError, parse_model_value

CORPUS_DB: Final[Path] = Path("data/corpus.sqlite")
RESPONSES_DB: Final[Path] = Path("data/responses.sqlite")
TEMPLATE_PATH: Final[Path] = Path(__file__).resolve().parent / "prompt_template.txt"

# EVAL.md 12.3, frozen 2026-08-28 at commit f6b6a6e. Both checks, not one: a
# corrupted constant is still a valid str, and the guard that worked in
# Milestone 9 was the length, not reading the string (DEVLOG, Phase 2).
PROMPT_SHA: Final[str] = "4eb0b95ab9651a8e7f8f77c542ccd6e76809c16f80b01217b0cf3d78da72eb5e"
PROMPT_BYTES: Final[int] = 830

# EVAL.md 12.2. Request strings, not checkpoint labels: `deepseek-v4-flash-0731`
# is a model *version* and is rejected by the API. Served identity is read back
# per response, because both of these are floating aliases.
MODELS: Final[tuple[tuple[str, str], ...]] = (
    ("gemini", "gemini-3.7-flash"),
    ("deepseek", "deepseek-v4-flash"),
)

# EVAL.md 12.3. The filing's own facts carry a period ending 2031-01-02, so
# last_end_date is 2031-01-01; the true period end is 2022-12-31 (see the
# 2026-08-28 amendment to EVAL.md 10). Enumerated here so the rule is a rule.
FY_END_SUBSTITUTIONS: Final[dict[str, str]] = {
    "743700AL68PUX6JMS644": "2022-12-31",
}

CURRENCY_KEY: Final[str] = "currency"
FIELD_KEYS: Final[tuple[str, ...]] = tuple(spec.field for spec in FIELDS)
_ISO4217: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z]{3}$")

# EVAL.md 12.2, retrieved 2026-08-28. USD per token.
PRICING: Final[dict[str, dict[str, float]]] = {
    "gemini": {"in": 0.75e-6, "out": 3.75e-6},
    "deepseek_offpeak": {"in": 0.22e-6, "out": 0.66e-6},
    "deepseek_peak": {"in": 0.44e-6, "out": 1.32e-6},
}
# Mon-Fri 01:00-04:00 and 06:00-10:00 UTC. Weekends are entirely off-peak, which
# is why the run is scheduled for one: single band, no boundary logic needed.
PEAK_HOURS_UTC: Final[frozenset[int]] = frozenset({1, 2, 3, 6, 7, 8, 9})

DDL: Final[str] = """
CREATE TABLE IF NOT EXISTS response_cache (
    provider TEXT, model TEXT, prompt_sha TEXT, lei TEXT,
    request_body TEXT,
    raw_response TEXT,
    prompt_tokens INTEGER, completion_tokens INTEGER, reasoning_tokens INTEGER,
    latency_ms INTEGER, cost_usd REAL, http_status INTEGER, error TEXT,
    served_identity TEXT, finish_reason TEXT, price_band TEXT,
    created_at TEXT,
    PRIMARY KEY (provider, model, prompt_sha, lei, created_at)
);
CREATE TABLE IF NOT EXISTS extraction (
    provider TEXT, model TEXT, lei TEXT, field TEXT,
    value TEXT, unit TEXT, is_abstention INTEGER, parse_error TEXT,
    PRIMARY KEY (provider, model, lei, field)
);
"""


class PromptDriftError(RuntimeError):
    """The prompt file no longer matches the sha frozen in EVAL.md 12.3."""


class ReasoningNotDisabledError(RuntimeError):
    """A provider returned reasoning tokens despite the 12.2 pin."""


@dataclass(frozen=True)
class Issuer:
    lei: str
    name: str
    fy_end: str


def load_prompt(path: Path = TEMPLATE_PATH) -> str:
    """Read and pin the template. Refuses on any drift (sec 7 test 3)."""
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if len(data) != PROMPT_BYTES or sha != PROMPT_SHA:
        msg = (
            f"{path}: {len(data)} bytes sha256={sha}; "
            f"EVAL.md 12.3 pins {PROMPT_BYTES} bytes sha256={PROMPT_SHA}"
        )
        raise PromptDriftError(msg)
    return data.decode("utf-8")


def load_issuers(conn: sqlite3.Connection, limit: int | None = None) -> list[Issuer]:
    """Every indexed filing, LEI-ascending. Issuers with no gold cell are still
    called: making the call set a function of gold would leave no way to tell
    whether an issuer was dropped before or after its answers were visible."""
    rows = conn.execute("SELECT lei, name, fy_end FROM filing ORDER BY lei").fetchall()
    issuers = [
        Issuer(
            lei=str(r["lei"]),
            name=str(r["name"]),
            fy_end=FY_END_SUBSTITUTIONS.get(str(r["lei"]), str(r["fy_end"])),
        )
        for r in rows
    ]
    return issuers if limit is None else issuers[:limit]


def render(template: str, issuer: Issuer) -> str:
    return template.replace("{issuer_name}", issuer.name).replace(
        "{fy_end}", issuer.fy_end
    )


def price_band(provider: str, when: datetime) -> str:
    if provider != "deepseek":
        return "standard"
    peak = when.weekday() < 5 and when.hour in PEAK_HOURS_UTC
    return "peak" if peak else "offpeak"


def cost_usd(provider: str, band: str, prompt_tokens: int, completion_tokens: int) -> float:
    key = provider if provider == "gemini" else f"deepseek_{band}"
    rates = PRICING[key]
    return prompt_tokens * rates["in"] + completion_tokens * rates["out"]


def open_responses(path: Path = RESPONSES_DB) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(DDL)
    return conn


def valid_currency(raw: Any) -> str | None:
    """ISO 4217 alpha code, or None. Shape-checked rather than list-checked: the
    frame is 828/828 iso4217:EUR, so a well-formed non-EUR code is a substantive
    model error that value_correct will catch, not an unhandled case."""
    if not isinstance(raw, str) or not _ISO4217.match(raw.strip()):
        return None
    return raw.strip()


def parse_payload(text: str | None) -> tuple[str | None, dict[str, Any], str | None]:
    """Split the model's reply into (currency, figures, fatal_error).

    A fatal error applies to all six cells: unreadable JSON, a non-object, or a
    missing/malformed currency. Currency is fatal because `units_match` returns
    False on a missing unit, so without it every cell would score incorrect with
    no parse_error -- 0.000 accuracy, flat across strata, indistinguishable from
    a clean null. That is the failure the seventh key exists to prevent.
    """
    if text is None or not text.strip():
        return None, {}, "empty response"
    try:
        doc: Any = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, {}, f"invalid JSON: {exc}"
    if not isinstance(doc, dict):
        return None, {}, f"JSON is {type(doc).__name__}, not an object"
    currency = valid_currency(doc.get(CURRENCY_KEY))
    if currency is None:
        return None, doc, f"missing or malformed currency: {doc.get(CURRENCY_KEY)!r}"
    return currency, doc, None


def cells(
    doc: dict[str, Any], currency: str | None, fatal: str | None
) -> list[tuple[str, str | None, str | None, int, str | None]]:
    """One row per field: (field, value, unit, is_abstention, parse_error).

    EVAL.md 12.4. Absent key and JSON null are different events and are not
    collapsed: one is a malformed reply, the other is the abstention that 5.6
    makes a reported endpoint.
    """
    out: list[tuple[str, str | None, str | None, int, str | None]] = []
    for field in FIELD_KEYS:
        if fatal is not None:
            out.append((field, None, None, 0, fatal))
        elif field not in doc:
            out.append((field, None, None, 0, "key absent from response"))
        elif doc[field] is None:
            out.append((field, None, currency, 1, None))
        elif not isinstance(doc[field], str):
            out.append(
                (field, None, currency, 0, f"value is {type(doc[field]).__name__}, not a string")
            )
        else:
            raw = str(doc[field])
            try:
                parse_model_value(raw)
            except ValueParseError as exc:
                out.append((field, raw, currency, 0, str(exc)))
            else:
                out.append((field, raw, currency, 0, None))
    return out


def persist(
    conn: sqlite3.Connection,
    provider: str,
    model: str,
    issuer: Issuer,
    attempts: Sequence[Any],
    parsed: ProviderResponse | None,
    band: str,
) -> None:
    now = datetime.now(timezone.utc)
    for i, attempt in enumerate(attempts):
        # Only the successful attempt carries usage; a failed one still gets a
        # row, with latency and status, so spend is not undercounted and a
        # timeout does not look like a network problem (sec 7 test 8).
        final = parsed if (parsed is not None and i == len(attempts) - 1) else None
        p_tok = 0 if final is None else final.prompt_tokens
        c_tok = 0 if final is None else final.completion_tokens
        r_tok = 0 if final is None else final.reasoning_tokens
        conn.execute(
            "INSERT OR REPLACE INTO response_cache (provider, model, prompt_sha, "
            "lei, request_body, raw_response, prompt_tokens, completion_tokens, "
            "reasoning_tokens, latency_ms, cost_usd, http_status, error, "
            "served_identity, finish_reason, price_band, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                provider,
                model,
                PROMPT_SHA,
                issuer.lei,
                attempt.request_body,
                attempt.raw_response,
                p_tok,
                c_tok,
                r_tok,
                attempt.latency_ms,
                # Gemini bills thinking tokens at the output rate (docs,
                # 2026-08-29), so thoughts must be charged or spend is understated.
                cost_usd(provider, band, p_tok, c_tok + r_tok),
                attempt.http_status,
                attempt.error,
                None if final is None else final.served_identity,
                None if final is None else final.finish_reason,
                band,
                f"{now.isoformat(timespec='microseconds')}+{i}",
            ),
        )
    conn.commit()


def run(
    corpus: sqlite3.Connection,
    responses: sqlite3.Connection,
    template: str,
    keys: dict[str, str],
    limit: int | None,
    write_extraction: bool,
) -> int:
    issuers = load_issuers(corpus, limit)
    failures = 0
    for issuer in issuers:
        prompt = render(template, issuer)
        for provider, model in MODELS:
            adapter: Adapter = ADAPTERS[provider]
            band = price_band(provider, datetime.now(timezone.utc))
            attempts = call(adapter, model, prompt, keys[provider])
            last = attempts[-1]
            parsed: ProviderResponse | None = None
            if last.http_status == 200 and last.error is None:
                parsed = adapter.parse_response(last.raw_response)
                if provider == "deepseek" and parsed.reasoning_tokens != 0:
                    # DeepSeek *can* disable thinking and 12.2 pins it off, so a
                    # non-zero count here means a provider default moved under a
                    # floating alias. Gemini 3 Flash has no full disable and is
                    # expected to be non-zero; it is recorded, not asserted.
                    msg = (
                        f"{provider}/{model} returned {parsed.reasoning_tokens} "
                        "reasoning tokens despite thinking disabled; a provider "
                        "default changed. Stop and amend before continuing."
                    )
                    raise ReasoningNotDisabledError(msg)
            persist(responses, provider, model, issuer, attempts, parsed, band)

            if parsed is None:
                failures += 1
                sys.stderr.write(
                    f"{issuer.lei} {provider}: {last.error or 'no response'}\n"
                )
                continue
            if write_extraction:
                currency, doc, fatal = parse_payload(parsed.text)
                for field, value, unit, abstained, err in cells(doc, currency, fatal):
                    responses.execute(
                        "INSERT OR REPLACE INTO extraction (provider, model, lei, "
                        "field, value, unit, is_abstention, parse_error) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (provider, model, issuer.lei, field, value, unit, abstained, err),
                    )
                responses.commit()
        sys.stdout.write(f"called {issuer.lei} {issuer.name}\n")
    return failures


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None, help="smoke subset size")
    parser.add_argument(
        "--replay",
        action="store_true",
        help="second pass; writes response_cache rows only, leaves extraction intact",
    )
    args = parser.parse_args(argv[1:])

    import os

    keys = {"gemini": os.environ.get("GEMINI_API_KEY", ""),
            "deepseek": os.environ.get("DEEPSEEK_API_KEY", "")}
    missing = [k for k, v in keys.items() if not v]
    if missing:
        sys.stderr.write(f"missing API key(s): {', '.join(missing)}\n")
        return 2

    template = load_prompt()
    corpus = sqlite3.connect(CORPUS_DB)
    corpus.row_factory = sqlite3.Row
    responses = open_responses()
    try:
        failures = run(
            corpus, responses, template, keys, args.limit, write_extraction=not args.replay
        )
    finally:
        corpus.close()
        responses.close()
    sys.stdout.write(f"failed calls: {failures}\n")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))