$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

& .\.venv\Scripts\python.exe scripts\preflight.py
& .\.venv\Scripts\python.exe scripts\smoke_local.py --mode mock
