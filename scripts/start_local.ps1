# Lightweight local dev startup script (< 3 minutes end-to-end without Docker)
$ErrorActionPreference = "Stop"

Write-Host "1. Bootstrapping local SQLite database and seeding RBAC/invariants..." -ForegroundColor Cyan
Push-Location "$PSScriptRoot\..\backend"
.\.venv\Scripts\python.exe ..\scripts\bootstrap_db.py

if (-not (Test-Path "yubi_safety_local.db")) {
    Write-Host "Database missing, initializing..." -ForegroundColor Yellow
}

Write-Host "2. Seeding 200 synthetic sample conversations for immediate dashboard visibility..." -ForegroundColor Cyan
if (-not (Test-Path "..\sample_data\sample_conversations_120.jsonl")) {
    .\.venv\Scripts\python.exe ..\scripts\generate_synthetic_data.py
}
.\.venv\Scripts\python.exe ..\scripts\evaluate_synthetic_benchmark.py --file ..\sample_data\sample_conversations_120.jsonl --limit 120

Write-Host "3. Starting FastAPI backend on http://127.0.0.1:8000..." -ForegroundColor Green
$backendProc = Start-Process -FilePath ".\.venv\Scripts\python.exe" -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -PassThru
Pop-Location

Write-Host "4. Starting React Vite dashboard on http://localhost:5173..." -ForegroundColor Green
Push-Location "$PSScriptRoot\..\frontend"
npm run dev
Pop-Location
