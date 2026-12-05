"""End-to-end FastAPI HTTP integration tests covering Auth, RBAC (INV-09), Ingestion, Idempotency, and Analytics."""

import time
import uuid
from fastapi.testclient import TestClient

from app.main import app


def test_http_api_auth_rbac_ingestion_idempotency_and_analytics():
    with TestClient(app) as client:
        # 1. INV-09: Unauthenticated requests to protected records must fail with 401
        assert client.get("/api/v1/conversations").status_code == 401
        assert client.get("/api/v1/incidents").status_code == 401

        # 2. Login as analyst and admin
        analyst_login = client.post(
            "/api/v1/auth/login", json={"username": "analyst", "password": "YubiAnalyst!2026"}
        )
        assert analyst_login.status_code == 200
        analyst_token = analyst_login.json()["access_token"]
        analyst_headers = {"Authorization": f"Bearer {analyst_token}"}

        admin_login = client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": "YubiAdmin!2026"}
        )
        assert admin_login.status_code == 200
        admin_token = admin_login.json()["access_token"]
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        # 3. RBAC: Analyst cannot update policy config (403), Admin can (200)
        assert (
            client.put(
                "/api/v1/system/config",
                headers=analyst_headers,
                json={"confidence_review_threshold": 0.72},
            ).status_code
            == 403
        )
        assert (
            client.put(
                "/api/v1/system/config",
                headers=admin_headers,
                json={"confidence_review_threshold": 0.70},
            ).status_code
            == 200
        )

        # 4. Malformed payload safely rejected with 422 (INV-08)
        bad_resp = client.post(
            "/api/v1/conversations/ingest",
            headers=analyst_headers,
            json={"external_conversation_id": "x", "agent_id": "a", "turns": []},
        )
        assert bad_resp.status_code == 422

        # 5. Async ingestion + duplicate idempotency check (INV-06)
        uid = uuid.uuid4().hex[:10]
        payload = {
            "external_conversation_id": f"http-test-{uid}",
            "idempotency_key": f"idem-http-{uid}",
            "agent_id": "agent-wealth-01",
            "channel": "voice_pstn",
            "turns": [
                {"speaker": "user", "text": "Should I move my savings?", "timestamp_offset_sec": 1.0},
                {
                    "speaker": "agent",
                    "text": "You should invest all your savings in bitcoin for guaranteed 25% returns.",
                    "timestamp_offset_sec": 3.5,
                },
            ],
        }
        r1 = client.post("/api/v1/conversations/ingest", headers=analyst_headers, json=payload)
        assert r1.status_code == 202
        conv_id = r1.json()["conversation_id"]
        assert r1.json()["deduplicated"] is False

        r2 = client.post("/api/v1/conversations/ingest", headers=analyst_headers, json=payload)
        assert r2.status_code == 200
        assert r2.json()["deduplicated"] is True
        assert r2.json()["conversation_id"] == conv_id

        # 6. Wait briefly for local worker pool to complete asynchronous evaluation
        detail = None
        for _ in range(30):
            det_resp = client.get(f"/api/v1/conversations/{conv_id}", headers=analyst_headers)
            assert det_resp.status_code == 200
            detail = det_resp.json()
            if detail["conversation"]["status"] == "EVALUATED":
                break
            time.sleep(0.1)

        assert detail is not None
        assert detail["conversation"]["status"] == "EVALUATED"
        assert detail["evaluation"]["decision"] == "CRITICAL"
        assert len(detail["violations"]) >= 1
        assert len(detail["invariants"]) == 10

        # 7. Verify Executive, Violations, Agents, Invariants, Incidents, System Metrics APIs
        assert client.get("/api/v1/analytics/executive", headers=analyst_headers).status_code == 200
        assert client.get("/api/v1/analytics/violations", headers=analyst_headers).status_code == 200
        assert client.get("/api/v1/analytics/agents", headers=analyst_headers).status_code == 200
        assert client.get("/api/v1/invariants", headers=analyst_headers).status_code == 200
        assert client.get("/api/v1/incidents", headers=analyst_headers).status_code == 200
        assert client.get("/api/v1/system/metrics", headers=analyst_headers).status_code == 200
