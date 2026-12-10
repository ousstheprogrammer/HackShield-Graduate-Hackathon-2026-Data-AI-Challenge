import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import REPO_ROOT
from app.schemas import CheckState, CitationError, ConsistencyStatus, EvidenceStore, aggregate_consistency
from app.schemas.contract_check import validate_against_contract

SCHEMA = REPO_ROOT / "contracts" / "evidence-store.schema.json"
EXPECTED = REPO_ROOT / "data" / "sample-claim" / "expected-evidence-store.json"


def _expected() -> dict:
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


def test_official_expected_store_round_trips_exactly():
    raw = _expected()
    store = EvidenceStore.model_validate(raw)
    assert store.to_contract_dict() == raw


def test_official_expected_store_passes_official_json_schema():
    validate_against_contract(EvidenceStore.model_validate(_expected()).to_contract_dict(), SCHEMA)


def test_bad_evidence_id_rejected():
    raw = _expected()
    raw["evidences"][0]["evidence_id"] = "EV_Bad Id"
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(raw)


def test_duplicate_ids_rejected():
    raw = _expected()
    raw["evidences"].append(dict(raw["evidences"][0]))
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(raw)


@pytest.mark.parametrize("field,value", [("confidence", 1.2), ("confidence", -0.1)])
def test_confidence_bounds(field, value):
    raw = _expected()
    raw["evidences"][0][field] = value
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(raw)


def test_fraud_score_bounds_are_0_to_1():
    raw = _expected()
    raw["fraud"]["score"] = 72  # master-prompt style 0-100 value must be refused
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(raw)


def test_unknown_source_type_rejected():
    raw = _expected()
    raw["evidences"][0]["source_type"] = "video"
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(raw)


def test_citation_validation_detects_invented_id():
    store = EvidenceStore.model_validate(_expected())
    store.require_ids(["ev-form-incident-date", "ev-pdf-estimate-amount"])  # ok
    with pytest.raises(CitationError) as exc:
        store.require_ids(["ev-form-incident-date", "ev-made-up"])
    assert exc.value.missing == ["ev-made-up"]


def test_aggregate_consistency_mapping():
    C = CheckState
    assert aggregate_consistency([C.CONSISTENT, C.CONSISTENT]) == ConsistencyStatus.CONSISTENT
    assert aggregate_consistency([C.CONSISTENT, C.MISSING]) == ConsistencyStatus.AMBIGUOUS
    assert aggregate_consistency([C.UNVERIFIABLE]) == ConsistencyStatus.AMBIGUOUS
    assert aggregate_consistency([C.MISSING, C.INCONSISTENT]) == ConsistencyStatus.INCONSISTENT
    assert aggregate_consistency([]) == ConsistencyStatus.AMBIGUOUS
