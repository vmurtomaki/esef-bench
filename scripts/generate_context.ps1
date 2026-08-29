# scripts/generate_context.ps1
# Requires PowerShell 5.1

$ScriptDir = $PSScriptRoot
$RootDir = (Get-Item $ScriptDir).Parent.FullName
$OutputFile = Join-Path $ScriptDir "llm_context.txt"
$Output = [System.Text.StringBuilder]::new()

[void]$Output.AppendLine("<project_tree>")
[void]$Output.AppendLine((Get-Item $RootDir).Name)

$Script:FilesToInclude = [System.Collections.Generic.List[System.IO.FileInfo]]::new()

function ShouldIncludeContent($File) {
    # Exclude binary, large, data, or non-text formats
    $ExcludeExtensions = @(
        '.png', '.jpg', '.jpeg', '.webp', '.gif', '.pdf', '.zip', '.tar', '.gz', 
        '.lock', '.faiss', '.pt', '.pth', '.tensors', '.index', '.pyc', '.pyd', 
        '.csv', '.parquet', '.tfstate', '.backup', '.json', '.xhtml', '.sqlite'
    )
    
    # Exclude specific files that add noise to the LLM context
    $ExcludeNames = @(
        '.env', '.env.example', 'llm_context.txt', 
        'generate_context.ps1', 'CACHEDIR.TAG', 'uv.lock', 
        '.python-version', '.gitkeep'
    )

    if ($ExcludeExtensions -contains $File.Extension.ToLower()) { return $false }
    if ($ExcludeNames -contains $File.Name) { return $false }
    return $true
}

function Get-Tree($CurrentDir, $Indent) {
    # Directories to completely ignore (won't show in tree, files won't be read)
    $ExcludeDirs = @(
        '.git', '.venv', '__pycache__', '.terraform', '.ruff_cache', '.mypy_cache', '.pytest_cache', 'packages'
    )

    $Dirs = Get-ChildItem -Path $CurrentDir.FullName -Directory | 
            Where-Object { $_.Name -notin $ExcludeDirs }
            
    # Also hide the generated context file from the tree itself to reduce noise
    $Files = Get-ChildItem -Path $CurrentDir.FullName -File |
             Where-Object { $_.Name -ne "llm_context.txt" } 

    $TotalItems = $Dirs.Count + $Files.Count
    $CurrentItem = 0

    foreach ($Dir in $Dirs) {
        $CurrentItem++
        $IsLast = ($CurrentItem -eq $TotalItems)
        $Marker = if ($IsLast) { "\-- " } else { "|-- " }
        
        [void]$Output.AppendLine("${Indent}${Marker}$($Dir.Name)")
        
        $NextIndent = if ($IsLast) { $Indent + "    " } else { $Indent + "|   " }
        Get-Tree $Dir $NextIndent
    }

    foreach ($File in $Files) {
        $CurrentItem++
        $IsLast = ($CurrentItem -eq $TotalItems)
        $Marker = if ($IsLast) { "\-- " } else { "|-- " }
        
        [void]$Output.AppendLine("${Indent}${Marker}$($File.Name)")

        if (ShouldIncludeContent $File) {
            $Script:FilesToInclude.Add($File)
        }
    }
}

Write-Host "Scanning project structure..." -ForegroundColor Cyan
Get-Tree (Get-Item $RootDir) ""
[void]$Output.AppendLine("</project_tree>")
[void]$Output.AppendLine("")

$LargeFilesFound = $false
foreach ($File in $Script:FilesToInclude) {
    $LineCount = 0
    Get-Content $File.FullName -ReadCount 1000 | ForEach-Object { $LineCount += $_.Count }
    if ($LineCount -gt 500) {
        Write-Warning "File exceeds 500 lines: $($File.Name) ($LineCount lines)"
        $LargeFilesFound = $true
    }
}

if ($LargeFilesFound) {
    Write-Host ""
    Read-Host -Prompt "WARNING: Large files found. Press [Enter] to continue, or [Ctrl+C] to abort"
}

Write-Host "Compiling context payload..." -ForegroundColor Cyan
foreach ($File in $Script:FilesToInclude) {
    $RelativePath = $File.FullName.Replace($RootDir, "").TrimStart("\").TrimStart("/").Replace("\", "/")
    [void]$Output.AppendLine("<file path=`"$RelativePath`">")
    try {
        $Content = (Get-Content -Path $File.FullName -Raw -Encoding UTF8).Trim()
        [void]$Output.AppendLine($Content)
    } catch {
        [void]$Output.AppendLine("[error reading file]")
    }
    [void]$Output.AppendLine("</file>")
}

$FinalString = $Output.ToString()
$FinalString | Out-File -FilePath $OutputFile -Encoding utf8

try {
    $FinalString | Set-Clipboard
    Write-Host "Success! Context saved to $($OutputFile) and copied to clipboard." -ForegroundColor Green
} catch {
    Write-Host "Success! Context saved to $($OutputFile). (Could not copy to clipboard)" -ForegroundColor Green
}