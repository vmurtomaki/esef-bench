"""Phase 5 sec 7. Certifies the Arm B run that has already happened.

G7 is the load-bearing assertion here and is Arm B's analogue of G2: it is what
makes the closed-book claim credible rather than assumed. It runs over every row
of response_cache, not a sample.

Nothing here makes a network call. Tests that need data/responses.sqlite skip
when it is absent (data/ is gitignored and regenerable by `uv run python -m
src.extract`); test_run_is_complete is what turns a partial run into a visible
failure rather than a silent pass.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from src.extract import (
    DDL,
    FY_END_SUBSTITUTIONS,
    PROMPT_BYTES,
    PROMPT_SHA,
    TEMPLATE_PATH,
    PromptDriftError,
    cells,
    load_prompt,
    parse_payload,
)
from src.providers import ADAPTERS

ROOT = Path(__file__).resolve().parents[1]
RESPONSES_DB = ROOT / "data" / "responses.sqlite"
CORPUS_DB = ROOT / "data" / "corpus.sqlite"
REDACTED_DIR = ROOT / "data" / "redacted"
FIXTURES = ROOT / "tests" / "fixtures"

# EVAL.md 12.1. 147 indexed issuers; Gemini lost SRV Yhtioe to an exhausted
# 503 retry, so its filing-level availability is 146/147.
EXPECTED_ISSUERS = 147
EXPECTED_CELLS = {"deepseek": 882, "gemini": 876}

# The 20 pilot issuers, from data/packages directory names at the G1 commit.
# G7 clause 3 is scoped to these because Arm A fetched json-only: filing.xhtml_path
# is empty on all 147 rows and no redacted XHTML exists for the other 127.
PILOT_LEIS: tuple[str, ...] = (
    "2138001CNF45JP5XZK38", "2138007FRMWVPUDCMA45", "213800D9O7FUQDH83V62",
    "213800EC6PW5VU4J9U64", "213800F2MJ5Z2TAQ1726", "213800SB6EOB8SSK9W63",
    "48510000I3W254YEMG75", "52990007AXNSS4PNX352", "5299000J2N45DDNE4Y28",
    "529900B52V1TUMW7FS54", "529900C4P88APHFZ5H47", "529900M13GM4VSTE6W80",
    "5493000M6TVS2X0KWC97", "5493000SDCOXVGZDWK18", "5493002B0GOVF42KWX33",
    "5493007050SJVMXN6L29", "5493009GY1X8GQ66AM14", "5493009YRUJJDCFF0R80",
    "549300A0JPRWG1KI7U06", "549300EF0CDEQZBMA096",
)

# Tokens that cannot occur in a closed-book request body.
XBRL_TOKENS: tuple[str, ...] = (
    "data-nid", "ifrs-full", "xbrli", "xbrldi", "ix:", "contextRef", "unitRef",
)

# sec 6 / sec 7 test 2. DeepSeek keys are sk- prefixed; Google keys observed at
# 39 chars with an AIza prefix. Both patterns are checked, plus the live values.
KEY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"AIza[A-Za-z0-9_-]{30,}"),
)

needs_db = pytest.mark.skipif(
    not RESPONSES_DB.exists(), reason="no data/responses.sqlite; run src.extract"
)


def responses() -> sqlite3.Connection:
    conn = sqlite3.connect(RESPONSES_DB)
    conn.row_factory = sqlite3.Row
    return conn


def gold_numeric_strings() -> dict[str, set[str]]:
    """Per-issuer set of gold values as digit strings, for G7 clause 2."""
    conn = sqlite3.connect(CORPUS_DB)
    conn.row_factory = sqlite3.Row
    try:
        out: dict[str, set[str]] = {}
        for row in conn.execute("SELECT lei, value FROM fact_pilot"):
            digits = str(abs(int(float(str(row["value"])))))
            if len(digits) >= 6:
                out.setdefault(str(row["lei"]), set()).add(digits)
        return out
    finally:
        conn.close()


def request_bodies() -> Iterator[tuple[str, str, str]]:
    conn = responses()
    try:
        for row in conn.execute(
            "SELECT provider, lei, request_body FROM response_cache"
        ):
            yield str(row["provider"]), str(row["lei"]), str(row["request_body"])
    finally:
        conn.close()


# ------------------------------------------------------------------ completeness

@needs_db
def test_run_is_complete() -> None:
    """A partial run must fail visibly rather than produce a smaller denominator."""
    conn = responses()
    try:
        leis = int(
            conn.execute("SELECT COUNT(DISTINCT lei) FROM response_cache").fetchone()[0]
        )
        per_provider = {
            str(r["provider"]): int(r["n"])
            for r in conn.execute(
                "SELECT provider, COUNT(*) n FROM extraction GROUP BY provider"
            )
        }
    finally:
        conn.close()
    assert leis == EXPECTED_ISSUERS, f"{leis} issuers called, expected {EXPECTED_ISSUERS}"
    assert per_provider == EXPECTED_CELLS, per_provider


@needs_db
def test_single_prompt_sha_across_run() -> None:
    """One prompt version, per sec 6. Two shas means the template moved mid-run."""
    conn = responses()
    try:
        shas = [str(r[0]) for r in conn.execute(
            "SELECT DISTINCT prompt_sha FROM response_cache"
        )]
    finally:
        conn.close()
    assert shas == [PROMPT_SHA], shas


# ------------------------------------------------------------------ G7

@needs_db
def test_no_document_bytes_in_request() -> None:
    """G7 clauses 1 and 2, over every persisted request body."""
    gold = gold_numeric_strings()
    failures: list[str] = []
    n = 0
    for provider, lei, body in request_bodies():
        n += 1
        for token in XBRL_TOKENS:
            if token in body:
                failures.append(f"{lei} {provider}: token {token!r}")
        for value in gold.get(lei, set()):
            if value in body:
                failures.append(f"{lei} {provider}: gold value {value}")
    assert n > 0, "no request bodies to assert over"
    assert failures == [], failures[:20]


@needs_db
def test_no_redacted_substring_in_request() -> None:
    """G7 clause 3, scoped to the 20 pilot issuers.

    Arm A fetched json-only (EVAL.md 11.11), so no redacted XHTML exists for the
    other 127 frame members. The scope is asserted rather than assumed: if the
    redacted corpus is not present, this is a skip, not a pass.
    """
    docs = {
        p.stem: p.read_text(encoding="utf-8", errors="replace")
        for p in sorted(REDACTED_DIR.glob("*.xhtml"))
    }
    if len(docs) != 20:
        pytest.skip(f"redacted corpus has {len(docs)} documents, not 20")
    assert set(docs) <= set(PILOT_LEIS)
    failures: list[str] = []
    checked = 0
    for provider, lei, body in request_bodies():
        doc = docs.get(lei)
        if doc is None:
            continue
        checked += 1
        for i in range(len(body) - 40):
            if body[i : i + 40] in doc:
                failures.append(f"{lei} {provider}: 40-char run at offset {i}")
                break
    assert checked > 0, "no pilot issuers in response_cache"
    assert failures == [], failures[:20]


# ------------------------------------------------------------------ key hygiene

@needs_db
def test_no_api_key_persisted() -> None:
    """sec 6: neither key, nor any key-shaped string, in any column of any table."""
    conn = responses()
    try:
        tables = [
            str(r["name"])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        ]
        hits: list[str] = []
        for table in tables:
            cols = [str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})")]
            for row in conn.execute(f"SELECT * FROM {table}"):  # noqa: S608 - table from sqlite_master
                for col in cols:
                    value = row[col]
                    if not isinstance(value, str):
                        continue
                    for pattern in KEY_PATTERNS:
                        found = pattern.search(value)
                        if found:
                            hits.append(f"{table}.{col}: {found.group()[:8]}...")
    finally:
        conn.close()
    assert hits == [], hits[:20]


# ------------------------------------------------------------------ prompt pin

def test_prompt_version_pinned() -> None:
    """sec 7 test 3. Byte length and sha, not one or the other: a corrupted
    constant is still a valid str (DEVLOG Milestone 9)."""
    data = TEMPLATE_PATH.read_bytes()
    assert len(data) == PROMPT_BYTES
    assert data[:3] != b"\xef\xbb\xbf", "BOM would change the sha"
    assert b"\r" not in data, "CRLF would change the sha"
    assert "{issuer_name}" in load_prompt()
    assert "{fy_end}" in load_prompt()


def test_prompt_drift_refuses(tmp_path: Path) -> None:
    drifted = tmp_path / "prompt.txt"
    drifted.write_bytes(TEMPLATE_PATH.read_bytes() + b" ")
    with pytest.raises(PromptDriftError):
        load_prompt(drifted)


# ------------------------------------------------------------------ adapters

def test_same_prompt_reaches_both_providers() -> None:
    """sec 7 test 4. The envelope difference must not become a prompt difference."""
    prompt = 'Huhtam\u00e4ki Oyj \u2014 fiscal year ending 2025-12-31 "quoted"'
    _, _, gemini_body = ADAPTERS["gemini"].build_request("m", prompt, "KEY")
    _, _, deepseek_body = ADAPTERS["deepseek"].build_request("m", prompt, "KEY")
    gemini_text = json.loads(gemini_body)["contents"][0]["parts"][0]["text"]
    deepseek_text = json.loads(deepseek_body)["messages"][0]["content"]
    assert gemini_text == deepseek_text == prompt
    # ensure_ascii=False, or the two APIs receive different bytes for the same string.
    assert "Huhtam\u00e4ki" in gemini_body
    assert "Huhtam\u00e4ki" in deepseek_body


def test_no_key_in_url_or_body() -> None:
    for name in ("gemini", "deepseek"):
        url, headers, body = ADAPTERS[name].build_request("m", "prompt", "SECRETKEY")
        assert "SECRETKEY" not in url
        assert "SECRETKEY" not in body
        assert any("SECRETKEY" in v for v in headers.values())


@pytest.mark.parametrize("provider", ["gemini", "deepseek"])
def test_provider_response_parsing(provider: str) -> None:
    """sec 7 test 5. Recorded real responses, captured from the first live call,
    not hand-written from recall of the schema."""
    path = FIXTURES / f"{provider}_response.json"
    if not path.exists():
        pytest.skip(f"missing fixture {path}")
    parsed = ADAPTERS[provider].parse_response(path.read_text(encoding="utf-8"))
    assert parsed.text is not None
    assert parsed.prompt_tokens > 0
    assert parsed.completion_tokens > 0
    assert parsed.served_identity is not None
    assert parsed.finish_reason is not None


def test_absent_token_counts_read_as_zero() -> None:
    """Both providers omit a count rather than sending 0 when reasoning is off."""
    gemini = ADAPTERS["gemini"].parse_response(json.dumps({
        "candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 1},
        "modelVersion": "m",
    }))
    assert gemini.reasoning_tokens == 0
    deepseek = ADAPTERS["deepseek"].parse_response(json.dumps({
        "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        "system_fingerprint": "fp",
    }))
    assert deepseek.reasoning_tokens == 0


def test_blocked_response_is_not_an_abstention() -> None:
    """A prompt-level block yields no candidate; it must not read as content."""
    parsed = ADAPTERS["gemini"].parse_response(json.dumps({
        "promptFeedback": {"blockReason": "RECITATION"},
        "usageMetadata": {"promptTokenCount": 200},
        "modelVersion": "m",
    }))
    assert parsed.text is None
    assert parsed.finish_reason == "RECITATION"


# ------------------------------------------------------------------ payload rules

def test_abstention_recorded_separately() -> None:
    """sec 7 test 7. Abstention and parse_error are different events and the two
    counts stay separable (EVAL.md 2.5, 5.6)."""
    payload = json.dumps({
        "currency": "EUR",
        "revenue": None,
        "profit_loss": "1,234",
        "assets": "1500000.0",
        "equity": None,
        "liabilities": "1000000",
        "cash_and_cash_equivalents": "1.2e9",
    })
    currency, doc, fatal = parse_payload(payload)
    assert fatal is None
    rows = {r[0]: r for r in cells(doc, currency, fatal)}
    assert rows["revenue"][3] == 1 and rows["revenue"][4] is None
    assert rows["equity"][3] == 1
    # grouping separators and exponent notation are parse errors, not abstentions
    assert rows["profit_loss"][3] == 0 and rows["profit_loss"][4] is not None
    assert rows["cash_and_cash_equivalents"][4] is not None
    assert rows["assets"][4] is None and rows["assets"][3] == 0
    assert sum(r[3] for r in rows.values()) == 2
    assert sum(1 for r in rows.values() if r[4] is not None) == 2


def test_missing_key_is_not_an_abstention() -> None:
    currency, doc, fatal = parse_payload(json.dumps({"currency": "EUR", "revenue": "1.0"}))
    rows = {r[0]: r for r in cells(doc, currency, fatal)}
    assert rows["assets"][3] == 0
    assert rows["assets"][4] == "key absent from response"


def test_missing_currency_is_fatal_for_all_six() -> None:
    """Without a unit, units_match returns False and every cell scores incorrect
    with no parse_error -- a clean-looking 0.000 indistinguishable from a null."""
    for payload in ('{"revenue": "1.0"}', '{"currency": "euros", "revenue": "1.0"}'):
        currency, doc, fatal = parse_payload(payload)
        assert currency is None and fatal is not None
        assert all(r[4] is not None for r in cells(doc, currency, fatal))


def test_truncated_json_is_a_parse_error_for_all_six() -> None:
    """The two observed MAX_TOKENS responses cut off mid-object after the
    currency key; no partial value may leak into a cell."""
    currency, doc, fatal = parse_payload('{\n  "currency": "EUR",\n  "revenue')
    assert fatal is not None
    rows = cells(doc, currency, fatal)
    assert all(r[1] is None and r[3] == 0 and r[4] is not None for r in rows)


# ------------------------------------------------------------------ run integrity

@needs_db
def test_failed_call_is_recorded() -> None:
    """sec 7 test 8. A non-200 still writes a row with latency, status and error.
    On timeout the client abandons while the provider may already have billed, so
    a dropped attempt undercounts spend and looks like a network problem."""
    conn = responses()
    try:
        rows = list(conn.execute(
            "SELECT provider, lei, http_status, latency_ms, error FROM response_cache "
            "WHERE http_status IS NOT 200 OR error IS NOT NULL"
        ))
    finally:
        conn.close()
    if not rows:
        pytest.skip("no failed calls in this run")
    for row in rows:
        assert row["error"] is not None
        assert int(row["latency_ms"]) >= 0
        assert row["http_status"] is None or int(row["http_status"]) != 200


@needs_db
def test_deepseek_reasoning_stayed_disabled() -> None:
    """EVAL.md 12.2 pins DeepSeek thinking off and it honours the pin. Gemini 3
    Flash has no full disable and is expected non-zero; it is recorded, not
    asserted."""
    conn = responses()
    try:
        worst = conn.execute(
            "SELECT MAX(reasoning_tokens) FROM response_cache WHERE provider='deepseek'"
        ).fetchone()[0]
    finally:
        conn.close()
    assert int(worst or 0) == 0


@needs_db
def test_temperature_zero_replay() -> None:
    """sec 7 test 6. Identical (provider, model, prompt_sha, lei) calls either
    agree, or the disagreement rate is measured and recorded rather than assumed
    away. Reports either way; it is a publishable number almost nobody reports.
    """
    conn = responses()
    try:
        rows = list(conn.execute(
            "SELECT provider, lei, raw_response FROM response_cache "
            "WHERE http_status = 200 ORDER BY provider, lei, created_at"
        ))
    finally:
        conn.close()
    grouped: dict[tuple[str, str], list[str]] = {}
    for row in rows:
        adapter = ADAPTERS[str(row["provider"])]
        parsed = adapter.parse_response(str(row["raw_response"]))
        grouped.setdefault(
            (str(row["provider"]), str(row["lei"])), []
        ).append("" if parsed.text is None else parsed.text)

    stats: dict[str, list[int]] = {"gemini": [0, 0], "deepseek": [0, 0]}
    for (provider, _lei), texts in grouped.items():
        if len(texts) < 2:
            continue
        stats[provider][1] += 1
        def canonical(text: str) -> str:
            # Truncated responses start with "{" but are not valid JSON (two
            # observed: reasoning consumed the shared 512-token cap). Compare
            # them as raw text rather than raising.
            try:
                return json.dumps(json.loads(text), sort_keys=True)
            except json.JSONDecodeError:
                return text

        normalised = {canonical(t) for t in texts}
        if len(normalised) > 1:
            stats[provider][0] += 1

    report = {
        p: f"{d}/{n} disagreed" for p, (d, n) in stats.items() if n
    }
    assert report, "no issuer was called twice; replay not exercised"
    print(f"\ntemperature-0 replay disagreement: {report}")
    for provider, (disagreed, n) in stats.items():
        if n:
            assert disagreed / n <= 1.0  # recorded, not gated


def test_ddl_is_idempotent(tmp_path: Path) -> None:
    """CREATE TABLE IF NOT EXISTS does not migrate. Applying DDL twice must be a
    no-op, and the column set must match what extract.py writes."""
    path = tmp_path / "r.sqlite"
    conn = sqlite3.connect(path)
    try:
        conn.executescript(DDL)
        conn.executescript(DDL)
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(response_cache)")}
    finally:
        conn.close()
    assert {"lei", "reasoning_tokens", "served_identity", "finish_reason",
            "price_band", "prompt_sha", "request_body"} <= cols
    assert "issuer_key" not in cols


def test_fy_end_substitution_is_enumerated() -> None:
    """EVAL.md 12.3 names the affected LEI. A silent second substitution would be
    an unrecorded change to the treatment variable."""
    assert FY_END_SUBSTITUTIONS == {"743700AL68PUX6JMS644": "2022-12-31"}


@needs_db
def test_no_future_fy_end_reached_a_request() -> None:
    """The corrupt 2031-01-01 anchor must not appear in any request body."""
    for _provider, _lei, body in request_bodies():
        assert "2031-01-01" not in body