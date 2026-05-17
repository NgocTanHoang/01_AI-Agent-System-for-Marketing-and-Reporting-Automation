$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
  throw "Virtual environment not found. Run .\scripts\setup.ps1 first."
}

if (-not (Test-Path ".env") -and -not (Test-Path ".env.local")) {
  Copy-Item ".env.local.example" ".env.local"
}

& .\.venv\Scripts\python.exe scripts\load_demo_data.py --if-missing | Out-Null

$backend = Start-Process -FilePath ".\.venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","app:app","--host","127.0.0.1","--port","8000","--reload" -WorkingDirectory $Root -PassThru
$frontend = Start-Process -FilePath "npm.cmd" -ArgumentList "run","dev","--","--host","127.0.0.1","--port","5173" -WorkingDirectory (Join-Path $Root "frontend") -PassThru

Write-Host "Backend:  http://127.0.0.1:8000"
Write-Host "Frontend: http://127.0.0.1:5173"
Write-Host "Backend PID: $($backend.Id)"
Write-Host "Frontend PID: $($frontend.Id)"
Write-Host "Stop them with: Stop-Process -Id $($backend.Id),$($frontend.Id)"
