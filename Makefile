.PHONY: run local test benchmark

# One-command production Docker execution (<3 min build & run)
run:
	docker compose up --build

# One-command lightweight local execution (no Docker required)
local:
	powershell -ExecutionPolicy Bypass -File scripts/start_local.ps1

# Automated test suite (unit, invariants, property-based, adversarial, chaos, HTTP)
test:
	cd backend && .venv\Scripts\python.exe -m pytest ..\tests -v

# Locust load benchmarks
benchmark:
	backend\.venv\Scripts\python.exe scripts\run_benchmarks.py
