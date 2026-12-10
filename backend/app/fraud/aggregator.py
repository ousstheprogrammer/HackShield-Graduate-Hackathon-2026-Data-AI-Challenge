"""Explainable fraud-risk aggregator.

Transparent weighted rules combined with a noisy-OR:  score = 1 - prod(1 - w_i), starting
from a small prior. Each indicator carries its weight, severity and evidence ids. A score
is a *risk indicator for human review*, never proof of fraud.
"""
from __future__ import annotations

from typing import Any

from ..facts import Facts
from ..lexicon import hedging_terms
from ..schemas.evidence_store import Fraud


def _sev(w: float) -> str:
    return "HIGH" if w >= 0.30 else "MEDIUM" if w >= 0.15 else "LOW"


def compute(f: Facts, cfg: dict) -> Fraud:
    W = cfg["fraud"]["weights"]
    ind: list[dict[str, Any]] = []

    def add(code: str, w: float, desc: str, ev: list[str]) -> None:
        if w > 0:
            ind.append({"name": code, "weight": round(w, 3), "severity": _sev(w), "description": desc, "evidence": ev})

    if f.declared_amount is not None and f.estimate_amount is not None:
        dev = abs(f.declared_amount - f.estimate_amount) / max(f.estimate_amount, 1.0)
        if dev > W["amount_tolerance"]:
            w = W["amount_mismatch_max"] * min(1.0, (dev - W["amount_tolerance"]) / W["amount_saturation"])
            add("amount_mismatch", w, f"Declared {f.declared_amount:g} EUR differs from the estimate {f.estimate_amount:g} EUR by {dev:.0%}.",
                ["ev-form-amount", "ev-pdf-estimate-amount"])
    if f.estimate_date and f.incident_date and f.estimate_date < f.incident_date:
        add("estimate_before_incident", W["estimate_before_incident"],
            f"The repair estimate ({f.estimate_date}) predates the declared incident ({f.incident_date}).",
            ["ev-pdf-estimate-date", "ev-form-incident-date"])
    top = f.declared_amount if f.declared_amount is not None else 0
    if top >= W["high_amount_eur"]:
        add("high_amount", W["high_amount"], f"Declared amount {top:g} EUR is above the review level of {W['high_amount_eur']} EUR.", ["ev-form-amount"])
    terms = hedging_terms(f.description)
    if terms:
        add("narrative_hedging", W["narrative_hedging"], f"The description uses unverifiable wording: {', '.join(terms)}.", ["ev-form-description"])
    if f.duplicates:
        add("duplicate_claim", W["duplicate_claim"], f"A claim with the same policy, date and amount already exists: {', '.join(f.duplicates)}.", ["ev-history-duplicate"])
    if f.incident_type == "collision" and f.photos and not f.damaged_photos:
        add("no_visible_damage", W["no_visible_damage"], "A physical-damage claim was made but no submitted photo shows damage.", [p.evidence_id for p in f.photos])
    if f.estimate_zone and f.damaged_photos and not any(p.directions & f.estimate_dirs for p in f.damaged_photos):
        add("photo_estimate_zone_mismatch", W["photo_estimate_zone_mismatch"], "The damaged zone in the photo differs from the zone in the estimate.",
            [p.evidence_id for p in f.damaged_photos] + ["ev-pdf-estimate-zone"])
    if f.police_date and f.incident_date and f.police_date != f.incident_date:
        add("police_date_mismatch", W["police_date_mismatch"], f"Police report date {f.police_date} differs from the declared date {f.incident_date}.",
            ["ev-pdf-police-date", "ev-form-incident-date"])

    keep = 1.0 - cfg["fraud"]["prior"]
    for i in ind:
        keep *= 1.0 - i["weight"]
    score = round(1.0 - keep, 3)
    lv = cfg["fraud"]["levels"]
    level = "unknown" if f.gaps() else "high" if score >= lv["high_from"] else "medium" if score >= lv["medium_from"] else "low"
    signals = [f"{i['name']}: {i['description']}" for i in ind]
    if f.gaps():
        signals.append("insufficient_evidence: risk level is 'unknown' because essential evidence is missing (" + ", ".join(f.gaps()) + "); this is not a fraud signal.")
    return Fraud(score=score, signals=signals, level=level, indicators=ind)
