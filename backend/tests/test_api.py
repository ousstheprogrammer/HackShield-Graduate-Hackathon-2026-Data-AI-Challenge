import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client(tmp_path):
    s = Settings(db_path=tmp_path / "api.db", upload_dir=tmp_path / "up")
    return TestClient(create_app(s))


VALID = {"policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17",
         "description": "Lateral impact while parking.", "estimated_amount_eur": 1850}


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_swagger_docs_available(client):
    assert client.get("/docs").status_code == 200
    assert "/api/claims" in client.get("/openapi.json").json()["paths"]


def test_create_get_list_and_audit(client):
    r = client.post("/api/claims", json=VALID)
    assert r.status_code == 201
    cid = r.json()["claim_id"]
    assert r.json()["status"] == "RECEIVED"
    assert client.get(f"/api/claims/{cid}").json()["metadata"]["estimated_amount_eur"] == 1850
    assert [c["claim_id"] for c in client.get("/api/claims").json()] == [cid]
    audit = client.get(f"/api/claims/{cid}/audit").json()
    assert audit["chain_valid"] is True and audit["events"][0]["event"] == "claim_created"


@pytest.mark.parametrize("patch", [
    {"estimated_amount_eur": -5},
    {"incident_date": "not-a-date"},
    {"description": ""},
    {"unexpected": "field"},
])
def test_invalid_payload_422(client, patch):
    assert client.post("/api/claims", json={**VALID, **patch}).status_code == 422


def test_unknown_claim_404(client):
    assert client.get("/api/claims/CLM-NOPE").status_code == 404
    assert client.get("/api/claims/CLM-NOPE/audit").status_code == 404


def test_invalid_status_filter_422(client):
    assert client.get("/api/claims", params={"status": "BOGUS"}).status_code == 422
