$candidates = if ($env:AI_TEAM_PYTHON) { @($env:AI_TEAM_PYTHON) } else {
    @(Get-Command py.exe, python.exe, python3.exe -CommandType Application -All -ErrorAction SilentlyContinue |
        Where-Object Source -NotMatch '[\\/]WindowsApps[\\/]' | ForEach-Object Source)
}
foreach ($python in $candidates) {
    $pythonArgs = @()
    if ([IO.Path]::GetFileName($python) -ieq 'py.exe') { $pythonArgs += '-3' }
    try {
        & $python @pythonArgs -c 'import sys; sys.exit(sys.version_info < (3, 11))' *> $null
        if ($LASTEXITCODE -ne 0) { continue }
    } catch {
        continue
    }
    & $python @pythonArgs -X utf8 -B (Join-Path $PSScriptRoot 'ai_team') @args
    exit $LASTEXITCODE
}
Write-Error 'ai-team requires Python 3.11+ (set AI_TEAM_PYTHON to its executable).'
exit 3
