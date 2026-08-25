from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from src.fetcher import ContentHashMismatchError, assert_pinned_hash, open_db, sha256_file

LEI = "743700RSFZUIQYABYT14"


def indexed_db(tmp_path: Path, sha256: str) -> sqlite3.Connection:
    conn = open_db(tmp_path / "corpus.sqlite", Path("db/schema.sql"))
    conn.execute(
        "INSERT INTO filing (lei, country, fy_end, pkg_url, sha256, retrieved_at, "
        "chosen_reason, api_id, filing_index, package_path, json_path, xhtml_path) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (LEI, "FI", "2023-12-31", "u", sha256, "t", "test", "1", "i", "p", "j", "x"),
    )
    conn.commit()
    return conn


def test_content_hash_pinning(tmp_path: Path) -> None:
    original = tmp_path / "pkg.zip"
    original.write_bytes(b"original package bytes")
    pinned = sha256_file(original)
    conn = indexed_db(tmp_path, pinned)

    assert_pinned_hash(conn, LEI, pinned)

    original.write_bytes(b"republished package bytes")
    changed = sha256_file(original)
    assert changed != pinned
    with pytest.raises(ContentHashMismatchError):
        assert_pinned_hash(conn, LEI, changed)

    still = conn.execute("SELECT sha256 FROM filing WHERE lei = ?", (LEI,)).fetchone()["sha256"]
    conn.close()
    assert still == pinned


def test_unknown_lei_is_not_pinned(tmp_path: Path) -> None:
    conn = indexed_db(tmp_path, "deadbeef")
    assert_pinned_hash(conn, "OTHERLEI000000000000", "anything")
    conn.close()
