<#
.SYNOPSIS
    Pre-commit gate for esef-bench. Runs the full suite and blocks on any dirty
    generated report. Nothing here regenerates an artifact it then checks.
#>
$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path "$PSScriptRoot/..")

$started = Get-Date

Write-Host "=== 1. Corrupted-token guard ===" -ForegroundColor Cyan
& uv run python -c "from src.redact import IX_NS, LEAK_TOKENS; import sys; bad=[t for t in LEAK_TOKENS if '[' in t or 'http' in t]; sys.exit(1) if bad or len(IX_NS)!=35 else None"
if ($LASTEXITCODE -ne 0) { Write-Error "IX_NS or LEAK_TOKENS corrupted." }

Write-Host "=== 2. Markdown linkification guard ===" -ForegroundColor Cyan
$linkified = Select-String -Path EVAL.md,SCHEMA.md,DEVLOG.md,src\*.py,tests\*.py -Pattern '\]\(http'
if ($linkified) { Write-Error "Markdown link syntax found: $($linkified -join '; ')" }

Write-Host "=== 3. Pre-registration header ===" -ForegroundColor Cyan
if (-not (Select-String -Path EVAL.md -Pattern 'parent: 89a2dbfb')) {
    Write-Error "EVAL.md frozen parent sha missing or altered."
}

Write-Host "=== 4. mypy ===" -ForegroundColor Cyan
& uv run mypy
if ($LASTEXITCODE -ne 0) { Write-Error "mypy failed." }

Write-Host "=== 5. pytest (full suite) ===" -ForegroundColor Cyan
& uv run pytest
if ($LASTEXITCODE -ne 0) { Write-Error "pytest failed." }

Write-Host "=== 6. Gate verdicts (read-only) ===" -ForegroundColor Cyan
# Per-report expected verdict. A blanket "PASS or VOID" would let a regressed
# G1 or G2 through by degrading to VOID, so each gate names its own.
$expected = [ordered]@{
    "reports/G1.md" = "\*\*PASS\*\*"
    "reports/G2.md" = "\*\*PASS\*\*"
    "reports/G3.md" = "\*\*VOID"
    "reports/G5.md" = "\*\*PASS\*\*"
    "reports/G6.md" = "\*\*(PASS|FAIL)\*\*"
    "reports/G7.md" = "\*\*PASS\*\*"
}
foreach ($r in $expected.Keys) {
    if (-not (Test-Path $r)) { Write-Error "$r is missing." }
    $body = Get-Content $r -Raw -Encoding UTF8
    if ($body -notmatch $expected[$r]) {
        Write-Error "$r does not record the expected verdict ($($expected[$r]))."
    }
}
# G3 is VOID because p_d and rho were never measured. If it ever records PASS or
# FAIL, a pilot was run and EVAL.md 10 needs a new amendment before this passes.
if ((Get-Content "reports/G3.md" -Raw -Encoding UTF8) -match "\*\*(PASS|FAIL)\*\*") {
    Write-Error "reports/G3.md records PASS/FAIL; G3 had no measured inputs."
}

Write-Host "=== 7. Reports unmodified by this run ===" -ForegroundColor Cyan
$dirty = & git status --porcelain reports/G1.md reports/COVERAGE.md reports/G5.md reports/G6.md
if ($dirty) { Write-Error "generated report modified by this run: $dirty" }

Write-Host "=== 8. Database & Artifact Integrity ===" -ForegroundColor Cyan
$integrityCheck = @'
import sqlite3
from pathlib import Path
corpus_conn = sqlite3.connect('data/corpus.sqlite')
corpus_cur = corpus_conn.cursor()
frame_count = corpus_cur.execute('SELECT COUNT(*) FROM frame').fetchone()[0]
fail_count = corpus_cur.execute('SELECT COUNT(*) FROM fetch_failure').fetchone()[0]
filing_count = corpus_cur.execute('SELECT COUNT(*) FROM filing').fetchone()[0]
assert frame_count == 148, f'Expected a drawn frame of 148, found {frame_count}'
assert filing_count + fail_count == frame_count, f'{filing_count} + {fail_count} != {frame_count}'
cell_count = corpus_cur.execute('SELECT COUNT(*) FROM cell').fetchone()[0]
assert cell_count == filing_count * 6, f'Expected {filing_count * 6} cells, found {cell_count}'
standard_count = corpus_cur.execute('SELECT COUNT(*) FROM cell WHERE classification = ?', ('STANDARD_TAG',)).fetchone()[0]
coverage = standard_count / cell_count
fact_pilot_count = corpus_cur.execute('SELECT COUNT(*) FROM fact_pilot').fetchone()[0]
assert fact_pilot_count == standard_count, f'fact_pilot rows ({fact_pilot_count}) != STANDARD_TAG cells ({standard_count})'
nid_conn = sqlite3.connect('data/nidmap.sqlite')
nid_cur = nid_conn.cursor()
nid_issuers = nid_cur.execute('SELECT COUNT(DISTINCT lei) FROM nid').fetchone()[0]
assert nid_issuers == 20, f'Expected 20 distinct LEIs in nidmap, found {nid_issuers}'
total_nids = nid_cur.execute('SELECT COUNT(*) FROM nid').fetchone()[0]
corpus_cur.execute("ATTACH DATABASE 'data/nidmap.sqlite' AS nidmap")
unmatched_gold = corpus_cur.execute('''
    SELECT f.lei, f.field, f.concept
    FROM fact_pilot f
    LEFT JOIN nidmap.nid n ON f.lei = n.lei AND f.concept = n.concept
    WHERE n.nid IS NULL AND f.lei IN (SELECT DISTINCT lei FROM nidmap.nid)
''').fetchall()
assert len(unmatched_gold) == 0, f'Unmatched gold facts without corresponding NIDs: {unmatched_gold}'
corpus_conn.close()
nid_conn.close()
redacted_files = list(Path('data/redacted').glob('*.xhtml'))
assert len(redacted_files) == 20, f'Expected 20 redacted XHTML files, found {len(redacted_files)}'
print(f'  Filings: {filing_count} | cells: {cell_count} | STANDARD_TAG: {standard_count} ({coverage:.1%})')
print(f'  fact_pilot: {fact_pilot_count} | nids: {total_nids} across {nid_issuers} issuers')
print(f'  Redacted files: {len(redacted_files)}')
'@
$tmpPy = [System.IO.Path]::Combine([System.IO.Path]::GetTempPath(), "esef_integrity_$PID.py")
[System.IO.File]::WriteAllText($tmpPy, $integrityCheck, (New-Object System.Text.UTF8Encoding $false))
try {
    & uv run python $tmpPy
    if ($LASTEXITCODE -ne 0) { Write-Error "Database and artifact integrity checks failed." }
} finally {
    Remove-Item $tmpPy -ErrorAction SilentlyContinue
}

Write-Host "=== 9. Extraction database is untracked ===" -ForegroundColor Cyan
# The absence check that stood here is retired by EVAL.md 12: Arm B creates
# data/responses.sqlite by design. It was never a check on history -- data/ is
# gitignored, so absence from every commit is unfalsifiable -- only on the
# working tree at the moment it ran. EVAL.md 12 records the last commit at
# which it passed.
# -Raw so the phrase matches across a line break; \s+ rather than a literal space
# for the same reason. A guard that fails on reflow is a guard that gets deleted.
$evalText = Get-Content EVAL.md -Raw -Encoding UTF8
if ($evalText -notmatch 'retires\s+the\s+responses\.sqlite\s+absence\s+check') {
    Write-Error "EVAL.md 12 does not record the retirement of the step 9 absence check."
}
$tracked = & git ls-files "data/responses.sqlite" "data/_dryrun_responses.sqlite"
if ($tracked) { Write-Error "extraction database is tracked: $tracked" }

$mins = [math]::Round(((Get-Date) - $started).TotalMinutes, 1)
Write-Host "`nPre-commit checks PASSED in $mins min." -ForegroundColor Green