"""Cross-document consistency auditor (reads facts from the EvidenceStore only).

Each check returns one of consistent / inconsistent / missing / unverifiable. The
overall status maps to the official consistent / ambiguous / inconsistent.
"""
from __future__ import annotations

from typing import Any

from ..facts import Facts
from ..schemas.common import CheckState
from ..schemas.evidence_store import Consistency, aggregate_consistency

C = CheckState


def _chk(code: str, state: CheckState, why: str, ev: list[str]) -> dict[str, Any]:
    return {"code": code, "state": state.value, "explanation": why, "evidence": ev}


def run_checks(f: Facts, cfg: dict) -> list[dict[str, Any]]:
    tol = cfg["consistency"]["amount_tolerance"]
    out: list[dict[str, Any]] = []
    # 1. incident inside policy period
    if f.incident_date is None:
        out.append(_chk("incident_vs_policy_period", C.MISSING, "No incident date available.", []))
    elif not f.effective_from or not f.effective_to:
        out.append(_chk("incident_vs_policy_period", C.UNVERIFIABLE, "Policy validity period unavailable.", ["ev-form-incident-date"]))
    elif f.effective_from <= f.incident_date <= f.effective_to:
        out.append(_chk("incident_vs_policy_period", C.CONSISTENT, f"{f.incident_date} lies within {f.effective_from}..{f.effective_to}.", ["ev-form-incident-date", "ev-policy-validity"]))
    else:
        out.append(_chk("incident_vs_policy_period", C.INCONSISTENT, f"Incident {f.incident_date} is outside the policy period {f.effective_from}..{f.effective_to}.", ["ev-form-incident-date", "ev-policy-validity"]))
    # 2. estimate date vs incident date
    if f.estimate_date is None:
        out.append(_chk("estimate_date_vs_incident", C.MISSING, "No dated repair estimate.", []))
    elif f.incident_date and f.estimate_date < f.incident_date:
        out.append(_chk("estimate_date_vs_incident", C.INCONSISTENT, f"The estimate ({f.estimate_date}) predates the declared incident ({f.incident_date}).", ["ev-pdf-estimate-date", "ev-form-incident-date"]))
    else:
        out.append(_chk("estimate_date_vs_incident", C.CONSISTENT, "Estimate is dated on or after the incident.", ["ev-pdf-estimate-date", "ev-form-incident-date"]))
    # 3. declared amount vs estimate
    if f.estimate_amount is None or f.declared_amount is None:
        out.append(_chk("amount_vs_estimate", C.MISSING, "Declared amount or estimate amount unavailable.", []))
    else:
        dev = abs(f.declared_amount - f.estimate_amount) / max(f.estimate_amount, 1.0)
        ids = ["ev-form-amount", "ev-pdf-estimate-amount"]
        out.append(_chk("amount_vs_estimate", C.CONSISTENT if dev <= tol else C.INCONSISTENT,
                        f"Declared {f.declared_amount:g} EUR vs estimate {f.estimate_amount:g} EUR (deviation {dev:.0%}, tolerance {tol:.0%}).", ids))
    # 4. police report date
    if f.police_date is not None and f.incident_date is not None:
        ok = f.police_date == f.incident_date
        out.append(_chk("police_date_vs_incident", C.CONSISTENT if ok else C.INCONSISTENT,
                        f"Police report date {f.police_date} vs declared {f.incident_date}.", ["ev-pdf-police-date", "ev-form-incident-date"]))
    # 5-7: physical-damage checks, collision claims only
    if f.incident_type == "collision":
        claimed = f.desc_dirs
        if not f.photos:
            out.append(_chk("description_vs_photos", C.MISSING, "No usable damage photo.", []))
        elif not claimed:
            out.append(_chk("description_vs_photos", C.UNVERIFIABLE, "The description names no impact direction to compare with the photos.", ["ev-form-description"]))
        else:
            rel = [p for p in f.photos if p.directions & claimed]
            if not rel:
                out.append(_chk("description_vs_photos", C.MISSING, f"No photo covers the claimed direction {sorted(claimed)}.", ["ev-form-description"]))
            elif any(p.damaged for p in rel):
                out.append(_chk("description_vs_photos", C.CONSISTENT, "A photo of the claimed direction shows damage.", [p.evidence_id for p in rel if p.damaged]))
            else:
                out.append(_chk("description_vs_photos", C.INCONSISTENT, f"Photos of the claimed direction {sorted(claimed)} show no damage.", [p.evidence_id for p in rel]))
        if f.estimate_zone is None:
            out.append(_chk("description_vs_estimate_zone", C.MISSING, "No estimate zone.", []))
        elif not claimed:
            out.append(_chk("description_vs_estimate_zone", C.UNVERIFIABLE, "No claimed direction to compare.", ["ev-pdf-estimate-zone"]))
        else:
            ok = bool(claimed & f.estimate_dirs)
            out.append(_chk("description_vs_estimate_zone", C.CONSISTENT if ok else C.INCONSISTENT,
                            f"Claimed {sorted(claimed)} vs estimate zone '{f.estimate_zone}' ({sorted(f.estimate_dirs)}).", ["ev-form-description", "ev-pdf-estimate-zone"]))
        dmg = f.damaged_photos
        if dmg and f.estimate_zone:
            ok = any(p.directions & f.estimate_dirs for p in dmg)
            out.append(_chk("photo_vs_estimate_zone", C.CONSISTENT if ok else C.INCONSISTENT,
                            "Damaged photo view vs estimate zone " + ("agree." if ok else "disagree."), [p.evidence_id for p in dmg] + ["ev-pdf-estimate-zone"]))
        elif f.estimate_zone or dmg:
            out.append(_chk("photo_vs_estimate_zone", C.MISSING, "Need both a damaged photo and an estimate zone.", []))
    return out


def audit(f: Facts, cfg: dict) -> Consistency:
    checks = run_checks(f, cfg)
    status = aggregate_consistency(C(c["state"]) for c in checks)
    issues = [f"{c['code']}: {c['explanation']}" for c in checks if c["state"] != C.CONSISTENT.value]
    return Consistency(status=status, issues=issues, checks=checks)
