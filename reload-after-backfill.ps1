param([int]$DashboardProcessId = 5596, [int]$ScraperProcessId = 14912)
$ErrorActionPreference = 'Stop'
$workspace = $PSScriptRoot
$log = Join-Path $workspace 'output/custom_range_reload.log'
try {
    $scraper = Get-Process -Id $ScraperProcessId -ErrorAction SilentlyContinue
    if ($scraper) { $scraper.WaitForExit() }
    $server = Get-CimInstance Win32_Process -Filter "ProcessId = $DashboardProcessId"
    if (-not $server -or $server.CommandLine -notlike '*uvicorn dashboard_api:app*') {
        throw 'Original dashboard process is no longer running; no process was stopped.'
    }
    $status = Invoke-RestMethod 'http://127.0.0.1:8502/api/status' -TimeoutSec 5
    if ($status.state -eq 'running') { throw 'Another scrape started; restart deferred to avoid interrupting it.' }
    $headers = @{'X-Field-Sales'='local'}
    $disabled = @{enabled=$false; minutes=$status.minutes} | ConvertTo-Json
    Invoke-RestMethod -Method Post 'http://127.0.0.1:8502/api/auto-sync' -Headers $headers -ContentType 'application/json' -Body $disabled | Out-Null
    Invoke-RestMethod -Method Post 'http://127.0.0.1:8502/api/live-mode' -Headers $headers -ContentType 'application/json' -Body '{"enabled":false}' | Out-Null
    Stop-Process -Id $DashboardProcessId
    Start-Process -FilePath (Get-Command python).Source -ArgumentList '-m','uvicorn','dashboard_api:app','--host','127.0.0.1','--port','8502' -WorkingDirectory $workspace -WindowStyle Hidden -RedirectStandardOutput (Join-Path $workspace 'output/modern_dashboard.log') -RedirectStandardError (Join-Path $workspace 'output/modern_dashboard_error.log')
    $ready = $false
    foreach ($attempt in 1..30) {
        Start-Sleep -Seconds 1
        try { Invoke-RestMethod 'http://127.0.0.1:8502/api/status' -TimeoutSec 2 | Out-Null; $ready=$true; break } catch {}
    }
    if (-not $ready) { throw 'Dashboard did not become ready; inspect modern_dashboard_error.log.' }
    $restore = @{enabled=$status.enabled; minutes=$status.minutes} | ConvertTo-Json
    Invoke-RestMethod -Method Post 'http://127.0.0.1:8502/api/auto-sync' -Headers $headers -ContentType 'application/json' -Body $restore | Out-Null
    'Custom date range API loaded. Refresh the browser to load the latest controls.' | Set-Content $log
} catch {
    $_.Exception.Message | Set-Content $log
}
