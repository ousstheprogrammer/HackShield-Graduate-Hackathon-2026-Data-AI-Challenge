"""Load claims from the two starter formats and look up policies / contract text."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import Settings, get_settings
from ..lexicon import normalize_coverage


@dataclass
class AttachmentRef:
    path: str  # relative to base_dir
    declared_type: str | None = None


@dataclass
class ClaimInput:
    claim_id: str
    policy_id: str | None
    incident_date: str | None
    incident_type: str | None
    description: str
    location: str | None = None
    declared_amount: float | None = None
    declared_coverage: str | None = None
    declared_deductible: float | None = None
    attachments: list[AttachmentRef] = field(default_factory=list)
    base_dir: Path = Path(".")
    allowed_root: Path | None = None  # attachments must stay below this directory


def from_sample_claim(path: Path, root: Path | None = None) -> ClaimInput:
    """Format of data/sample-claim/claim.json."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    inc, pol = d.get("incident", {}), d.get("policy", {})
    return ClaimInput(
        claim_id=d["claim_id"], policy_id=pol.get("policy_id"), incident_date=inc.get("date"),
        incident_type=inc.get("type"), description=inc.get("description", ""), location=inc.get("location"),
        declared_amount=inc.get("estimated_amount_eur"), declared_coverage=pol.get("coverage"),
        declared_deductible=pol.get("deductible_eur"),
        attachments=[AttachmentRef(a["path"], a.get("type")) for a in d.get("attachments", [])],
        base_dir=Path(path).parent, allowed_root=root or Path(path).parent,
    )


def from_synthetic_entry(d: dict[str, Any], base_dir: Path, root: Path | None = None) -> ClaimInput:
    """Format of one entry of data/synthetic-dataset/claims.json."""
    inc = d.get("incident", {})
    return ClaimInput(
        claim_id=d["claim_id"], policy_id=d.get("policy_id"), incident_date=inc.get("date"),
        incident_type=inc.get("type"), description=inc.get("description", ""),
        declared_amount=d.get("estimated_amount_eur"),
        attachments=[AttachmentRef(a) if isinstance(a, str) else AttachmentRef(a["path"], a.get("type"))
                     for a in d.get("attachments", [])],
        base_dir=Path(base_dir), allowed_root=root or Path(base_dir),
    )


def load_synthetic_dataset(settings: Settings | None = None) -> list[ClaimInput]:
    s = settings or get_settings()
    base = s.data_root / "synthetic-dataset"
    entries = json.loads((base / "claims.json").read_text(encoding="utf-8"))
    return [from_synthetic_entry(e, base, s.data_root) for e in entries]


class PolicyRegistry:
    """Policies from policies.json + documented aliases (data/policy-aliases.json)."""

    def __init__(self, policies: list[dict[str, Any]], aliases: dict[str, str] | None = None):
        self.policies = {p["policy_id"]: p for p in policies}
        self.aliases = aliases or {}

    @classmethod
    def load(cls, settings: Settings | None = None) -> "PolicyRegistry":
        s = settings or get_settings()
        pol = json.loads((s.data_root / "synthetic-dataset" / "policies.json").read_text(encoding="utf-8"))
        alias_file = s.data_root / "policy-aliases.json"
        aliases = json.loads(alias_file.read_text(encoding="utf-8")).get("aliases", {}) if alias_file.exists() else {}
        return cls(pol, aliases)

    def resolve(self, policy_id: str | None) -> tuple[str | None, dict[str, Any] | None]:
        if not policy_id:
            return None, None
        rid = self.aliases.get(policy_id, policy_id)
        p = self.policies.get(rid)
        if p:
            p = {**p, "coverage_norm": [normalize_coverage(c) for c in p.get("coverage", [])]}
        return rid, p


def load_contract_text(settings: Settings | None = None) -> str:
    s = settings or get_settings()
    return (s.data_root / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md").read_text(encoding="utf-8")
