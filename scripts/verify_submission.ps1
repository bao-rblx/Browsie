$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "1/4 Backend lint (ruff)..." -ForegroundColor Cyan
Push-Location "$Root\backend"
.\.venv\Scripts\ruff.exe check app tests
if ($LASTEXITCODE -ne 0) { throw "Ruff failed" }

Write-Host "2/4 Backend tests (pytest)..." -ForegroundColor Cyan
.\.venv\Scripts\python.exe -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Pytest failed" }
Pop-Location

Write-Host "3/4 Extension lint & tests..." -ForegroundColor Cyan
Push-Location "$Root\extension"
npm run lint
if ($LASTEXITCODE -ne 0) { throw "Extension lint failed" }
npm test
if ($LASTEXITCODE -ne 0) { throw "Extension tests failed" }
Pop-Location

Write-Host "4/4 Checking secret hygiene (.env)..." -ForegroundColor Cyan
if (Test-Path "$Root\backend\.env") {
    Write-Warning "backend\.env exists locally; ensure it is NOT included in any manual ZIP."
}
Write-Host "All checks passed." -ForegroundColor Green
