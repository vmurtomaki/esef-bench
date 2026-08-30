<#
.SYNOPSIS
    Asserts the five audit edits are present and their pre-edit forms are gone.
    Literal substring matching only. Read-only.
#>
$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path "$PSScriptRoot/..")

$checks = @(
    @{ File = "src/closed_book.py"; Label = "S1 gold_eligible on Cell"
       Present = @("gold_eligible: bool") }

    @{ File = "src/closed_book.py"; Label = "S1 gold_eligible computed in score_calls"
       Present  = @("gold_eligible = abs(g.value) >= RELATIVE_FLOOR_EUR",
                    "if value is not None and gold_eligible:")
       Absent   = @("if value is not None and abs(g.value) >= RELATIVE_FLOOR_EUR:") }

    @{ File = "src/closed_book.py"; Label = "S1 hit() counts ineligible-vs-unanswered apart"
       Present  = @("if not c.gold_eligible:",
                    "return False if c.relative is None else c.relative <= float(band or 0.0)")
       Absent   = @("return None if c.relative is None else c.relative <= float(band or 0.0)") }

    @{ File = "src/closed_book.py"; Label = "S2 Gold carries lexical gold"
       Present  = @("lexical: str", "lexical=str(r[`"value`"])", "g.lexical, g.unit, g.decimals")
       Absent   = @("str(g.value), g.unit, g.decimals") }

    @{ File = "src/normalise.py"; Label = "S2 base-10 comparison"
       Present  = @("from decimal import Decimal",
                    "def decimal_tolerance(",
                    "Decimal(stripped) - Decimal(gold_value)")
       Absent   = @("return values_match(parsed, float(gold_value), decimals), None") }

    @{ File = "scripts/precommit.ps1"; Label = "S3 stage 7 covers generated reports"
       Present  = @("reports/G2.md", "reports/G7.md", "reports/CLOSED_BOOK.md")
       Absent   = @("git status --porcelain reports/G1.md reports/COVERAGE.md reports/G5.md reports/G6.md") }
)

$fail = @()
foreach ($c in $checks) {
    if (-not (Test-Path $c.File)) { $fail += "$($c.Label): missing file $($c.File)"; continue }
    $body = Get-Content $c.File -Raw -Encoding UTF8
    foreach ($s in $c.Present) {
        if (-not $body.Contains($s)) { $fail += "$($c.Label): NOT FOUND in $($c.File): $s" }
    }
    if ($c.ContainsKey('Absent')) {
        foreach ($s in $c.Absent) {
            if ($body.Contains($s)) { $fail += "$($c.Label): pre-edit form STILL PRESENT in $($c.File): $s" }
        }
    }
}

# Flags 1 and 2 were declined. Assert nothing was changed for them.
$providers = Get-Content "src/extract.py" -Raw -Encoding UTF8
if ($providers.Contains("journal_mode=WAL")) { $fail += "Flag 1 was declined; WAL pragma found in src/extract.py" }
$power = Get-Content "src/power.py" -Raw -Encoding UTF8
if (-not $power.Contains("if delta > p_d:")) { $fail += "Flag 2 was declined; the delta > p_d guard is gone from src/power.py" }

if ($fail) {
    $fail | ForEach-Object { Write-Host "FAIL  $_" -ForegroundColor Red }
    exit 1
}
Write-Host "All 6 structural checks passed." -ForegroundColor Green