$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not (Test-Path 'web/dist/index.html')) {
        npm --prefix web ci
        if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency install failed' }
        npm --prefix web run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
    }
    Write-Host 'Open http://127.0.0.1:8502/ - keep this window open. Ctrl+C stops the app.'
    python -m uvicorn dashboard_api:app --host 127.0.0.1 --port 8502
}
finally { Pop-Location }
