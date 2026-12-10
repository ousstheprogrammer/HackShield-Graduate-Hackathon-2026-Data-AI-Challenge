"""Environment-driven configuration.

All values can be overridden with VERICLAIM_* environment variables or a local
`.env` file at the repository root (never committed, see .gitignore).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> parents[2] is the repository root.
REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_prefix="VERICLAIM_", extra="ignore"
    )

    db_path: Path = REPO_ROOT / "backend" / "var" / "autoclaim.db"
    upload_dir: Path = REPO_ROOT / "backend" / "var" / "uploads"
    # Only files below this directory may be referenced by claim attachments
    # (path-traversal protection, used from Phase 3 on).
    data_root: Path = REPO_ROOT / "data"
    contract_schema_path: Path = REPO_ROOT / "contracts" / "evidence-store.schema.json"
    decision_config_path: Path = REPO_ROOT / "backend" / "app" / "decision_config.json"
    max_upload_mb: int = 10
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]


@lru_cache
def get_settings() -> Settings:
    return Settings()


def load_decision_config(path: Path | None = None) -> dict:
    import json

    return json.loads(Path(path or get_settings().decision_config_path).read_text(encoding="utf-8"))
