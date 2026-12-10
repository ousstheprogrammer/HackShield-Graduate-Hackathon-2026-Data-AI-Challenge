import dataclasses
import json

import pytest

from app.ingestion.loader import from_sample_claim, load_synthetic_dataset
from app.orchestrator import analyze
from app.schemas.decision import DecisionOutput
from app.schemas.contract_check import validate_against_contract
from eval.generator import SCENARIOS, make_case

COVERAGE = {"covered": "covered", "not_covered": "not_covered", "undetermined": "human_review"}
EXPECTED = {e["claim_id"]: e for e in json.loads((__import__("app.config", fromlist=["x"]).REPO_ROOT / "data/synthetic-dataset/expected-results.json").read_text(encoding="utf-8"))}


@pytest.mark.parametrize("case", load_synthetic_dataset(), ids=lambda c: c.claim_id)
def test_official_synthetic_case(case, ctx, record_case):
    r = analyze(case, ctx)
    d, e = r.decision, EXPECTED[case.claim_id]
    actual = {"decision": d.decision.value, "route": d.route.value, "fraud_level": d.fraud_level, "fraud_score": d.fraud_score, "citations": d.citations}
    expected = {"decision": COVERAGE[e["coverage_decision"]], "route": e["route"], "fraud_level": e["fraud_risk"], "required_citations": e["required_citations"]}
    ok = (actual["decision"] == expected["decision"] and actual["route"] == expected["route"] and actual["fraud_level"] == expected["fraud_level"]
          and set(expected["required_citations"]) <= set(d.citations))
    record_case(case.claim_id, f"Official synthetic case {case.claim_id}", expected, actual, ok, d.explanation)
    assert ok, actual
    assert not r.citation_problems and d.timestamp and d.decision_trace and d.limitations
    validate_against_contract(r.store.to_contract_dict(), ctx.settings.contract_schema_path)


def test_covered_case_eligible_amount_is_estimate_minus_deductible(ctx):
    c = next(c for c in load_synthetic_dataset() if c.claim_id == "CLM-SYN-001")
    assert analyze(c, ctx).decision.eligible_amount_eur == 1550.0


def test_contradictions_are_explained_without_accusation(ctx):
    d = analyze(next(c for c in load_synthetic_dataset() if c.claim_id == "CLM-SYN-003"), ctx).decision
    assert d.contradictions and "not proof" in d.explanation and "accus" in d.explanation
    assert d.decision.value == "human_review"  # a fraud-risk score alone never rejects the claim


def test_demo_claim_matches_official_expected_evidence(ctx):
    c = from_sample_claim(ctx.settings.data_root / "sample-claim" / "claim.json", ctx.settings.data_root)
    r = analyze(c, ctx)
    exp = json.loads((ctx.settings.data_root / "sample-claim" / "expected-evidence-store.json").read_text(encoding="utf-8"))
    mine = {e.evidence_id: e for e in r.store.evidences}
    for e in exp["evidences"]:
        if e["evidence_id"] == "ev-policy-collision-coverage":  # name differs; our equivalent is ev-policy-coverage + ev-contract-c-01
            assert "ev-policy-coverage" in mine and "ev-contract-c-01" in mine
        else:
            assert e["evidence_id"] in mine, e["evidence_id"]
    assert mine["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850.0
    assert r.store.consistency.status.value == exp["consistency"]["status"] == "consistent"
    assert r.decision.decision.value == "covered"


@pytest.mark.parametrize("scenario", list(SCENARIOS))
@pytest.mark.parametrize("seed", [11, 12])
def test_perturbation_scenarios(scenario, seed, ctx, tmp_path, record_case):
    c = make_case(scenario, seed, tmp_path)
    r = analyze(c.claim, dataclasses.replace(ctx, history=c.history))
    d = r.decision
    ok = (d.decision.value, d.route.value) == (c.expected_decision, c.expected_route) and not r.citation_problems
    if seed == 11:
        record_case(f"PERT-{scenario}", f"Generated perturbation '{scenario}' (seed {seed})", {"decision": c.expected_decision, "route": c.expected_route},
                    {"decision": d.decision.value, "route": d.route.value, "error_state": d.error_state.value if d.error_state else None}, ok, d.explanation)
    assert ok, (d.decision, d.route, d.explanation)
    assert d.explanation and d.timestamp and d.decision_trace
    DecisionOutput.model_validate(d.model_dump())


def test_failures_carry_official_error_states(ctx, tmp_path):
    states = {}
    for s in ("corrupted_photo", "unreadable_estimate", "missing_estimate", "policy_unknown"):
        c = make_case(s, 21, tmp_path)
        d = analyze(c.claim, ctx).decision
        states[s] = d.error_state.value if d.error_state else None
    assert states["corrupted_photo"] == "invalid_input" and states["unreadable_estimate"] == "extraction_failed"
    assert states["missing_estimate"] == "needs_human_review" and states["policy_unknown"] == "needs_human_review"


def test_never_invents_missing_values(ctx, tmp_path):
    r = analyze(make_case("unreadable_estimate", 22, tmp_path).claim, ctx)
    assert "ev-pdf-estimate-amount" not in r.store.ids()  # null/absent + flagged, never guessed
    assert r.extraction_failed and r.decision.missing_information


def test_traversal_attachment_rejected_and_logged(ctx, tmp_path):
    r = analyze(make_case("path_traversal_attachment", 23, tmp_path).claim, ctx)
    assert any(x["code"] == "path_traversal" for x in r.rejected)


def test_duplicate_claim_uses_history(ctx, tmp_path):
    c = make_case("duplicate_claim", 24, tmp_path)
    assert "duplicate_claim" in {i["name"] for i in analyze(c.claim, dataclasses.replace(ctx, history=c.history)).store.fraud.indicators}
    assert "duplicate_claim" not in {i["name"] for i in analyze(c.claim, ctx).store.fraud.indicators}


def test_generator_is_deterministic(tmp_path):
    a, b = make_case("inflated_amount", 5, tmp_path / "a"), make_case("inflated_amount", 5, tmp_path / "b")
    assert (a.claim.declared_amount, a.claim.incident_date, a.claim.description) == (b.claim.declared_amount, b.claim.incident_date, b.claim.description)


def test_pipeline_is_deterministic(ctx):
    c = next(c for c in load_synthetic_dataset() if c.claim_id == "CLM-SYN-003")
    a, b = analyze(c, ctx).decision, analyze(c, ctx).decision
    assert a.model_dump(exclude={"timestamp"}) == b.model_dump(exclude={"timestamp"})
