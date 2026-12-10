from datetime import date

import pytest

from app.config import load_decision_config
from app.consistency.auditor import audit
from app.contract.parser import parse_clauses
from app.contract.reasoner import build_contract_evidence
from app.contract.retriever import HybridRetriever
from app.facts import Facts, Photo
from app.fraud.aggregator import compute
from app.ingestion.loader import PolicyRegistry, load_contract_text
from app.schemas.evidence_store import ConsistencyStatus

CFG = load_decision_config()


def test_contract_split_into_five_clauses():
    cl = parse_clauses(load_contract_text(), "c.md")
    assert [c.clause_id for c in cl] == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    assert all(c.text and c.title for c in cl)


def test_retrieval_collision_returns_coverage_and_exclusion_candidates():
    r = HybridRetriever(parse_clauses(load_contract_text(), "c.md"))
    ev = build_contract_evidence(Facts(incident_type="collision", description="Lateral impact while parking."), r, "c.md")
    ids = {e.attributes["clause_id"] for e in ev}
    assert {"C-01", "C-03", "C-04", "C-05"} <= ids
    assert all(e.attributes["text"] and e.source_ref.startswith("c.md#") for e in ev)


def test_retrieval_mechanical_prefers_exclusion():
    r = HybridRetriever(parse_clauses(load_contract_text(), "c.md"))
    top = r.search("coverage mechanical failure engine breakdown without collision", k=1)[0]
    assert top.clause.clause_id == "C-02" and top.cosine > 0.3


def test_no_clause_is_invented_for_unrelated_query():
    r = HybridRetriever(parse_clauses(load_contract_text(), "c.md"))
    assert r.search("zebra quantum saxophone", k=3) == []


def test_policy_registry_alias_and_unknown():
    reg = PolicyRegistry.load()
    rid, pol = reg.resolve("POL-SYN-001")
    assert rid == "POL-SYN-AUTO-001" and pol["deductible_eur"] == 300 and "collision_damage" in pol["coverage_norm"]
    assert reg.resolve("POL-NOPE") == ("POL-NOPE", None) and reg.resolve(None) == (None, None)


def _facts(**kw):
    base = dict(incident_type="collision", incident_date=date(2026, 11, 17), declared_amount=1850.0, estimate_amount=1850.0,
                estimate_date=date(2026, 11, 18), estimate_zone="portiere gauche", description="Lateral impact.",
                photos=[Photo("ev-image-left-side-damage", "left-side", {"side"}, True, "moderate", 0.9, "portiere")])
    base.update(kw)
    return Facts(**base)


def test_clean_claim_only_prior():
    f = compute(_facts(), CFG)
    assert f.score == CFG["fraud"]["prior"] and f.level == "low" and f.indicators == []


def test_amount_mismatch_weight_grows_with_deviation():
    small = compute(_facts(declared_amount=2300.0), CFG).score
    large = compute(_facts(declared_amount=9800.0), CFG).score
    assert 0.05 < small < large


def test_amount_within_tolerance_not_flagged():
    assert compute(_facts(declared_amount=1900.0), CFG).indicators == []


def test_estimate_before_incident_and_hedging_and_duplicate():
    f = compute(_facts(estimate_date=date(2026, 11, 10), description="Alleged overnight incident", duplicates=["CLM-OLD"]), CFG)
    names = {i["name"] for i in f.indicators}
    assert {"estimate_before_incident", "narrative_hedging", "duplicate_claim"} <= names
    assert all(i["evidence"] and i["description"] for i in f.indicators)  # every indicator is explained and sourced


def test_score_is_probability_like_and_monotonic():
    s1 = compute(_facts(duplicates=["a"]), CFG).score
    s2 = compute(_facts(duplicates=["a"], declared_amount=9800.0), CFG).score
    assert s1 < s2 <= 1.0


def test_unknown_level_when_evidence_missing_and_not_a_fraud_signal():
    f = compute(_facts(estimate_amount=None, estimate_date=None, estimate_zone=None), CFG)
    assert f.level == "unknown" and any("not a fraud signal" in s for s in f.signals)


def test_consistency_all_consistent():
    f = _facts(effective_from=date(2026, 1, 1), effective_to=date(2026, 12, 31))
    assert audit(f, CFG).status == ConsistencyStatus.CONSISTENT


def test_consistency_inconsistent_dates_and_amount():
    f = _facts(effective_from=date(2026, 1, 1), effective_to=date(2026, 12, 31), estimate_date=date(2026, 11, 1), declared_amount=9800.0)
    c = audit(f, CFG)
    assert c.status == ConsistencyStatus.INCONSISTENT
    states = {x["code"]: x["state"] for x in c.checks}
    assert states["estimate_date_vs_incident"] == states["amount_vs_estimate"] == "inconsistent"


def test_consistency_missing_is_ambiguous():
    f = _facts(effective_from=date(2026, 1, 1), effective_to=date(2026, 12, 31), estimate_amount=None, estimate_date=None, estimate_zone=None)
    assert audit(f, CFG).status == ConsistencyStatus.AMBIGUOUS


def test_police_date_mismatch_detected():
    f = _facts(effective_from=date(2026, 1, 1), effective_to=date(2026, 12, 31), police_date=date(2026, 11, 20))
    assert any(c["code"] == "police_date_vs_incident" and c["state"] == "inconsistent" for c in audit(f, CFG).checks)
    assert "police_date_mismatch" in {i["name"] for i in compute(f, CFG).indicators}
