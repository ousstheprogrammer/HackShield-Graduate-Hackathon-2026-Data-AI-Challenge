"""Read-only typed view over an EvidenceStore.

The fraud aggregator, the consistency auditor and the blind arbiter obtain every fact
from here, never from raw files. This module performs no IO (see test_blind_arbiter).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .lexicon import clause_role, directions, parse_date
from .schemas.evidence_store import EvidenceStore


@dataclass
class Photo:
    evidence_id: str
    view: str
    directions: set[str]
    damaged: bool
    severity: str
    confidence: float
    zone: str | None


@dataclass
class Facts:
    incident_date: date | None = None
    incident_type: str | None = None
    type_inferred: bool = False
    description: str = ""
    declared_amount: float | None = None
    policy_id: str | None = None
    policy_found: bool | None = None  # None = never looked up
    effective_from: date | None = None
    effective_to: date | None = None
    coverage: list[str] = field(default_factory=list)
    deductible: float | None = None
    estimate_amount: float | None = None
    estimate_date: date | None = None
    estimate_zone: str | None = None
    police_date: date | None = None
    photos: list[Photo] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)
    extraction_failed: list[dict[str, Any]] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    clauses: dict[str, dict[str, Any]] = field(default_factory=dict)
    confidences: dict[str, float] = field(default_factory=dict)
    ids: set[str] = field(default_factory=set)

    @property
    def desc_dirs(self) -> set[str]:
        return directions(self.description)

    @property
    def estimate_dirs(self) -> set[str]:
        return directions(self.estimate_zone)

    @property
    def damaged_photos(self) -> list[Photo]:
        return [p for p in self.photos if p.damaged]

    def gaps(self) -> list[str]:
        """Essential evidence missing for a physical-damage claim (clause C-03)."""
        if self.incident_type != "collision":
            return []
        out = []
        if self.estimate_amount is None:
            out.append("repair_estimate")
        if not self.damaged_photos:
            out.append("damage_photo")
        return out


def _a(store: EvidenceStore, eid: str) -> dict[str, Any]:
    ev = store.get(eid)
    return (ev.attributes or {}) if ev else {}


def extract_facts(store: EvidenceStore) -> Facts:
    f = Facts(ids=store.ids())
    f.confidences = {e.evidence_id: e.confidence for e in store.evidences}
    a = _a(store, "ev-form-incident-date")
    f.incident_date = parse_date(a.get("incident_date"))
    a = _a(store, "ev-form-incident-type")
    f.incident_type, f.type_inferred = a.get("incident_type"), bool(a.get("inferred"))
    ev = store.get("ev-form-description")
    f.description = (ev.attributes or {}).get("description", "") if ev else ""
    f.declared_amount = _a(store, "ev-form-amount").get("amount_eur")
    f.policy_id = _a(store, "ev-form-policy-id").get("resolved_policy_id") or _a(store, "ev-form-policy-id").get("policy_id")
    if store.get("ev-policy-validity"):
        a = _a(store, "ev-policy-validity")
        f.policy_found = True
        f.effective_from, f.effective_to = parse_date(a.get("effective_from")), parse_date(a.get("effective_to"))
        f.coverage = list(_a(store, "ev-policy-coverage").get("coverage", []))
        f.deductible = _a(store, "ev-policy-deductible").get("deductible_eur")
    elif store.get("ev-policy-missing"):
        f.policy_found = False
    f.estimate_amount = _a(store, "ev-pdf-estimate-amount").get("amount_eur")
    f.estimate_date = parse_date(_a(store, "ev-pdf-estimate-date").get("estimate_date"))
    f.estimate_zone = _a(store, "ev-pdf-estimate-zone").get("zone")
    f.police_date = parse_date(_a(store, "ev-pdf-police-date").get("police_date"))
    att = _a(store, "ev-form-attachments")
    f.rejected, f.extraction_failed = list(att.get("rejected", [])), list(att.get("extraction_failed", []))
    f.duplicates = list(_a(store, "ev-history-duplicate").get("duplicate_of", []))
    for e in store.evidences:
        at = e.attributes or {}
        if e.source_type.value == "image" and "damage_detected" in at:
            f.photos.append(Photo(e.evidence_id, at.get("view", ""), directions(at.get("view", "")) or directions(at.get("zone")),
                                  bool(at["damage_detected"]), at.get("severity", "none"), e.confidence, at.get("zone")))
        if e.evidence_id.startswith("ev-contract-c-") and "clause_id" in at:
            f.clauses[at["clause_id"]] = {**at, "evidence_id": e.evidence_id, "role": clause_role(at.get("text", ""), at.get("title", ""))}
    return f
