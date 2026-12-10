"""EvidenceStore: Pydantic mirror of contracts/evidence-store.schema.json.

The JSON schema is the official contract. These models are stricter than the
schema (unique ids, no unknown keys). This module does no IO so that the blind arbiter can
import it; checking a payload against the schema FILE lives in `contract_check.py`.
"""
from __future__ import annotations

import re
from enum import Enum
from typing import Any, Iterable

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .common import CheckState

EVIDENCE_ID_RE = re.compile(r"^ev-[a-z0-9-]+$")


class SourceType(str, Enum):
    FORM = "form"
    IMAGE = "image"
    PDF = "pdf"
    AUDIO = "audio"
    CONTRACT = "contract"


class ConsistencyStatus(str, Enum):
    CONSISTENT = "consistent"
    AMBIGUOUS = "ambiguous"
    INCONSISTENT = "inconsistent"


class CitationError(ValueError):
    """Raised when a citation points to an evidence id that does not exist."""

    def __init__(self, missing: list[str]):
        self.missing = missing
        super().__init__(f"citation_invalid: unknown evidence ids {missing}")


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str
    source_type: SourceType
    source_ref: str | None = None
    claim: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    attributes: dict[str, Any] | None = None

    @field_validator("evidence_id")
    @classmethod
    def _check_id(cls, v: str) -> str:
        if not EVIDENCE_ID_RE.match(v):
            raise ValueError(f"evidence_id must match {EVIDENCE_ID_RE.pattern!r}: {v!r}")
        return v


class Fraud(BaseModel):
    """Official fields `score` and `signals`; `level` and `indicators` are optional
    additions (the official schema does not forbid extra properties)."""

    model_config = ConfigDict(extra="forbid")

    score: float = Field(ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)
    level: str | None = None  # low | medium | high | unknown
    indicators: list[dict[str, Any]] | None = None


class Consistency(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)
    checks: list[dict[str, Any]] | None = None  # per-check 4-state detail


class EvidenceStore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1)
    domain: str = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: Fraud
    consistency: Consistency

    @field_validator("domain")
    @classmethod
    def _domain(cls, v: str) -> str:
        if v != "auto":
            raise ValueError("domain must be 'auto'")
        return v

    @model_validator(mode="after")
    def _unique_ids(self) -> "EvidenceStore":
        seen: set[str] = set()
        dupes = [e.evidence_id for e in self.evidences if e.evidence_id in seen or seen.add(e.evidence_id)]
        if dupes:
            raise ValueError(f"duplicate evidence_id: {sorted(set(dupes))}")
        return self

    # ---- helpers used by the blind arbiter and the citation validator ----
    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> Evidence | None:
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def require_ids(self, cited: Iterable[str]) -> None:
        """Raise CitationError if any cited id is absent from the store."""
        known = self.ids()
        missing = sorted({c for c in cited if c not in known})
        if missing:
            raise CitationError(missing)

    def to_contract_dict(self) -> dict[str, Any]:
        """Serialise to the exact JSON shape of the official contract."""
        return self.model_dump(mode="json", exclude_none=True)


def aggregate_consistency(states: Iterable[CheckState]) -> ConsistencyStatus:
    """Map the internal 4-state checks to the official 3-state status.

    any INCONSISTENT -> inconsistent; else any MISSING/UNVERIFIABLE -> ambiguous;
    else consistent (an empty list of checks is ambiguous: nothing was verified).
    """
    states = list(states)
    if not states:
        return ConsistencyStatus.AMBIGUOUS
    if CheckState.INCONSISTENT in states:
        return ConsistencyStatus.INCONSISTENT
    if any(s in (CheckState.MISSING, CheckState.UNVERIFIABLE) for s in states):
        return ConsistencyStatus.AMBIGUOUS
    return ConsistencyStatus.CONSISTENT
