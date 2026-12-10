"""Three-level citation validation. An invalid decision is rejected, never repaired silently.

L1 existence : every cited evidence id / clause id exists in the EvidenceStore.
L2 support   : every cited evidence carries a non-empty claim; cited clauses were retrieved.
L3 sufficiency: the decision cites what that kind of decision requires (e.g. a covered
                decision needs a coverage clause, a deductible clause and a document and form evidence).
"""
from __future__ import annotations

from ..facts import extract_facts
from ..schemas.common import Decision, ErrorState, Route
from ..schemas.decision import DecisionOutput
from ..schemas.evidence_store import EvidenceStore


def validate_decision(store: EvidenceStore, d: DecisionOutput) -> list[str]:
    f = extract_facts(store)
    problems: list[str] = []
    known = store.ids() | set(f.clauses)
    for c in d.citations:  # L1
        if c not in known:
            problems.append(f"L1 unknown citation: {c}")
    for c in d.citations:  # L2
        if c in f.clauses:
            continue
        ev = store.get(c)
        if ev is not None and not ev.claim.strip():
            problems.append(f"L2 empty evidence claim: {c}")
    roles = {f.clauses[c]["role"] for c in d.citations if c in f.clauses}
    srcs = {store.get(c).source_type.value for c in d.citations if store.get(c)}  # type: ignore[union-attr]
    if d.decision == Decision.COVERED:  # L3
        if not {"coverage", "deductible"} <= roles:
            problems.append("L3 covered decision must cite a coverage clause and a deductible clause")
        if not {"form", "pdf"} <= srcs:
            problems.append("L3 covered decision must cite form and document evidence")
    elif d.decision == Decision.NOT_COVERED:
        if not roles & {"coverage", "exclusion"}:
            problems.append("L3 not_covered decision must cite a coverage or exclusion clause")
    elif d.route == Route.FRAUD_REVIEW and "fraud_review" in {c["role"] for c in f.clauses.values()} and "fraud_review" not in roles:
        problems.append("L3 fraud-review route must cite the fraud-review clause when it exists")
    if d.decision != Decision.HUMAN_REVIEW and not d.citations:
        problems.append("L3 decision without any citation")
    return problems


def enforce(store: EvidenceStore, d: DecisionOutput) -> tuple[DecisionOutput, list[str]]:
    """Return (decision, problems). On problems the decision is replaced by an observable human-review fallback."""
    problems = validate_decision(store, d)
    if not problems:
        return d, []
    fb = d.model_copy(update={
        "decision": Decision.HUMAN_REVIEW, "route": Route.HUMAN_REVIEW, "needs_human_review": True,
        "error_state": ErrorState.CITATION_INVALID, "citations": [], "eligible_amount_eur": None,
        "explanation": "The automated conclusion was rejected because its citations are invalid (" + "; ".join(problems) +
                       "). Human review required.",
        "decision_trace": [*d.decision_trace, {"step": len(d.decision_trace) + 1, "rule": "citation_validation", "result": "rejected",
                                               "detail": "; ".join(problems), "evidence": []}]})
    return fb, problems
