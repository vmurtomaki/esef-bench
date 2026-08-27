-- ESEF benchmark phase 1 index. SQLite only. Applied idempotently by src/fetcher.py.
PRAGMA foreign_keys = ON;

-- One row per issuer. One filing per issuer (PLAN.md 0.3: extra years buy no power).
CREATE TABLE IF NOT EXISTS filing (
    lei                 TEXT PRIMARY KEY,
    name                TEXT,
    country             TEXT NOT NULL,
    fy_end              TEXT NOT NULL,   -- ISO date, from Filing.last_end_date
    pkg_url             TEXT NOT NULL,   -- Filing.package_url
    sha256              TEXT NOT NULL,   -- pin: locally recomputed SHA-256 of the package bytes
    retrieved_at        TEXT NOT NULL,   -- ISO-8601 UTC
    error_count         INTEGER,
    inconsistency_count INTEGER,
    lang                TEXT,            -- Filing.language (derived by the API library)
    chosen_reason       TEXT NOT NULL,   -- why this language version / enclosure was kept
    api_id              TEXT NOT NULL,
    filing_index        TEXT NOT NULL,
    api_sha256          TEXT,            -- Filing.package_sha256 as advertised by the API
    package_path        TEXT NOT NULL,
    json_path           TEXT NOT NULL,
    xhtml_path          TEXT NOT NULL
);

-- One row per (issuer, field) classified STANDARD_TAG. Gold value only.
CREATE TABLE IF NOT EXISTS fact_pilot (
    lei          TEXT NOT NULL REFERENCES filing(lei),
    field        TEXT NOT NULL,
    concept      TEXT NOT NULL,   -- QName exactly as written in the xBRL-JSON report
    value        TEXT NOT NULL,   -- lexical value, unparsed (xBRL-JSON numerics are JSON strings)
    unit         TEXT,            -- unit QName as written, e.g. iso4217:EUR
    decimals     INTEGER,         -- NULL means infinite precision (xBRL-JSON omits the key)
    scale        INTEGER,         -- always NULL: scale is an Inline XBRL transform attribute and
                                  -- does not exist in the OIM/xBRL-JSON fact model
    period_start TEXT,            -- NULL for instant facts
    period_end   TEXT NOT NULL,
    dims_json    TEXT NOT NULL,   -- verbatim "dimensions" object of the fact
    source       TEXT NOT NULL,   -- "<json filename>#<fact id>"
    PRIMARY KEY (lei, field)
);

-- One row per (issuer, field) classified EXCLUDED. Published as the exclusion table.
CREATE TABLE IF NOT EXISTS exclusion (
    lei         TEXT NOT NULL REFERENCES filing(lei),
    field       TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    detail      TEXT,
    PRIMARY KEY (lei, field, reason_code)
);

-- Classification of every one of the 20x6 cells. Needed because EXTENSION_TAG and ABSENT are
-- not separable without anchor resolution (out of scope, PLAN.md 6); see SCHEMA.md.
CREATE TABLE IF NOT EXISTS cell (
    lei                  TEXT NOT NULL REFERENCES filing(lei),
    field                TEXT NOT NULL,
    classification       TEXT NOT NULL,   -- STANDARD_TAG | NOT_STANDARD_TAG | EXCLUDED
    reason_code          TEXT,            -- populated iff classification = EXCLUDED
    extension_candidates INTEGER NOT NULL DEFAULT 0,
    detail               TEXT,
    PRIMARY KEY (lei, field)
);

CREATE INDEX IF NOT EXISTS ix_cell_classification ON cell(classification);
 CREATE INDEX IF NOT EXISTS ix_exclusion_reason ON exclusion(reason_code);

-- Phase 4 / EVAL.md 11.3. The drawn frame, written before any download, so the
-- denominator the pre-registration defines is a table and not a constant in a script.
CREATE TABLE IF NOT EXISTS frame (
    lei      TEXT PRIMARY KEY,
    drawn_at TEXT NOT NULL,
    country  TEXT NOT NULL
);

-- Phase 4 / EVAL.md 11.3. Fetch and parse failures by LEI. G5 enumerates these and
-- returns VOID above 10% of the drawn frame.
CREATE TABLE IF NOT EXISTS fetch_failure (
    lei            TEXT PRIMARY KEY,
    stage          TEXT NOT NULL,
    exception_type TEXT NOT NULL,
    detail         TEXT,
    occurred_at    TEXT NOT NULL
);

-- Phase 4 / EVAL.md 11.10. Content-hash pins, never purged. purge_frame() empties
-- `filing`, so the pin cannot live there: a re-run would otherwise find no row and
-- accept a republished filing silently.
CREATE TABLE IF NOT EXISTS pin (
    lei          TEXT NOT NULL,
    filing_index TEXT NOT NULL,
    sha256       TEXT NOT NULL,
    first_seen   TEXT NOT NULL,
    PRIMARY KEY (lei, filing_index)
);
