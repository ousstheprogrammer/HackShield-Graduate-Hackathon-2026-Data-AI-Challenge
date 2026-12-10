import ast
import builtins
import dataclasses
import json
import pathlib

import pytest

from app.arbiter import arbiter as arb_mod
from app.arbiter.arbiter import arbitrate
from app.arbiter.citation_validator import enforce, validate_decision
from app.config import REPO_ROOT, load_decision_config
from app.ingestion.loader import load_synthetic_dataset
from app.orchestrator import analyze
from app.schemas.common import Decision, ErrorState
from app.schemas.evidence_store import EvidenceStore

CFG = load_decision_config()
APP = pathlib.Path(arb_mod.__file__).resolve().parents[1]
FORBIDDEN = {"os", "io", "pathlib", "shutil", "sqlite3", "socket", "subprocess", "requests", "httpx", "glob", "tempfile", "urllib"}
BLIND_MODULES = ["schemas/__init__.py", "arbiter/arbiter.py", "arbiter/citation_validator.py", "facts.py", "lexicon.py", "schemas/evidence_store.py", "schemas/decision.py", "schemas/common.py"]


@pytest.mark.parametrize("rel", BLIND_MODULES)
def test_arbiter_modules_import_no_io_libraries(rel):
    """Static check: the arbiter's whole import closure is free of file/network/db libraries."""
    tree = ast.parse((APP / rel).read_text(encoding="utf-8"))
    mods, internal = set(), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            (internal if n.level else mods).add(n.module.split(".")[0])
    assert not (mods & FORBIDDEN), mods & FORBIDDEN
    assert not (internal & {"specialists", "ingestion", "storage", "orchestrator", "config", "pdflib"}), internal
    assert "contract_check" not in internal


def _store(ctx, cid):
    c = next(c for c in load_synthetic_dataset() if c.claim_id == cid)
    return EvidenceStore.model_validate(json.loads(json.dumps(analyze(c, ctx).store.to_contract_dict())))


@pytest.mark.parametrize("cid,expected", [("CLM-SYN-001", "covered"), ("CLM-SYN-002", "human_review"), ("CLM-SYN-003", "human_review"), ("CLM-SYN-004", "not_covered")])
def test_arbiter_works_with_all_io_disabled(ctx, monkeypatch, cid, expected):
    """Dynamic check: the arbiter decides from the EvidenceStore alone, even if every raw-file access raises."""
    store = _store(ctx, cid)

    def boom(*a, **k):
        raise AssertionError("arbiter attempted file access")

    monkeypatch.setattr(builtins, "open", boom)
    monkeypatch.setattr(pathlib.Path, "read_text", boom)
    monkeypatch.setattr(pathlib.Path, "read_bytes", boom)
    monkeypatch.setattr(pathlib.Path, "exists", boom)
    assert arbitrate(store, CFG).decision.value == expected


def test_arbiter_decision_depends_only_on_store(ctx):
    store = _store(ctx, "CLM-SYN-001")
    assert arbitrate(store, CFG).decision == Decision.COVERED
    tampered = store.model_copy(deep=True)
    for e in tampered.evidences:
        if e.evidence_id == "ev-form-incident-type":
            e.attributes["incident_type"] = "mechanical_failure"
    assert arbitrate(tampered, CFG).decision == Decision.NOT_COVERED  # change the evidence -> change the decision


def test_valid_decisions_have_no_citation_problems(ctx):
    for cid in ("CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"):
        store = _store(ctx, cid)
        assert validate_decision(store, arbitrate(store, CFG)) == []


def test_invented_evidence_id_is_rejected_and_observable(ctx):
    store = _store(ctx, "CLM-SYN-001")
    d = arbitrate(store, CFG)
    bad = d.model_copy(update={"citations": [*d.citations, "ev-made-up-9"]})
    fixed, problems = enforce(store, bad)
    assert problems and fixed.error_state == ErrorState.CITATION_INVALID and fixed.decision == Decision.HUMAN_REVIEW and fixed.needs_human_review
    assert fixed.decision_trace[-1]["rule"] == "citation_validation" and fixed.decision_trace[-1]["result"] == "rejected"


def test_invented_clause_is_rejected(ctx):
    store = _store(ctx, "CLM-SYN-004")
    d = arbitrate(store, CFG)
    assert enforce(store, d.model_copy(update={"citations": ["C-99"]}))[1]


def test_covered_without_deductible_clause_fails_L3(ctx):
    store = _store(ctx, "CLM-SYN-001")
    d = arbitrate(store, CFG)
    weak = d.model_copy(update={"citations": [c for c in d.citations if c != "C-05"]})
    assert any(p.startswith("L3") for p in validate_decision(store, weak))


def test_pipeline_rejects_a_faulty_arbiter(ctx):
    """An arbiter that cites something not in the EvidenceStore must be stopped by the pipeline."""
    def faulty(store, cfg):
        d = arbitrate(store, cfg)
        return d.model_copy(update={"citations": [*d.citations, "ev-hallucinated"]})
    c = next(c for c in load_synthetic_dataset() if c.claim_id == "CLM-SYN-001")
    r = analyze(c, dataclasses.replace(ctx, arbiter=faulty))
    assert r.decision.error_state == ErrorState.CITATION_INVALID and r.citation_problems and r.decision.decision == Decision.HUMAN_REVIEW


def test_missing_clause_means_no_citable_conclusion(ctx):
    """If the contract clause is absent from the store, the arbiter must not invent it."""
    store = _store(ctx, "CLM-SYN-004")
    store.evidences = [e for e in store.evidences if not e.evidence_id.startswith("ev-contract-")]
    d = arbitrate(store, CFG)
    assert d.decision == Decision.HUMAN_REVIEW and "exclusion clause" in d.explanation
