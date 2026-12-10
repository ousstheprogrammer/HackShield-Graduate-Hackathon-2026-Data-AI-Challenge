"""Validate a payload against the official JSON schema file (does IO: NOT imported by the arbiter)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema


def validate_against_contract(payload: dict[str, Any], schema_path: Path) -> None:
    """Validate a payload against the official JSON schema (raises ValidationError)."""
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    jsonschema.validate(instance=payload, schema=schema)
