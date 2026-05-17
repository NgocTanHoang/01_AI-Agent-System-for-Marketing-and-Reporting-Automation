$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Resolve-Python {
  $candidates = @("python", "py")
  foreach ($candidate in $candidates) {
    $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
    if ($cmd) { return $candidate }
  }
  throw "Python was not found in PATH."
}

$python = Resolve-Python

if (-not (Test-Path ".venv\Scripts\python.exe")) {
  if ($python -eq "py") {
    & py -3.11 -m venv .venv
  } else {
    & $python -m venv .venv
  }
}

& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt

if (-not (Test-Path ".env") -and -not (Test-Path ".env.local")) {
  Copy-Item ".env.local.example" ".env.local"
}

& .\.venv\Scripts\python.exe scripts\load_demo_data.py --if-missing

Push-Location frontend
npm ci
Pop-Location

Write-Host "Setup complete."
Write-Host "Use .\scripts\dev.ps1 to start backend and frontend."
