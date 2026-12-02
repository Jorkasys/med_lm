param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $projectPython = $null
    foreach ($candidate in @('.venv/Scripts/python.exe', '.verdict/runtime/Scripts/python.exe')) {
        if (Test-Path -LiteralPath $candidate) {
            try {
                & $candidate -c 'import fastapi, pydantic, uvicorn' 2>$null
            }
            catch {
                # Windows PowerShell can raise on redirected stderr from a failed probe.
                continue
            }
            if ($LASTEXITCODE -eq 0) {
                $projectPython = $candidate
                break
            }
        }
    }
    if ($null -eq $projectPython) {
        throw 'Install Python 3.12 and the dependencies listed in README.md.'
    }
    & $projectPython -m uvicorn verdict_rls.app:app --host 127.0.0.1 --port $Port
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
finally {
    Pop-Location
}
