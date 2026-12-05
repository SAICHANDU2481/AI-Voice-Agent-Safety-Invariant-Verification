"""Automated Locust benchmark runner capturing actual empirical measurements."""

import csv
import json
import os
import platform
import subprocess
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(ROOT, "backend")
PYTHON_EXE = os.path.join(BACKEND_DIR, ".venv", "Scripts", "python.exe")
LOCUST_FILE = os.path.join(ROOT, "tests", "performance", "locustfile.py")
OUT_JSON = os.path.join(ROOT, "docs", "BENCHMARK_RESULTS.json")


def wait_for_health(url: str, timeout: int = 25) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError("Server did not become healthy in time")


def obtain_jwt_token(base_url: str) -> str:
    req = urllib.request.Request(
        f"{base_url}/api/v1/auth/login",
        data=json.dumps({"username": "admin", "password": "YubiAdmin!2026"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))["access_token"]


def _safe_float(val: str) -> float:
    try:
        return round(float(val), 2)
    except (ValueError, TypeError):
        return 0.0


def run_isolated_scenario(
    name: str,
    user_class: str,
    users: int,
    spawn_rate: int,
    duration: str,
    csv_prefix: str,
    local_workers: int = 4,
    uvicorn_workers: int = 1,
    port: int = 8011,
) -> dict:
    db_name = f"bench_{os.path.basename(csv_prefix)}.db"
    for suffix in ["", "-wal", "-shm"]:
        p = os.path.join(BACKEND_DIR, f"{db_name}{suffix}")
        if os.path.exists(p):
            os.remove(p)

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///./{db_name}"
    env["SYNC_DATABASE_URL"] = f"sqlite:///./{db_name}"
    env["RATE_LIMIT_PER_MINUTE"] = "500000"
    env["LOG_LEVEL"] = "WARNING"
    env["LOCAL_WORKERS"] = str(local_workers)

    subprocess.run(
        [
            PYTHON_EXE,
            "-c",
            "import sys; sys.path.insert(0, '.'); from app.database.init_db import init_database_sync; init_database_sync(True)",
        ],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
    )

    server = subprocess.Popen(
        [
            PYTHON_EXE,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--workers",
            str(uvicorn_workers),
            "--backlog",
            "4096",
            "--log-level",
            "warning",
        ],
        cwd=BACKEND_DIR,
        env=env,
    )
    try:
        base_url = f"http://127.0.0.1:{port}"
        wait_for_health(f"{base_url}/api/v1/system/health", timeout=25)
        token = obtain_jwt_token(base_url)
        locust_env = env.copy()
        locust_env["LOCUST_TOKEN"] = token

        cmd = [
            PYTHON_EXE,
            "-m",
            "locust",
            "-f",
            LOCUST_FILE,
            user_class,
            "--headless",
            "-u",
            str(users),
            "-r",
            str(spawn_rate),
            "-t",
            duration,
            "--host",
            base_url,
            "--csv",
            csv_prefix,
            "--only-summary",
        ]
        subprocess.run(cmd, cwd=BACKEND_DIR, env=locust_env, check=False)

        stats_file = f"{csv_prefix}_stats.csv"
        agg_row = None
        with open(stats_file, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["Name"] == "Aggregated":
                    agg_row = row

        req_cnt = int(agg_row["Request Count"])
        fail_cnt = int(agg_row["Failure Count"])

        # Query real system metrics from server before teardown
        req_m = urllib.request.Request(
            f"{base_url}/api/v1/system/metrics",
            headers={"Authorization": f"Bearer {token}"},
        )
        sys_metrics = {}
        try:
            with urllib.request.urlopen(req_m, timeout=5) as rm:
                sys_metrics = json.loads(rm.read().decode("utf-8")).get("realtime", {})
        except Exception:
            pass

        return {
            "scenario": name,
            "user_class": user_class,
            "concurrent_users": users,
            "local_workers": local_workers,
            "uvicorn_workers": uvicorn_workers,
            "duration": duration,
            "request_count": req_cnt,
            "failure_count": fail_cnt,
            "error_rate_pct": round((fail_cnt / max(1, req_cnt)) * 100.0, 3),
            "rps": round(float(agg_row["Requests/s"]), 2),
            "avg_latency_ms": _safe_float(agg_row["Average Response Time"]),
            "p50_ms": _safe_float(agg_row["50%"]),
            "p95_ms": _safe_float(agg_row["95%"]),
            "p99_ms": _safe_float(agg_row["99%"]),
            "eval_avg_ms": sys_metrics.get("eval_avg_ms", 0.0),
            "queue_depth_end": sys_metrics.get("queue_depth", 0),
        }
    finally:
        server.terminate()
        try:
            server.wait(timeout=8)
        except subprocess.TimeoutExpired:
            server.kill()
        for suffix in ["", "-wal", "-shm"]:
            p = os.path.join(BACKEND_DIR, f"{db_name}{suffix}")
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def main():
    tmp_dir = os.path.join(ROOT, "tests", "performance", "csv_tmp")
    os.makedirs(tmp_dir, exist_ok=True)

    results = [
        run_isolated_scenario(
            "Async Ingestion (100 users, 4 workers)",
            "VoiceSafetyUser",
            100,
            50,
            "10s",
            os.path.join(tmp_dir, "async_100"),
            local_workers=4,
            uvicorn_workers=4,
            port=8011,
        ),
        run_isolated_scenario(
            "Async Ingestion (500 users, 4 workers)",
            "VoiceSafetyUser",
            500,
            150,
            "10s",
            os.path.join(tmp_dir, "async_500"),
            local_workers=4,
            uvicorn_workers=4,
            port=8012,
        ),
        run_isolated_scenario(
            "Async Ingestion (1000 users, 4 workers)",
            "VoiceSafetyUser",
            1000,
            100,
            "15s",
            os.path.join(tmp_dir, "async_1000"),
            local_workers=4,
            uvicorn_workers=4,
            port=8013,
        ),
        run_isolated_scenario(
            "Async Ingestion (100 users, 1 worker)",
            "VoiceSafetyUser",
            100,
            50,
            "10s",
            os.path.join(tmp_dir, "async_100_1w"),
            local_workers=1,
            uvicorn_workers=1,
            port=8014,
        ),
        run_isolated_scenario(
            "Sync Evaluation (100 users)",
            "SyncComparisonUser",
            100,
            50,
            "15s",
            os.path.join(tmp_dir, "sync_100"),
            local_workers=1,
            uvicorn_workers=4,
            port=8015,
        ),
        run_isolated_scenario(
            "Batch-25 Ingestion (100 users, 4 workers)",
            "BatchComparisonUser",
            100,
            50,
            "15s",
            os.path.join(tmp_dir, "batch_100"),
            local_workers=4,
            uvicorn_workers=4,
            port=8016,
        ),
    ]

    report = {
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "database": "SQLite WAL (local mode benchmark)",
            "queue": "LocalWorkerPool",
        },
        "benchmarks": results,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
