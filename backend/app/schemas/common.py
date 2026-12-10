"""Enumerations shared by the whole pipeline."""
from __future__ import annotations

from enum import Enum


class ClaimStatus(str, Enum):
    RECEIVED = "RECEIVED"
    VALIDATING = "VALIDATING"
    PROCESSING = "PROCESSING"
    ANALYZED = "ANALYZED"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ErrorState(str, Enum):
    """Official minimal error states from ARCHITECTURE.md."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class Decision(str, Enum):
    COVERED = "covered"
    NOT_COVERED = "not_covered"
    HUMAN_REVIEW = "human_review"


class Route(str, Enum):
    """Routing outcome. `fraud_review` is a route, not a coverage decision."""

    AUTOMATIC = "automatic"
    HUMAN_REVIEW = "human_review"
    FRAUD_REVIEW = "fraud_review"


class CheckState(str, Enum):
    """Per-check cross-document result (internal 4-state view)."""

    CONSISTENT = "consistent"
    INCONSISTENT = "inconsistent"
    MISSING = "missing"
    UNVERIFIABLE = "unverifiable"
