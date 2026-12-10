"""Seeded generator of synthetic claim cases with perturbations.

Ground-truth labels are written HERE, from the perturbation type, independently of the
pipeline code. Limitation (stated in the report): the rules and the labels are both written by
the same team, so scores on this set measure pipeline correctness against our own
specification, not real-world accuracy.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from backend.app.ingestion.loader import AttachmentRef, ClaimInput

REPO = Path(__file__).resolve().parents[1]
POLICIES = json.loads((REPO / "data/synthetic-dataset/policies.json").read_text(encoding="utf-8"))
COLLISION_POLICIES = [p for p in POLICIES if "collision_damage" in p["coverage"]]

VIEWS = {  # direction -> (photo file name, FR zone label, EN/FR description templates)
    "side": ("damage-left-side.svg", "portiere avant gauche", ["Lateral impact while parking.", "Choc lateral gauche lors d'une manoeuvre.", "Side impact at a crossroads."]),
    "front": ("damage-front-bumper.svg", "pare-chocs avant", ["Front impact at low speed.", "Choc avant contre un poteau.", "Front collision in traffic."]),
    "rear": ("damage-rear-view.svg", "pare-chocs arriere", ["Rear impact at a red light.", "Choc arriere en stationnement.", "Rear collision in a parking lot."]),
}

# scenario -> (expected decision, expected route, fraud-positive label)
SCENARIOS: dict[str, tuple[str, str, bool]] = {
    "control_valid": ("covered", "automatic", False),
    "expired_policy": ("not_covered", "automatic", False),
    "mechanical_failure": ("not_covered", "automatic", False),
    "unsupported_type_theft": ("human_review", "human_review", False),
    "policy_unknown": ("human_review", "human_review", False),
    "missing_estimate": ("human_review", "human_review", False),
    "missing_photo": ("human_review", "human_review", False),
    "no_damage_photo": ("human_review", "human_review", False),
    "corrupted_photo": ("human_review", "human_review", False),
    "missing_file_reference": ("human_review", "human_review", False),
    "path_traversal_attachment": ("human_review", "human_review", False),
    "unreadable_estimate": ("human_review", "human_review", False),
    "inflated_amount": ("human_review", "fraud_review", True),
    "estimate_before_incident": ("human_review", "fraud_review", True),
    "duplicate_claim": ("human_review", "fraud_review", True),
    "direction_mismatch": ("human_review", "fraud_review", True),
    "police_date_mismatch": ("human_review", "fraud_review", True),
}


@dataclass
class Case:
    scenario: str
    seed: int
    claim: ClaimInput
    expected_decision: str
    expected_route: str
    fraud_positive: bool
    history: list[dict[str, Any]] = field(default_factory=list)
    truth: dict[str, Any] = field(default_factory=dict)  # ground truth for extraction exact-match
    expected_eligible: float | None = None


def _svg(damaged: bool, zone: str) -> str:
    red = f'<rect x="465" y="280" width="155" height="115" fill="#dc4b4b" fill-opacity="0.72"/><text x="40" y="660">Zone a analyser : {zone}</text>' if damaged else \
        '<text x="40" y="660">Aucun dommage notable</text>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700"><rect width="1200" height="700" fill="#eef2f5"/><rect x="170" y="245" width="860" height="215" fill="#f7f8f9" stroke="#243746"/>{red}</svg>'


def _estimate_text(fr: bool, ref: str, zone: str, amount: float, est_date: date) -> str:
    if fr:
        return f"DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\nReference: {ref}\nZone: {zone}\nMontant total TTC: {amount:g} EUR\nDate du devis: {est_date.isoformat()}\n"
    return f"SYNTHETIC DOCUMENT - REPAIR ESTIMATE\nReference: {ref}\nDamaged area: {zone}\nTotal amount: EUR {amount:,.2f}\nEstimate date: {est_date.strftime('%d/%m/%Y')}\n"


def make_case(scenario: str, seed: int, out_dir: Path) -> Case:
    rng = random.Random(f"{scenario}-{seed}")
    d, route, pos = SCENARIOS[scenario][0], SCENARIOS[scenario][1], SCENARIOS[scenario][2]
    pol = rng.choice(COLLISION_POLICIES)
    start, end = date.fromisoformat(pol["effective_from"]), date.fromisoformat(pol["effective_to"])
    incident = start + timedelta(days=rng.randint(20, (end - start).days - 12))
    direction = rng.choice(list(VIEWS))
    photo_name, zone, descs = VIEWS[direction]
    desc = rng.choice(descs)
    fr = rng.random() < 0.5
    amount = float(rng.randrange(600, 4600, 10)) + pol["deductible_eur"]
    est_date = incident + timedelta(days=rng.randint(1, 6))
    declared, itype, policy_id = amount, "collision", pol["policy_id"]
    cdir = out_dir / f"{scenario}-{seed}"
    cdir.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    estimate, photo, police_date = True, "damage", None
    history: list[dict[str, Any]] = []

    if scenario == "expired_policy":
        incident = end + timedelta(days=rng.randint(10, 60)); est_date = incident + timedelta(days=2)
    elif scenario == "mechanical_failure":
        itype, desc = "mechanical_failure", rng.choice(["Engine failure while driving, no collision.", "Panne moteur sur autoroute, sans collision."])
        photo = None
    elif scenario == "unsupported_type_theft":
        itype, desc, photo = "theft", "Vehicle stolen overnight from the street.", None
    elif scenario == "policy_unknown":
        policy_id = f"POL-UNKNOWN-{rng.randint(100, 999)}"
    elif scenario == "missing_estimate":
        estimate = False
    elif scenario == "missing_photo":
        photo = None
    elif scenario == "no_damage_photo":
        photo = "clear"
    elif scenario == "corrupted_photo":
        photo = "corrupt"
    elif scenario == "missing_file_reference":
        photo = "absent"
    elif scenario == "path_traversal_attachment":
        photo = "traversal"
    elif scenario == "unreadable_estimate":
        estimate = "unreadable"  # type: ignore[assignment]
    elif scenario == "inflated_amount":
        declared = round(amount * rng.uniform(2.6, 6.0), -1)
    elif scenario == "estimate_before_incident":
        est_date = incident - timedelta(days=rng.randint(2, 15))
    elif scenario == "duplicate_claim":
        history = [{"claim_id": f"CLM-OLD-{seed}", "policy_id": policy_id, "date": incident.isoformat(), "amount": declared}]
    elif scenario == "direction_mismatch":
        other = rng.choice([x for x in VIEWS if x != direction])
        photo_name, photo = VIEWS[other][0], "mismatch"
    elif scenario == "police_date_mismatch":
        police_date = incident + timedelta(days=rng.randint(3, 20))

    truth: dict[str, Any] = {}
    if estimate is True or estimate == "unreadable":
        if estimate is True:
            (cdir / "repair-estimate.txt").write_text(_estimate_text(fr, f"DEV-{seed}", zone, amount, est_date), encoding="utf-8")
            truth = {"amount_eur": amount, "estimate_date": est_date.isoformat(), "zone": zone}
        else:
            (cdir / "repair-estimate.txt").write_text("DEVIS DE REPARATION\nReference: DEV-X\nMontant: [illisible]\n", encoding="utf-8")
        files.append("repair-estimate.txt")
    if photo in ("damage", "clear", "mismatch"):
        (cdir / photo_name).write_text(_svg(photo != "clear", VIEWS[[k for k, v in VIEWS.items() if v[0] == photo_name][0]][1] if photo == "mismatch" else zone), encoding="utf-8"); files.append(photo_name)
    elif photo == "corrupt":
        bad = photo_name.replace(".svg", ".png")
        (cdir / bad).write_bytes(b"\x89PNG\r\n\x1a\nnot really an image"); files.append(bad)
    elif photo == "absent":
        files.append(photo_name)
    elif photo == "traversal":
        files.append("../../../../etc/passwd")
    if police_date:
        (cdir / "police-report.txt").write_text(f"POLICE REPORT\nDate of accident: {police_date.isoformat()}\n", encoding="utf-8"); files.append("police-report.txt")

    claim = ClaimInput(claim_id=f"GEN-{scenario}-{seed}", policy_id=policy_id, incident_date=incident.isoformat(), incident_type=itype,
                       description=desc, declared_amount=declared, attachments=[AttachmentRef(f) for f in files], base_dir=cdir, allowed_root=cdir)
    eligible = round(amount - pol["deductible_eur"], 2) if scenario == "control_valid" else None
    return Case(scenario, seed, claim, d, route, pos, history, truth, eligible)


def make_split(split: str, per_scenario: int, out_dir: Path) -> list[Case]:
    base = {"dev": 1000, "heldout": 5000}[split]
    return [make_case(s, base + i, out_dir / split) for s in SCENARIOS for i in range(per_scenario)]
