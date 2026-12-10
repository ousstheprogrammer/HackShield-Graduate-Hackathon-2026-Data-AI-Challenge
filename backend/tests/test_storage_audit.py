import json
import sqlite3

import pytest

from app.audit import AuditTrail
from app.config import REPO_ROOT
from app.schemas import ClaimStatus, EvidenceStore
from app.storage import Database


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "t.db")


def test_claim_lifecycle(db):
    c = db.create_claim({"x": 1})
    assert c["status"] == "RECEIVED" and c["claim_id"].startswith("CLM-")
    db.set_status(c["claim_id"], ClaimStatus.PROCESSING)
    assert db.get_claim(c["claim_id"])["status"] == "PROCESSING"
    assert [x["claim_id"] for x in db.list_claims(ClaimStatus.PROCESSING)] == [c["claim_id"]]
    assert db.list_claims(ClaimStatus.FAILED) == []
    with pytest.raises(KeyError):
        db.set_status("CLM-NOPE", ClaimStatus.FAILED)


def test_evidence_store_persisted_validated(db):
    raw = json.loads((REPO_ROOT / "data/sample-claim/expected-evidence-store.json").read_text(encoding="utf-8"))
    store = EvidenceStore.model_validate(raw)
    db.create_claim({}, claim_id=store.claim_id)
    db.save_evidence_store(store)
    db.save_evidence_store(store)  # upsert
    assert db.get_evidence_store(store.claim_id).to_contract_dict() == raw
    assert db.get_evidence_store("CLM-NONE") is None


def test_audit_chain_valid_then_tamper_detected(db):
    c = db.create_claim({})["claim_id"]
    a = AuditTrail(db)
    for i in range(3):
        a.record(c, "test", f"event_{i}", {"i": i})
    assert len(a.events(c)) == 3 and a.verify(c)
    with sqlite3.connect(db.path) as con:
        con.execute("UPDATE audit_events SET payload_json='{\"i\": 99}' WHERE event='event_1'")
    assert not a.verify(c)


def test_audit_chain_detects_deleted_event(db):
    c = db.create_claim({})["claim_id"]
    a = AuditTrail(db)
    for i in range(3):
        a.record(c, "test", f"event_{i}")
    with sqlite3.connect(db.path) as con:
        con.execute("DELETE FROM audit_events WHERE event='event_1'")
    assert not a.verify(c)
