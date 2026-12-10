"""SQLite persistence (stdlib only). Replaces Supabase for a reproducible prototype."""
from __future__ import annotations

import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from ..schemas.common import ClaimStatus
from ..schemas.evidence_store import EvidenceStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
    claim_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL REFERENCES claims(claim_id),
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    doc_type TEXT,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence_stores (
    claim_id TEXT PRIMARY KEY REFERENCES claims(claim_id),
    store_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL REFERENCES claims(claim_id),
    decision_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    component TEXT NOT NULL,
    version TEXT NOT NULL,
    event TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL REFERENCES claims(claim_id),
    reviewer TEXT NOT NULL,
    action TEXT NOT NULL,
    final_decision TEXT,
    comment TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_claim ON audit_events(claim_id, id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_claim_id() -> str:
    return f"CLM-{datetime.now(timezone.utc):%Y%m%d}-{secrets.token_hex(3).upper()}"


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    # ---- claims ----
    def create_claim(self, metadata: dict[str, Any], claim_id: str | None = None) -> dict[str, Any]:
        cid = claim_id or new_claim_id()
        now = _now()
        with self.connect() as con:
            con.execute(
                "INSERT INTO claims(claim_id,status,metadata_json,created_at,updated_at) VALUES (?,?,?,?,?)",
                (cid, ClaimStatus.RECEIVED.value, json.dumps(metadata, ensure_ascii=False), now, now),
            )
        return self.get_claim(cid)  # type: ignore[return-value]

    @staticmethod
    def _claim_row(r: sqlite3.Row) -> dict[str, Any]:
        return {"claim_id": r["claim_id"], "status": r["status"],
                "metadata": json.loads(r["metadata_json"]),
                "created_at": r["created_at"], "updated_at": r["updated_at"]}

    def get_claim(self, claim_id: str) -> dict[str, Any] | None:
        with self.connect() as con:
            r = con.execute("SELECT * FROM claims WHERE claim_id=?", (claim_id,)).fetchone()
        return self._claim_row(r) if r else None

    def list_claims(self, status: ClaimStatus | None = None) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM claims", ()
        if status:
            q, args = q + " WHERE status=?", (status.value,)
        with self.connect() as con:
            rows = con.execute(q + " ORDER BY created_at DESC, claim_id", args).fetchall()
        return [self._claim_row(r) for r in rows]

    def set_status(self, claim_id: str, status: ClaimStatus) -> None:
        with self.connect() as con:
            cur = con.execute(
                "UPDATE claims SET status=?, updated_at=? WHERE claim_id=?",
                (status.value, _now(), claim_id),
            )
            if cur.rowcount == 0:
                raise KeyError(claim_id)

    # ---- evidence store (always validated before it is persisted) ----
    def save_evidence_store(self, store: EvidenceStore) -> None:
        payload = json.dumps(store.to_contract_dict(), ensure_ascii=False)
        with self.connect() as con:
            con.execute(
                "INSERT INTO evidence_stores(claim_id,store_json,updated_at) VALUES (?,?,?)"
                " ON CONFLICT(claim_id) DO UPDATE SET store_json=excluded.store_json, updated_at=excluded.updated_at",
                (store.claim_id, payload, _now()),
            )

    def get_evidence_store(self, claim_id: str) -> EvidenceStore | None:
        with self.connect() as con:
            r = con.execute("SELECT store_json FROM evidence_stores WHERE claim_id=?", (claim_id,)).fetchone()
        return EvidenceStore.model_validate_json(r["store_json"]) if r else None

    # ---- documents ----
    def add_document(self, claim_id: str, filename: str, stored_path: str, doc_type: str | None, sha256: str, size: int) -> None:
        with self.connect() as con:
            con.execute("INSERT INTO documents(claim_id,filename,stored_path,doc_type,sha256,size_bytes,created_at) VALUES (?,?,?,?,?,?,?)",
                        (claim_id, filename, stored_path, doc_type, sha256, size, _now()))

    def list_documents(self, claim_id: str) -> list[dict[str, Any]]:
        with self.connect() as con:
            rows = con.execute("SELECT * FROM documents WHERE claim_id=? ORDER BY id", (claim_id,)).fetchall()
        return [dict(r) for r in rows]

    # ---- decisions and reviews ----
    def save_decision(self, claim_id: str, decision: dict[str, Any]) -> None:
        with self.connect() as con:
            con.execute("INSERT INTO decisions(claim_id,decision_json,created_at) VALUES (?,?,?)",
                        (claim_id, json.dumps(decision, ensure_ascii=False), _now()))

    def latest_decision(self, claim_id: str) -> dict[str, Any] | None:
        with self.connect() as con:
            r = con.execute("SELECT decision_json FROM decisions WHERE claim_id=? ORDER BY id DESC LIMIT 1", (claim_id,)).fetchone()
        return json.loads(r["decision_json"]) if r else None

    def add_review(self, claim_id: str, reviewer: str, action: str, final_decision: str | None, comment: str) -> None:
        with self.connect() as con:
            con.execute("INSERT INTO reviews(claim_id,reviewer,action,final_decision,comment,created_at) VALUES (?,?,?,?,?,?)",
                        (claim_id, reviewer, action, final_decision, comment, _now()))

    def list_reviews(self, claim_id: str) -> list[dict[str, Any]]:
        with self.connect() as con:
            rows = con.execute("SELECT * FROM reviews WHERE claim_id=? ORDER BY id", (claim_id,)).fetchall()
        return [dict(r) for r in rows]
