# Run from PowerShell. Keep this window open; Ctrl+C stops the sync loop.
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    python sales_pipeline.py watch --interval 300
    if ($LASTEXITCODE -ne 0) { throw "The sync process stopped. Review the message above." }
}
finally {
    Pop-Location
}
