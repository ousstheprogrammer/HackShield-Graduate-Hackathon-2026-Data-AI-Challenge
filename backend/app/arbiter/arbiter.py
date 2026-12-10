"""BLIND ARBITER.

Input: a validated EvidenceStore (+ rule configuration). Nothing else.
This module and everything it imports perform no file, network or database IO; the test
`test_blind_arbiter.py` enforces this statically (imports) and dynamically (IO patched to
raise). The decision rules run in the documented order below; each step is recorded in
`decision_trace`.
"""
from __future__ import annotations

from typing import Any

from ..facts import Facts, extract_facts
from ..schemas.common import Decision, ErrorState, Route
from ..schemas.decision import DecisionOutput
from ..schemas.evidence_store import ConsistencyStatus, EvidenceStore

KEY_SOURCES = {"form", "pdf", "image"}


def _clause(f: Facts, role: str) -> dict[str, Any] | None:
    # Several clauses can share a role; keep the one retrieved with the highest fused score.
    cands = [c for c in f.clauses.values() if c.get("role") == role]
    return max(cands, key=lambda c: c.get("fused", 0)) if cands else None


def arbitrate(store: EvidenceStore, cfg: dict) -> DecisionOutput:
    f = extract_facts(store)
    trace: list[dict[str, Any]] = []
    fraud, cons = store.fraud, store.consistency
    limitations = ["Preliminary automated assessment, not a legally binding insurance decision."]
    methods = {(e.attributes or {}).get("method") for e in store.evidences if e.source_type.value == "image"}
    if methods & {"svg_structural_heuristic", "raster_red_mask_heuristic"}:
        limitations.append("Damage analysis uses a transparent heuristic, not a trained vision model.")
    if f.type_inferred:
        limitations.append("The incident type was inferred from free text, not declared.")

    def step(rule: str, result: str, detail: str, ev: list[str] | None = None) -> None:
        trace.append({"step": len(trace) + 1, "rule": rule, "result": result, "detail": detail, "evidence": ev or []})

    def cite_clauses(*cl: dict[str, Any] | None) -> list[str]:
        return [c["clause_id"] for c in cl if c]

    def conf(ids: list[str]) -> float:
        vals = [f.confidences[i] for i in ids if i in f.confidences and store.get(i).source_type.value in KEY_SOURCES]  # type: ignore[union-attr]
        return round(min(vals), 2) if vals else 0.5

    def out(decision: Decision, route: Route, text: str, cites: list[str], *, error: ErrorState | None = None,
            eligible: float | None = None, missing: list[str] | None = None) -> DecisionOutput:
        cl_ids = [c for c in cites if c in f.clauses]
        return DecisionOutput(
            claim_id=store.claim_id, decision=decision, route=route, fraud_score=fraud.score,
            fraud_level=fraud.level or "unknown", fraud_signals=fraud.signals, eligible_amount_eur=eligible,
            citations=cites, confidence=conf([c for c in cites if c not in f.clauses]),
            needs_human_review=route != Route.AUTOMATIC, explanation=text, error_state=error,
            missing_information=missing or [], contradictions=[i for i in cons.issues],
            relevant_clauses=[{"clause_id": c, "title": f.clauses[c]["title"], "evidence_id": f.clauses[c]["evidence_id"],
                               "why": f.clauses[c]["why"]} for c in cl_ids],
            limitations=limitations, decision_trace=trace, config_version=str(cfg.get("version", "")))

    cov, exc = _clause(f, "coverage"), _clause(f, "exclusion")
    evc, frc, ded = _clause(f, "evidence_requirement"), _clause(f, "fraud_review"), _clause(f, "deductible")

    # 1. incident date
    if f.incident_date is None:
        step("incident_date_present", "stop", "No valid incident date.")
        return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW, "The incident date is missing or unreadable, so coverage cannot be assessed. Human review required.",
                   [], error=ErrorState.INVALID_INPUT, missing=["incident_date"])
    step("incident_date_present", "pass", f"Incident date {f.incident_date}.", ["ev-form-incident-date"])

    # 2. policy lookup
    if f.policy_found is not True:
        step("policy_found", "stop", "Policy not found or not provided.")
        cites = [i for i in ("ev-policy-missing", "ev-form-policy-id") if i in f.ids]
        return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW, "The referenced policy could not be found, so validity, coverage and deductible are unverifiable. Human review required.",
                   cites, error=ErrorState.NEEDS_HUMAN_REVIEW, missing=["policy"])
    step("policy_found", "pass", f"Policy {f.policy_id} found.", ["ev-policy-validity"])

    # 3. policy validity on the incident date
    if f.effective_from and f.effective_to and not (f.effective_from <= f.incident_date <= f.effective_to):
        step("policy_validity", "stop", f"{f.incident_date} outside {f.effective_from}..{f.effective_to}.", ["ev-policy-validity", "ev-form-incident-date"])
        if not cov:
            return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW, "The policy was not in force on the incident date, but no contract clause on coverage periods was retrieved; the conclusion cannot be cited. Human review required.",
                       ["ev-policy-validity", "ev-form-incident-date"], error=ErrorState.NEEDS_HUMAN_REVIEW, missing=["coverage_clause"])
        return out(Decision.NOT_COVERED, Route.AUTOMATIC,
                   f"Not covered: the incident ({f.incident_date}) is outside the policy period {f.effective_from} to {f.effective_to}; clause {cov['clause_id']} covers incidents only between the effective dates.",
                   ["ev-policy-validity", "ev-form-incident-date", *cite_clauses(cov)])
    step("policy_validity", "pass", "Incident within the policy period.", ["ev-policy-validity"])

    # 4. incident type: exclusion / coverage list / unsupported
    t = f.incident_type
    if t == "mechanical_failure":
        step("exclusion", "stop", "Mechanical failure without collision is excluded.", ["ev-form-incident-type"])
        if not exc:
            return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW, "The incident looks like a mechanical failure, but no exclusion clause was retrieved from the contract; no citable conclusion. Human review required.",
                       ["ev-form-incident-type"], error=ErrorState.NEEDS_HUMAN_REVIEW, missing=["exclusion_clause"])
        return out(Decision.NOT_COVERED, Route.AUTOMATIC,
                   f"Not covered: the incident is a mechanical failure and clause {exc['clause_id']} excludes mechanical failure without an insured collision from collision-damage coverage.",
                   ["ev-form-incident-type", "ev-policy-coverage", *cite_clauses(exc)])
    if t != "collision":
        step("incident_type_supported", "stop", f"Incident type {t!r} is not handled by the available contract clauses.", ["ev-form-incident-type"] if "ev-form-incident-type" in f.ids else [])
        return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW,
                   f"The incident type ({t or 'unknown'}) cannot be assessed against the supplied contract clauses (information unavailable). Human review required.",
                   [i for i in ("ev-form-incident-type", "ev-form-description") if i in f.ids], error=ErrorState.NEEDS_HUMAN_REVIEW, missing=["applicable_clause"])
    if "collision_damage" not in f.coverage:
        step("coverage_list", "stop", f"Policy coverage {f.coverage} lacks collision damage.", ["ev-policy-coverage"])
        if not cov:
            return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW, "The policy does not list collision damage, but no coverage clause was retrieved; no citable conclusion. Human review required.",
                       ["ev-policy-coverage"], error=ErrorState.NEEDS_HUMAN_REVIEW, missing=["coverage_clause"])
        return out(Decision.NOT_COVERED, Route.AUTOMATIC,
                   f"Not covered: the policy guarantees {', '.join(f.coverage) or 'nothing relevant'} and does not include collision damage (clause {cov['clause_id']}).",
                   ["ev-policy-coverage", "ev-form-incident-type", *cite_clauses(cov)])
    step("coverage_list", "pass", "Collision damage is part of the policy coverage.", ["ev-policy-coverage"])

    # 5. unusable attachments
    if f.rejected or f.extraction_failed:
        bad = [r.get("filename", "?") for r in f.rejected + f.extraction_failed]
        step("attachments_usable", "stop", f"Unusable attachments: {bad}.", ["ev-form-attachments"])
        state = ErrorState.INVALID_INPUT if f.rejected else ErrorState.EXTRACTION_FAILED
        return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW,
                   f"Some submitted documents could not be used ({', '.join(bad)}), so the evidence set is incomplete. Human review required; nothing is concluded about the claimant.",
                   ["ev-form-attachments", *cite_clauses(evc)], error=state, missing=bad)
    step("attachments_usable", "pass", "All attachments were usable.", ["ev-form-attachments"])

    # 6. evidence completeness (clause: evidence requirement)
    gaps = f.gaps()
    if gaps:
        step("evidence_complete", "stop", f"Missing: {gaps}.", [])
        return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW,
                   "Essential evidence is missing (" + ", ".join(gaps) + "). Missing evidence does not prove fraud; it requires human review"
                   + (f" (clause {evc['clause_id']})." if evc else "."),
                   [i for i in ("ev-form-description", "ev-form-amount") if i in f.ids] + [p.evidence_id for p in f.photos] + cite_clauses(evc),
                   error=ErrorState.NEEDS_HUMAN_REVIEW, missing=gaps)
    step("evidence_complete", "pass", "Repair estimate and a damage photo are present.", ["ev-pdf-estimate-amount"])

    # 7. contradictions / fraud indicators -> fraud review route (never an accusation)
    flagged = cons.status == ConsistencyStatus.INCONSISTENT or fraud.score >= cfg["fraud"]["review_threshold"]
    if flagged:
        ev_ids = sorted({e for i in (fraud.indicators or []) for e in i["evidence"]}
                        | {e for c in (cons.checks or []) if c["state"] == "inconsistent" for e in c["evidence"]})
        step("contradictions_or_risk", "stop", f"consistency={cons.status.value}, fraud score={fraud.score}, threshold={cfg['fraud']['review_threshold']}.", ev_ids)
        return out(Decision.HUMAN_REVIEW, Route.FRAUD_REVIEW,
                   f"Routed to fraud review: the file contains contradictions or risk indicators (fraud-risk score {fraud.score:.2f}, level {fraud.level}). "
                   "These are signals that require verification, not proof of fraud, and no accusation is made."
                   + (f" See clause {frc['clause_id']}." if frc else ""),
                   [*ev_ids, *cite_clauses(cov, frc)], error=ErrorState.NEEDS_HUMAN_REVIEW)
    step("contradictions_or_risk", "pass", f"consistency={cons.status.value}, fraud score={fraud.score}.", [])

    # 8. extraction confidence
    used = ["ev-form-incident-date", "ev-form-incident-type", "ev-pdf-estimate-amount", "ev-policy-validity", "ev-policy-deductible",
            *[p.evidence_id for p in f.damaged_photos]]
    used = [i for i in used if i in f.ids]
    c = conf(used)
    if c < cfg["decision"]["min_confidence"]:
        step("confidence", "stop", f"Lowest extraction confidence {c} < {cfg['decision']['min_confidence']}.", used)
        return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW,
                   f"Extraction confidence is too low ({c:.2f}) to decide automatically. Human review required.", used, error=ErrorState.LOW_QUALITY)
    step("confidence", "pass", f"Lowest extraction confidence {c}.", used)

    # 9. remaining ambiguity
    if cons.status != ConsistencyStatus.CONSISTENT:
        step("ambiguity", "stop", "; ".join(cons.issues), [])
        return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW,
                   "Some cross-document checks could not be verified (" + "; ".join(cons.issues) + "). Human review required.", used, error=ErrorState.NEEDS_HUMAN_REVIEW)
    step("ambiguity", "pass", "All cross-document checks are consistent.", [])

    # 10. covered: eligible amount = estimate - deductible
    if f.deductible is None or f.estimate_amount is None or not (cov and ded):
        step("amount", "stop", "Deductible, estimate or required clause unavailable.", [])
        return out(Decision.HUMAN_REVIEW, Route.HUMAN_REVIEW, "The eligible amount cannot be computed with citable evidence (deductible, estimate or clause unavailable). Human review required.",
                   used, error=ErrorState.NEEDS_HUMAN_REVIEW, missing=["deductible_or_clause"])
    eligible = max(0.0, round(f.estimate_amount - f.deductible, 2))
    step("amount", "pass", f"{f.estimate_amount:g} - {f.deductible:g} = {eligible:g}.", ["ev-pdf-estimate-amount", "ev-policy-deductible"])
    return out(Decision.COVERED, Route.AUTOMATIC,
               f"Covered: collision damage within the policy period (clause {cov['clause_id']}), evidence consistent, low fraud risk ({fraud.score:.2f}). "
               f"Eligible amount = estimate {f.estimate_amount:g} EUR - deductible {f.deductible:g} EUR = {eligible:g} EUR (clause {ded['clause_id']}).",
               [*used, *cite_clauses(cov, ded)], eligible=eligible)
