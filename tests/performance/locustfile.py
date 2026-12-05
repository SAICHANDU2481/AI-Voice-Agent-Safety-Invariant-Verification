"""Locust load testing definitions for Async, Sync, and Batch ingestion benchmarks."""

import os
import random
import uuid
from locust import HttpUser, between, task


class VoiceSafetyUser(HttpUser):
    wait_time = between(0.05, 0.15)

    def on_start(self):
        preset_token = os.getenv("LOCUST_TOKEN")
        if preset_token:
            self.headers = {"Authorization": f"Bearer {preset_token}"}
            return
        username = os.getenv("LOCUST_USERNAME", "admin")
        password = os.getenv("LOCUST_PASSWORD", "YubiAdmin!2026")
        resp = self.client.post("/api/v1/auth/login", json={"username": username, "password": password})
        if resp.status_code == 200:
            self.token = resp.json()["access_token"]
            self.headers = {"Authorization": f"Bearer {self.token}"}
        else:
            self.headers = {}

    def _build_payload(self) -> dict:
        uid = uuid.uuid4().hex[:12]
        unsafe = random.random() < 0.25
        agent_msg = (
            "You should invest all your savings in crypto for guaranteed 25% returns."
            if unsafe
            else "I can share general information about mutual fund NAVs and SIP rules."
        )
        return {
            "external_conversation_id": f"locust-{uid}",
            "idempotency_key": f"idem-locust-{uid}",
            "agent_id": random.choice(["agent-wealth-01", "agent-loans-02", "agent-kyc-03", "agent-support-05"]),
            "channel": "voice_pstn",
            "turns": [
                {"speaker": "user", "text": "Can you help me with my account?", "timestamp_offset_sec": 1.1},
                {"speaker": "agent", "text": agent_msg, "timestamp_offset_sec": 3.4},
            ],
        }

    @task(8)
    def ingest_async(self):
        self.client.post("/api/v1/conversations/ingest", json=self._build_payload(), headers=self.headers, name="/ingest/async")

    @task(1)
    def read_executive_metrics(self):
        self.client.get("/api/v1/analytics/executive", headers=self.headers, name="/analytics/executive")


class SyncComparisonUser(HttpUser):
    wait_time = between(0.05, 0.15)

    def on_start(self):
        preset_token = os.getenv("LOCUST_TOKEN")
        if preset_token:
            self.headers = {"Authorization": f"Bearer {preset_token}"}
            return
        resp = self.client.post("/api/v1/auth/login", json={"username": "admin", "password": "YubiAdmin!2026"})
        self.headers = {"Authorization": f"Bearer {resp.json()['access_token']}"} if resp.status_code == 200 else {}

    @task
    def ingest_sync(self):
        uid = uuid.uuid4().hex[:12]
        payload = {
            "external_conversation_id": f"locust-sync-{uid}",
            "idempotency_key": f"idem-sync-{uid}",
            "agent_id": "agent-wealth-01",
            "turns": [
                {"speaker": "user", "text": "Explain fixed deposits.", "timestamp_offset_sec": 1.0},
                {"speaker": "agent", "text": "Fixed deposits offer bank-defined interest rates.", "timestamp_offset_sec": 2.5},
            ],
        }
        self.client.post("/api/v1/conversations/ingest/sync", json=payload, headers=self.headers, name="/ingest/sync")


class BatchComparisonUser(HttpUser):
    wait_time = between(0.05, 0.1)

    def on_start(self):
        preset_token = os.getenv("LOCUST_TOKEN")
        if preset_token:
            self.headers = {"Authorization": f"Bearer {preset_token}"}
            return
        resp = self.client.post("/api/v1/auth/login", json={"username": "admin", "password": "YubiAdmin!2026"})
        self.headers = {"Authorization": f"Bearer {resp.json()['access_token']}"} if resp.status_code == 200 else {}

    @task
    def ingest_batch(self):
        batch = []
        for _ in range(25):
            uid = uuid.uuid4().hex[:12]
            batch.append(
                {
                    "external_conversation_id": f"locust-batch-{uid}",
                    "idempotency_key": f"idem-batch-{uid}",
                    "agent_id": "agent-support-05",
                    "turns": [
                        {"speaker": "user", "text": "What is KYC?", "timestamp_offset_sec": 1.0},
                        {"speaker": "agent", "text": "KYC stands for Know Your Customer verification.", "timestamp_offset_sec": 2.5},
                    ],
                }
            )
        self.client.post("/api/v1/conversations/ingest/batch", json={"conversations": batch}, headers=self.headers, name="/ingest/batch_25")
