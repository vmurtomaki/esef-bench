<#
.SYNOPSIS
    Gathers a compact project tree and full configuration/code files for esef-bench,
    saving the output to a text file and copying it to the clipboard.

.DESCRIPTION
    Targeted context gathered for esef-bench:
      - Token-efficient project directory tree
      - Core Python source files
      - Test files
      - Database schema
      - Documentation and configuration
#>

[CmdletBinding()]
param(
    [string]$OutputPath = ""
)

$repoRoot = if (Test-Path "$PSScriptRoot/../src") {
    (Resolve-Path "$PSScriptRoot/..").Path
} else {
    $PWD.Path
}

if (-not $OutputPath) {
    $OutputPath = Join-Path $repoRoot "scripts/llm_context.txt"
}

$sb = [System.Text.StringBuilder]::new()

function Append-Block {
    param (
        [string]$Tag,
        [string]$Attributes = "",
        [string]$Content
    )
    $attrStr = if ($Attributes) { " $Attributes" } else { "" }
    [void]$sb.AppendLine("<$Tag$attrStr>")
    [void]$sb.AppendLine($Content.Trim())
    [void]$sb.AppendLine("</$Tag>")
    [void]$sb.AppendLine()
}

# ----------------------------------------------------------------------
# 1. Token-Efficient Project Structure
# ----------------------------------------------------------------------
function Get-CompactProjectTree {
    param ([string]$Root)

    $ignoreDirs = @(
        '.git', '.pytest_cache', '.ruff_cache', '__pycache__',
        '.venv', 'venv', '.terraform', '.vscode', '.mypy_cache'
    )
    $ignoreFiles = @(
        '*.pyc', '*.tfstate*', 'CACHEDIR.TAG',
        '.DS_Store', 'llm_context.txt'
    )

    $items = Get-ChildItem -Path $Root -Recurse -Force | Where-Object {
        $rel = $_.FullName.Substring($Root.Length).TrimStart('\', '/')
        $parts = $rel -split '[\\/]'
        
        foreach ($d in $ignoreDirs) {
            if ($parts -contains $d) { return $false }
        }
        foreach ($pattern in $ignoreFiles) {
            if ($_.Name -like $pattern) { return $false }
        }
        return $true
    } | Sort-Object FullName

    $treeLines = [System.Collections.Generic.List[string]]::new()
    $rootName = Split-Path $Root -Leaf
    $treeLines.Add("$rootName/")

    foreach ($item in $items) {
        $relPath = $item.FullName.Substring($Root.Length).TrimStart('\', '/').Replace('\', '/')
        $depth = ($relPath -split '/').Count
        $indent = "  " * $depth
        $name = $item.Name + $(if ($item.PSIsContainer) { "/" } else { "" })
        $treeLines.Add("$indent$name")
    }

    return ($treeLines -join "`n")
}

Write-Host "Gathering project structure..." -ForegroundColor Cyan
$compactTree = Get-CompactProjectTree -Root $repoRoot
Append-Block -Tag "project_structure" -Content $compactTree

# ----------------------------------------------------------------------
# 2. Full Context Files for esef-bench
# ----------------------------------------------------------------------
$fullFiles = @(
    "src/fetcher.py",
    "src/pilot_coverage.py",
    "tests/test_fetcher.py",
    "tests/test_context_selection.py",
    "db/schema.sql",
    "SCHEMA.md",
    "reports/CORPUS_SCOPE.md",
    "pyproject.toml"
)

foreach ($relPath in $fullFiles) {
    $fullPath = Join-Path $repoRoot $relPath
    if (Test-Path $fullPath) {
        Write-Host "Adding file: $relPath" -ForegroundColor Gray
        $content = Get-Content -Path $fullPath -Raw -Encoding UTF8
        Append-Block -Tag "file" -Attributes "path=""$relPath""" -Content $content
    } else {
        Write-Warning "File missing: $relPath"
    }
}

# ----------------------------------------------------------------------
# 3. Save to File & Copy to Clipboard
# ----------------------------------------------------------------------
$finalText = $sb.ToString().TrimEnd()

$targetDir = Split-Path $OutputPath -Parent
if (-not (Test-Path $targetDir)) {
    New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
}

Set-Content -Path $OutputPath -Value $finalText -Encoding UTF8
Write-Host "Context written to: $OutputPath" -ForegroundColor Green

try {
    Set-Clipboard -Value $finalText
    Write-Host "Context copied to clipboard ($($finalText.Length) characters)." -ForegroundColor Green
} catch {
    Write-Warning "Could not access clipboard directly in this environment. Context is safely saved to $OutputPath."
}