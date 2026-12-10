"""Deterministic orchestrator (plain Python, no LLM decides which steps run).

validate -> specialists (parallel) -> policy + history -> consistency -> fraud ->
contract retrieval -> EvidenceStore (validated) -> blind arbiter -> citation validator -> letter.
Each specialist failure becomes an explicit error state and the pipeline always runs to the end.
"""
from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .arbiter.arbiter import arbitrate
from .arbiter.citation_validator import enforce
from .config import Settings, get_settings, load_decision_config
from .consistency import auditor
from .contract.parser import Clause, parse_clauses
from .contract.reasoner import build_contract_evidence
from .contract.retriever import HybridRetriever
from .facts import extract_facts
from .fraud import aggregator
from .ingestion.loader import ClaimInput, PolicyRegistry, load_contract_text
from .ingestion.validator import ValidatedFile, ValidationFailure, ensure_within, validate_file
from .letter.drafter import draft_letter
from .schemas.common import ErrorState
from .schemas.decision import DecisionOutput
from .schemas.contract_check import validate_against_contract
from .schemas.evidence_store import Consistency, ConsistencyStatus, Evidence, EvidenceStore, Fraud, SourceType
from .specialists.image_agent import image_agent
from .specialists.text_agents import ExtractionFailed, document_agent, form_agent, read_document_text

AuditFn = Callable[[str, str, dict[str, Any]], None]
_DOC_NAME = re.compile(r"devis|estimate|police|report|rapport|constat|facture|invoice", re.I)


@dataclass
class PipelineContext:
    registry: PolicyRegistry
    retriever: HybridRetriever
    clauses: list[Clause]
    contract_name: str
    cfg: dict
    settings: Settings
    history: list[dict[str, Any]] = field(default_factory=list)
    audit: AuditFn | None = None
    arbiter: Callable[[EvidenceStore, dict], DecisionOutput] = arbitrate

    @classmethod
    def default(cls, settings: Settings | None = None, **kw: Any) -> "PipelineContext":
        s = settings or get_settings()
        clauses = parse_clauses(load_contract_text(s), "auto-policy-synthetic.md")
        return cls(PolicyRegistry.load(s), HybridRetriever(clauses), clauses, "auto-policy-synthetic.md",
                   load_decision_config(s.decision_config_path), s, **kw)


@dataclass
class PipelineResult:
    store: EvidenceStore
    decision: DecisionOutput
    letter: str
    timings_ms: dict[str, float]
    rejected: list[dict[str, Any]]
    extraction_failed: list[dict[str, Any]]
    citation_problems: list[str]
    agent_runs: dict[str, dict[str, int]]

    def to_dict(self) -> dict[str, Any]:
        return {"evidence_store": self.store.to_contract_dict(), "decision": self.decision.model_dump(mode="json"),
                "letter": self.letter, "timings_ms": self.timings_ms, "rejected": self.rejected,
                "extraction_failed": self.extraction_failed, "citation_problems": self.citation_problems}


def _kind(vf: ValidatedFile) -> str:
    if vf.kind == "image" and vf.ext in (".png", ".jpg", ".jpeg") and _DOC_NAME.search(vf.path.name):
        return "document"  # scanned document
    return vf.kind


def analyze(claim: ClaimInput, ctx: PipelineContext) -> PipelineResult:
    audit = ctx.audit or (lambda *_: None)
    timings: dict[str, float] = {}
    runs = {a: {"runs": 0, "failures": 0} for a in ("form", "document", "image")}
    t_all = time.perf_counter()

    def timed(name: str, fn: Callable[[], Any]) -> Any:
        t = time.perf_counter()
        try:
            return fn()
        finally:
            timings[name] = round((time.perf_counter() - t) * 1000, 2)

    # 1. validation of every attachment
    root = claim.allowed_root or claim.base_dir
    valid: list[ValidatedFile] = []
    rejected: list[dict[str, Any]] = []

    def _validate() -> None:
        for a in claim.attachments:
            name = Path(a.path).name
            try:
                p = ensure_within(root, Path(claim.base_dir) / a.path)
                vf = validate_file(p, ctx.settings.max_upload_mb)
                valid.append(vf)
                audit("ingestion", "attachment_validated", {"filename": name, "kind": vf.kind, "sha256": vf.sha256[:16], "size": vf.size})
            except ValidationFailure as e:
                rejected.append({"filename": name, "code": e.code, "reason": e.reason, "error_state": e.state.value})
                audit("ingestion", "attachment_rejected", {"filename": name, "code": e.code, "reason": e.reason})

    timed("validation", _validate)

    # 2. specialists in parallel
    evidences: list[Evidence] = []
    failed: list[dict[str, Any]] = []
    used_image_ids: set[str] = set()

    def run_form() -> list[Evidence]:
        runs["form"]["runs"] += 1
        return form_agent(claim)

    def run_doc(vf: ValidatedFile) -> list[Evidence]:
        runs["document"]["runs"] += 1
        text, conf, method = read_document_text(vf.path, vf.ext)
        return document_agent(vf.path.name, text, conf, method)

    def run_img(vf: ValidatedFile) -> list[Evidence]:
        runs["image"]["runs"] += 1
        return [image_agent(vf.path, vf.ext, used_image_ids)]

    def _specialists() -> None:
        jobs: list[tuple[str, str, Callable[[], list[Evidence]]]] = [("form", "claim form", run_form)]
        for vf in valid:
            k = _kind(vf)
            jobs.append(("document" if k == "document" else "image", vf.path.name,
                         (lambda v=vf: run_doc(v)) if k == "document" else (lambda v=vf: run_img(v))))
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [(agent, name, ex.submit(fn)) for agent, name, fn in jobs]
            for agent, name, fut in futs:
                try:
                    evidences.extend(fut.result())
                    audit(f"{agent}_agent", "extraction_ok", {"source": name})
                except Exception as exc:  # noqa: BLE001 - every agent failure becomes an explicit state
                    runs[agent]["failures"] += 1
                    state = ErrorState.EXTRACTION_FAILED
                    failed.append({"filename": name, "agent": agent, "code": type(exc).__name__, "reason": str(exc)[:300], "error_state": state.value})
                    audit(f"{agent}_agent", "extraction_failed", {"source": name, "reason": str(exc)[:300]})

    timed("extraction", _specialists)

    # keep ids unique: a second document producing the same fields is dropped and reported
    seen: set[str] = set()
    unique: list[Evidence] = []
    for e in evidences:
        if e.evidence_id in seen:
            failed.append({"filename": e.source_ref or "?", "agent": "document", "code": "duplicate_field",
                           "reason": f"duplicate evidence {e.evidence_id}; first one kept", "error_state": ErrorState.EXTRACTION_FAILED.value})
            continue
        seen.add(e.evidence_id)
        unique.append(e)
    evidences = unique

    # 3. policy evidence + history + attachments summary
    def _policy() -> None:
        rid, pol = ctx.registry.resolve(claim.policy_id)
        for e in evidences:
            if e.evidence_id == "ev-form-policy-id":
                e.attributes = {**(e.attributes or {}), "resolved_policy_id": rid}
        if pol:
            src = f"policies.json#{rid}"
            evidences.append(Evidence(evidence_id="ev-policy-validity", source_type=SourceType.CONTRACT, source_ref=src, confidence=0.99,
                                      claim=f"Policy {rid} is effective from {pol['effective_from']} to {pol['effective_to']}.",
                                      attributes={"effective_from": pol["effective_from"], "effective_to": pol["effective_to"], "policy_id": rid}))
            evidences.append(Evidence(evidence_id="ev-policy-coverage", source_type=SourceType.CONTRACT, source_ref=src, confidence=0.99,
                                      claim=f"Policy {rid} guarantees: {', '.join(pol['coverage_norm'])}.", attributes={"coverage": pol["coverage_norm"]}))
            evidences.append(Evidence(evidence_id="ev-policy-deductible", source_type=SourceType.CONTRACT, source_ref=src, confidence=0.99,
                                      claim=f"Policy {rid} has a deductible of {pol['deductible_eur']:g} EUR.", attributes={"deductible_eur": float(pol["deductible_eur"])}))
        elif claim.policy_id:
            evidences.append(Evidence(evidence_id="ev-policy-missing", source_type=SourceType.CONTRACT, source_ref="policies.json", confidence=0.99,
                                      claim=f"Policy {claim.policy_id} was not found in the policy register.", attributes={"policy_id": claim.policy_id}))
        dups = []
        for h in ctx.history:
            if h["claim_id"] == claim.claim_id or rid is None:
                continue
            same_amt = claim.declared_amount is not None and h.get("amount") is not None and abs(h["amount"] - claim.declared_amount) <= 0.01 * max(1.0, claim.declared_amount)
            if h.get("policy_id") == rid and h.get("date") == claim.incident_date and same_amt:
                dups.append(h["claim_id"])
        if dups:
            evidences.append(Evidence(evidence_id="ev-history-duplicate", source_type=SourceType.FORM, source_ref="claim history", confidence=1.0,
                                      claim=f"Existing claims with the same policy, date and amount: {', '.join(dups)}.", attributes={"duplicate_of": dups}))
        evidences.append(Evidence(evidence_id="ev-form-attachments", source_type=SourceType.FORM, source_ref="claim attachments", confidence=1.0,
                                  claim=f"{len(valid)} attachment(s) validated, {len(rejected)} rejected, {len(failed)} failed extraction.",
                                  attributes={"received": [{"filename": v.path.name, "kind": v.kind, "sha256": v.sha256[:16]} for v in valid],
                                              "rejected": rejected, "extraction_failed": failed}))

    timed("policy_history", _policy)

    # 4. consistency, fraud, contract (each reads the store only)
    placeholder = EvidenceStore(claim_id=claim.claim_id, evidences=evidences, fraud=Fraud(score=0.0), consistency=Consistency(status=ConsistencyStatus.AMBIGUOUS))
    facts = extract_facts(placeholder)
    cons = timed("consistency", lambda: auditor.audit(facts, ctx.cfg))
    fraud = timed("fraud", lambda: aggregator.compute(facts, ctx.cfg))
    clause_ev = timed("contract_retrieval", lambda: build_contract_evidence(facts, ctx.retriever, ctx.contract_name))
    audit("contract_reasoner", "clauses_retrieved", {"clauses": [e.attributes["clause_id"] for e in clause_ev]})
    audit("consistency_auditor", "checks_done", {"status": cons.status.value, "issues": cons.issues})
    audit("fraud_aggregator", "score_computed", {"score": fraud.score, "level": fraud.level, "signals": fraud.signals})

    store = EvidenceStore(claim_id=claim.claim_id, evidences=[*evidences, *clause_ev], fraud=fraud, consistency=cons)
    validate_against_contract(store.to_contract_dict(), ctx.settings.contract_schema_path)

    # 5. blind arbiter + citation validation + letter
    decision = timed("arbiter", lambda: ctx.arbiter(store, ctx.cfg))
    decision, problems = enforce(store, decision)
    if problems:
        audit("citation_validator", "decision_rejected", {"problems": problems})
    audit("arbiter", "decision_made", {"decision": decision.decision.value, "route": decision.route.value, "error_state": decision.error_state.value if decision.error_state else None,
                                       "citations": decision.citations})
    letter = draft_letter(decision)
    timings["total"] = round((time.perf_counter() - t_all) * 1000, 2)
    return PipelineResult(store, decision, letter, timings, rejected, failed, problems, runs)
