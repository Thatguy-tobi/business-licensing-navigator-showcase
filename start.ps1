# Start the Navigator website: build the web pages if needed, run the server, and open the site.
# Easiest: double-click "Start Navigator.cmd" in this folder.
# Or, in PowerShell from this folder:   .\start.ps1
# The site is http://127.0.0.1:8000 (API docs at /docs). Close the window, or Ctrl+C in it, to stop.

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

# Build when there is no build yet, or when a page's source changed after the last build
$built = "$root\frontend\dist\index.html"
$stale = -not (Test-Path $built)
if (-not $stale) {
    $builtAt = (Get-Item $built).LastWriteTime
    $stale = [bool](Get-ChildItem "$root\frontend\src", "$root\frontend\index.html", "$root\docs\decisions\at-a-glance.md" -Recurse -File |
                    Where-Object { $_.LastWriteTime -gt $builtAt } | Select-Object -First 1)
}
if ($stale) {
    Write-Host "Building the web pages (about a minute)..."
    Push-Location "$root\frontend"
    if (-not (Test-Path "node_modules")) { npm install }
    npm run build
    Pop-Location
}

$site = "http://127.0.0.1:8000"
function Test-Server { try { (Invoke-WebRequest "$site/ping" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch { $false } }

# Already running (in another window, or started by Claude): just open the site
if (Test-Server) {
    Write-Host "The Navigator is already running. Opening $site"
    Start-Process $site
    exit
}

# Open the site in the browser as soon as the server answers (up to two minutes)
Start-Job -ArgumentList $site {
    param($site)
    for ($i = 0; $i -lt 120; $i++) {
        try { if ((Invoke-WebRequest "$site/ping" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { Start-Process $site; return } } catch {}
        Start-Sleep -Seconds 1
    }
} | Out-Null

& "$root\.venv\Scripts\python.exe" "$root\server\server.py"
