"""FastAPI smoke tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from retailmind.db.connection import ensure_database


@pytest.fixture(scope="module")
def client():
    ensure_database()
    from retailmind.api.app import app

    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_dashboard(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "RetailMind AI" in r.text


def test_ask_endpoint(client):
    r = client.post(
        "/api/ask",
        json={
            "question": "Top 5 products in France in November 2011",
            "prefer_llm": False,
            "use_agents": True,
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["plan"]["intent"] == "top_products"
    assert data["result"]["rows"]
