import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import REPO_ROOT, Settings
from app.main import create_app

DATA = REPO_ROOT / "data"


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(Settings(db_path=tmp_path / "f.db", upload_dir=tmp_path / "up", max_upload_mb=1)))


def _new(client, **over):
    body = {"policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17", "incident_type": "collision",
            "description": "Lateral impact while parking.", "estimated_amount_eur": 1850, **over}
    r = client.post("/api/claims", json=body)
    assert r.status_code == 201
    return r.json()["claim_id"]


def _up(client, cid, path: Path, name=None, mime=None):
    return client.post(f"/api/claims/{cid}/documents", files={"file": (name or path.name, path.read_bytes(), mime or "application/octet-stream")})


def test_full_workflow_covered_claim(client, record_case):
    cid = _new(client)
    assert client.get(f"/api/claims/{cid}").json()["status"] == "RECEIVED"
    assert _up(client, cid, DATA / "sample-claim/repair-estimate.txt", mime="text/plain").status_code == 201
    assert _up(client, cid, DATA / "sample-claim/damage-left-side.svg", mime="image/svg+xml").status_code == 201
    r = client.post(f"/api/claims/{cid}/analyze")
    assert r.status_code == 200, r.text
    body = r.json()
    ok = body["decision"]["decision"] == "covered" and body["status"] == "COMPLETED"
    record_case("API-FLOW-1", "Upload estimate + photo, analyze via REST API", {"decision": "covered", "status": "COMPLETED"},
                {"decision": body["decision"]["decision"], "status": body["status"]}, ok, body["decision"]["explanation"])
    assert ok and body["decision"]["eligible_amount_eur"] == 1550.0
    for ep in ("results", "evidence", "fraud-analysis", "decision", "audit"):
        assert client.get(f"/api/claims/{cid}/{ep}").status_code == 200, ep
    fa = client.get(f"/api/claims/{cid}/fraud-analysis").json()
    assert fa["risk_level"] == "low" and "not proof" in fa["note"]
    audit = client.get(f"/api/claims/{cid}/audit").json()
    comps = {e["component"] for e in audit["events"]}
    assert audit["chain_valid"] and {"claims_api", "ingestion", "document_agent", "image_agent", "fraud_aggregator", "consistency_auditor", "contract_reasoner", "arbiter", "orchestrator"} <= comps
    assert all(e["version"] and e["ts"] for e in audit["events"])  # timestamps and component versions
    assert client.get("/api/claims", params={"status": "COMPLETED"}).json()[0]["decision"] == "covered"


def test_invalid_uploads_rejected_with_error_state(client):
    cid = _new(client)
    r = _up(client, cid, DATA / "sample-claim/claim.json", name="claim.json")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unsupported_extension"
    r = client.post(f"/api/claims/{cid}/documents", files={"file": ("x.png", b"not a png", "image/png")})
    assert r.status_code == 422 and r.json()["detail"]["error_state"] == "invalid_input"
    r = client.post(f"/api/claims/{cid}/documents", files={"file": ("x.png", b"\x89PNG\r\n\x1a\nxx", "image/png")})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "corrupted_file"
    r = client.post(f"/api/claims/{cid}/documents", files={"file": ("x.txt", b"hello", "image/png")})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "mime_mismatch"
    assert client.get(f"/api/claims/{cid}").json()["documents"] == []  # nothing invalid is kept
    assert any(e["event"] == "document_rejected" for e in client.get(f"/api/claims/{cid}/audit").json()["events"])


def test_oversize_upload_413(client):
    cid = _new(client)
    r = client.post(f"/api/claims/{cid}/documents", files={"file": ("big.txt", b"a" * (1024 * 1024 + 10), "text/plain")})
    assert r.status_code == 413


def test_hostile_filename_is_sanitised(client, tmp_path):
    cid = _new(client)
    r = client.post(f"/api/claims/{cid}/documents", files={"file": ("../../evil.txt", b"hello", "text/plain")})
    assert r.status_code == 201 and r.json()["filename"] == "evil.txt"
    assert not (tmp_path / "evil.txt").exists() and (tmp_path / "up" / cid / "evil.txt").exists()


def test_missing_documents_go_to_human_review(client):
    cid = _new(client)
    body = client.post(f"/api/claims/{cid}/analyze").json()
    assert body["decision"]["decision"] == "human_review" and body["status"] == "HUMAN_REVIEW"
    assert set(body["decision"]["missing_information"]) == {"repair_estimate", "damage_photo"}


def test_results_before_analysis_409(client):
    cid = _new(client)
    assert client.get(f"/api/claims/{cid}/results").status_code == 409
    assert client.post("/api/claims/CLM-NOPE/analyze").status_code == 404


def test_duplicate_claims_flagged_via_history(client):
    a, b = _new(client), _new(client)
    for cid in (a, b):
        _up(client, cid, DATA / "sample-claim/repair-estimate.txt"); _up(client, cid, DATA / "sample-claim/damage-left-side.svg")
    client.post(f"/api/claims/{a}/analyze")
    r = client.post(f"/api/claims/{b}/analyze").json()
    assert "duplicate_claim" in {i["name"] for i in r["evidence_store"]["fraud"]["indicators"]}
    assert r["decision"]["route"] == "fraud_review"


def test_human_review_flow_logged(client):
    cid = _new(client)
    client.post(f"/api/claims/{cid}/analyze")
    assert client.post(f"/api/claims/{cid}/review", json={"reviewer": "alice", "action": "override", "comment": "ok"}).status_code == 422
    r = client.post(f"/api/claims/{cid}/review", json={"reviewer": "alice", "action": "request_info", "comment": "Please send the repair estimate."})
    assert r.status_code == 200 and r.json()["status"] == "HUMAN_REVIEW"
    r = client.post(f"/api/claims/{cid}/review", json={"reviewer": "alice", "action": "override", "final_decision": "not_covered", "comment": "Policy checked manually."})
    assert r.json()["status"] == "COMPLETED" and len(r.json()["reviews"]) == 2
    ev = [e for e in client.get(f"/api/claims/{cid}/audit").json()["events"] if e["component"] == "human_review"]
    assert [e["event"] for e in ev] == ["review_request_info", "review_override"]
    assert ev[1]["payload"]["automated_decision"] == "human_review" and ev[1]["payload"]["final_decision"] == "not_covered"
    assert client.get(f"/api/claims/{cid}/decision").json()["decision"] == "human_review"  # automated result is preserved, never overwritten


def test_review_requires_analysis(client):
    assert client.post(f"/api/claims/{_new(client)}/review", json={"reviewer": "a", "action": "confirm", "comment": "abc"}).status_code == 409


def test_demo_load_and_stats(client):
    out = client.post("/api/demo/load").json()
    assert {o["claim_id"]: o["decision"] for o in out} == {"CLM-SYN-001": "covered", "CLM-SYN-002": "human_review", "CLM-SYN-003": "human_review", "CLM-SYN-004": "not_covered"}
    assert all(o.get("skipped") for o in client.post("/api/demo/load").json())  # idempotent
    s = client.get("/api/stats").json()
    assert s["total"] == s["processed"] == 4 and s["covered"] == 1 and s["not_covered"] == 1 and s["fraud_review"] == 1 and s["requiring_review"] == 2
    assert s["avg_processing_ms"] > 0 and sum(s["fraud_level_distribution"].values()) == 4


def test_analysis_failure_sets_failed_status(client, monkeypatch):
    import app.main as m
    cid = _new(client)
    monkeypatch.setattr(m, "analyze", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert client.post(f"/api/claims/{cid}/analyze").status_code == 500
    assert client.get(f"/api/claims/{cid}").json()["status"] == "FAILED"
    assert any(e["event"] == "analysis_failed" for e in client.get(f"/api/claims/{cid}/audit").json()["events"])


def test_document_preview_only_for_registered_files(client):
    cid = _new(client)
    _up(client, cid, DATA / "sample-claim/repair-estimate.txt")
    r = client.get(f"/api/claims/{cid}/documents/repair-estimate.txt")
    assert r.status_code == 200 and "1850" in r.text and r.headers["x-content-type-options"] == "nosniff"
    assert client.get(f"/api/claims/{cid}/documents/other.txt").status_code == 404
    assert client.get(f"/api/claims/{cid}/documents/..%2F..%2Fetc%2Fpasswd").status_code == 404
