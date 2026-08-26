"""Corpus scope counting and content-hash-pinned retrieval of ESEF filings."""

from __future__ import annotations

import hashlib
import sqlite3
import sys
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any  # xbrl_filings_api ships no py.typed marker; its objects are Any to mypy

import xbrl_filings_api as xf

DB_PATH = Path("data/corpus.sqlite")
SCHEMA_PATH = Path("db/schema.sql")
PACKAGE_DIR = Path("data/packages")
CORPUS_SCOPE_PATH = Path("reports/CORPUS_SCOPE.md")

PILOT_COUNTRY = "FI"
PILOT_SIZE = 20
LANGUAGE_PREFERENCE = ("en", "fi")

NORDIC_COUNTRIES = ("FI", "SE", "NO", "DK", "IS")
EU_COUNTRIES = (
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR",
    "HU", "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI",
    "SK",
)

# PLAN.md 6: banks and insurers are excluded wholesale. The API exposes no sector attribute,
# so this list is the only mechanism. Populate it before running the pilot.
# Rule: Exclude credit institutions, insurers, and asset/fund managers.
# Keep property owners and REIT-likes (e.g., Citycon, Kojamo, SATO, Tornator, Ovaro, Investors House).
FINANCIAL_SECTOR_LEIS: frozenset[str] = frozenset([
    "529900HEKOENJHPNN480",  # Kuntarahoitus Oyj
    "529900ODI3047E2LIV03",  # Nordea Bank Abp
    "7437000I5X6LNQOW6U59",  # Säästöpankkien Keskuspankki Suomi Oyj
    "7437001BISR7R2A9KX89",  # Sp-Kiinnitysluottopankki Oyj
    "5493009ZDBVG2CO1O689",  # Suomen Hypoteekkiyhdistys (mortgage society, credit institution)
    "7437003B5WFBOIEFY714",  # OP Osuuskunta
    "743700498L5THNQWVL66",  # CapMan Oyj
    "7437006WYM821IJ3MN73",  # Ålandsbanken Abp
    "74370078YLPFWHE33716",  # Multitude SE
    "743700B4GXTH5JBZ6318",  # EAB Group Oyj
    "743700FTBNXAUN57RH30",  # S-Pankki Oyj
    "743700GC62JLHFBUND16",  # Aktia Bank Abp
    "743700J2WO3J6XGFPG77",  # United Bankers Oyj
    "743700LE1ECAPXC5UT18",  # Oma Säästöpankki Oyj
    "743700LSJBDD7TMLAD92",  # Taaleri Oyj
    "743700MQ1ZDAHSP2CK94",  # Sunborn Finance Oyj
    "743700OAJK6L28Y2NN56",  # Mandatum Oyj
    "743700R4FA6AVH5J3D68",  # eQ Oyj
    "743700T69OBBJO7TCA15",  # Finnvera Oyj
    "743700UF3RL386WIDA22",  # Sampo Oyj
    "743700VK1NB8HRGTQH74",  # Alisa Pankki Oyj
    "984500F4CCF3AD74F766",  # Evli Oyj
])


class ContentHashMismatchError(RuntimeError):
    """Downloaded bytes do not match the hash already pinned in the index."""


class EmptySectorBlocklistError(RuntimeError):
    """Financial-sector exclusion list is empty, so the pilot frame is unvalidated."""


def open_db(path: Path = DB_PATH, schema: Path = SCHEMA_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(schema.read_text(encoding="utf-8"))
    return conn


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def count_universe() -> dict[str, int]:
    """Count distinct LEIs for FI, the Nordic set and the EU set in one streaming pass."""
    by_country: dict[str, set[str]] = {}
    for page in xf.filing_page_iter(flags=xf.GET_ENTITY):
        for filing in page.filing_list:
            entity: Any = filing.entity
            if entity is None or entity.identifier is None or filing.country is None:
                continue
            by_country.setdefault(filing.country, set()).add(entity.identifier)

    def union(countries: Sequence[str]) -> int:
        return len({lei for c in countries for lei in by_country.get(c, set())})

    counts = {
        "FI": union(("FI",)),
        "NORDIC": union(NORDIC_COUNTRIES),
        "EU": union(EU_COUNTRIES),
    }
    counts.update({f"country:{c}": len(v) for c, v in sorted(by_country.items())})
    return counts


def write_corpus_scope(counts: dict[str, int], path: Path = CORPUS_SCOPE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# CORPUS_SCOPE",
        "",
        f"Retrieved: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        "Source: filings.xbrl.org JSON:API via xbrl-filings-api 1.0, flags=GET_ENTITY.",
        "Unit: distinct `Entity.identifier` (LEI) values, all financial years present in the",
        "repository, before financial-sector exclusion.",
        "",
        "| Scope | Distinct LEIs |",
        "| --- | --- |",
        f"| FI | {counts['FI']} |",
        f"| Nordic ({'+'.join(NORDIC_COUNTRIES)}) | {counts['NORDIC']} |",
        f"| EU-27 | {counts['EU']} |",
        "",
        "## Per-country breakdown",
        "",
        "| Country | Distinct LEIs |",
        "| --- | --- |",
    ]
    lines += [
        f"| {k.split(':', 1)[1]} | {v} |"
        for k, v in counts.items()
        if k.startswith("country:")
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def latest_filing_per_entity(filings: Iterable[Any]) -> dict[str, Any]:
    """Keep the filing with the greatest last_end_date per LEI."""
    best: dict[str, Any] = {}
    for filing in filings:
        entity: Any = filing.entity
        if entity is None or entity.identifier is None or filing.last_end_date is None:
            continue
        lei: str = entity.identifier
        incumbent = best.get(lei)
        if incumbent is None or filing.last_end_date > incumbent.last_end_date:
            best[lei] = filing
    return best


def describe_choice(filing: Any, popped_langs: Sequence[str | None]) -> str:
    """Record why this enclosure was retained. Never an arbitrary choice (PLAN.md 3.3)."""
    lang = filing.language
    alternatives = ",".join(sorted(str(x) for x in popped_langs)) or "none"
    return (
        f"language={lang!s}; preference={'>'.join(LANGUAGE_PREFERENCE)}; "
        f"dropped_language_versions={alternatives}; "
        f"period={filing.last_end_date!s}; country={filing.country}; "
        f"filing_index={filing.filing_index}"
    )


def select_filing(lei: str, country: str = PILOT_COUNTRY) -> tuple[Any, str]:
    """Query one issuer, keep only filings submitted in `country`, strip redundant
    language versions, return (filing, chosen_reason)."""
    all_filings: Any = xf.get_filings(
        filters={"entity.identifier": lei},
        flags=xf.GET_ENTITY,
    )
    filings: Any = xf.FilingSet(f for f in all_filings if f.country == country)
    if len(filings) == 0:
        msg = f"no {country} filings for LEI {lei}"
        raise ValueError(msg)
    popped: Any = filings.pop_duplicates(languages=list(LANGUAGE_PREFERENCE))
    popped_langs = [f.language for f in popped]
    best = latest_filing_per_entity(filings)
    if lei not in best:
        msg = f"no filing with an entity and a period end for LEI {lei}"
        raise ValueError(msg)
    filing = best[lei]
    return filing, describe_choice(filing, popped_langs)


def assert_pinned_hash(conn: sqlite3.Connection, lei: str, actual_sha256: str) -> None:
    """Raise if the issuer is already indexed under a different content hash."""
    row = conn.execute("SELECT sha256 FROM filing WHERE lei = ?", (lei,)).fetchone()
    if row is None:
        return
    pinned: str = row["sha256"]
    if pinned != actual_sha256:
        msg = f"{lei}: pinned sha256 {pinned} != downloaded {actual_sha256}"
        raise ContentHashMismatchError(msg)


def upsert_filing(
    conn: sqlite3.Connection,
    filing: Any,
    lei: str,
    sha256: str,
    chosen_reason: str,
    paths: dict[str, str],
) -> None:
    entity: Any = filing.entity
    conn.execute(
        "INSERT OR REPLACE INTO filing (lei, name, country, fy_end, pkg_url, sha256, "
        "retrieved_at, error_count, inconsistency_count, lang, chosen_reason, api_id, "
        "filing_index, api_sha256, package_path, json_path, xhtml_path) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            lei,
            None if entity is None else entity.name,
            filing.country,
            str(filing.last_end_date),
            filing.package_url,
            sha256,
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            filing.error_count,
            filing.inconsistency_count,
            filing.language,
            chosen_reason,
            filing.api_id,
            filing.filing_index,
            filing.package_sha256,
            paths["package"],
            paths["json"],
            paths["xhtml"],
        ),
    )
    conn.commit()


def fetch_package(conn: sqlite3.Connection, lei: str, to_dir: Path = PACKAGE_DIR) -> None:
    """Download ZIP + XHTML + xBRL-JSON for one issuer, pin by content hash, index the row.

    Idempotent: re-running re-downloads and re-verifies; a changed package raises rather than
    overwriting the pin.
    """
    filing, chosen_reason = select_filing(lei)
    target = to_dir / lei
    target.mkdir(parents=True, exist_ok=True)
    filing.download(
        files=["package", "json", "xhtml"],
        to_dir=target,
        check_corruption=True,
        max_concurrent=3,
    )
    package_path = Path(filing.package_download_path)
    actual = sha256_file(package_path)
    assert_pinned_hash(conn, lei, actual)
    upsert_filing(
        conn,
        filing,
        lei,
        actual,
        chosen_reason,
        {
            "package": str(package_path),
            "json": str(filing.json_download_path),
            "xhtml": str(filing.xhtml_download_path),
        },
    )


def pilot_leis(country: str = PILOT_COUNTRY, size: int = PILOT_SIZE) -> list[str]:
    """Deterministic pilot frame: FI issuers, financial sector removed, LEI-ascending, first n."""
    if not FINANCIAL_SECTOR_LEIS:
        msg = "FINANCIAL_SECTOR_LEIS is empty; populate it before drawing the pilot frame"
        raise EmptySectorBlocklistError(msg)
    filings: Any = xf.get_filings(filters={"country": country}, flags=xf.GET_ENTITY)
    leis = {
        f.entity.identifier
        for f in filings
        if f.entity is not None and f.entity.identifier is not None
    }
    return sorted(leis - FINANCIAL_SECTOR_LEIS)[:size]


def main(argv: Sequence[str]) -> int:
    if len(argv) < 2 or argv[1] not in {"scope", "pilot"}:
        sys.stderr.write("usage: fetcher.py scope|pilot\n")
        return 2
    if argv[1] == "scope":
        write_corpus_scope(count_universe())
        return 0
    conn = open_db()
    successes = 0
    try:
        for lei in pilot_leis():
            try:
                fetch_package(conn, lei)
                sys.stdout.write(f"fetched {lei}\n")
                successes += 1
            except ContentHashMismatchError:
                raise
            except Exception as exc:
                sys.stderr.write(f"skipped {lei}: {type(exc).__name__}: {exc}\n")
    finally:
        conn.close()
    return 0 if successes == PILOT_SIZE else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
