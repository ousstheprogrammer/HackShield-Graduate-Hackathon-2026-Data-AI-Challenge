"""Decision output. Field names follow RESULTS_EXPECTATIONS.md plus traceability extras."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .common import Decision, ErrorState, Route

DISCLAIMER = ("Preliminary automated assessment produced by a hackathon prototype on synthetic data. "
              "It is not a legally binding insurance decision.")


class DecisionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    decision: Decision
    route: Route
    fraud_score: float = Field(ge=0, le=1)
    fraud_level: str = "unknown"
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    error_state: ErrorState | None = None
    missing_information: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    relevant_clauses: list[dict[str, Any]] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    decision_trace: list[dict[str, Any]] = Field(default_factory=list)
    config_version: str = ""
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    disclaimer: str = DISCLAIMER
