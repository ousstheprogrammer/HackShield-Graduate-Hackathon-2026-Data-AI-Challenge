"""Append-only audit trail with a SHA-256 hash chain per claim.

Each event stores the hash of the previous event, so any later edit or deletion
of a row breaks `verify()`. This makes the trail tamper-evident (not tamper-proof:
someone with database write access could rebuild the whole chain).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from .. import __version__
from ..storage.sqlite import Database

GENESIS = "0" * 64


def _hash(prev: str, ts: str, component: str, version: str, event: str, payload_json: str) -> str:
    raw = "|".join([prev, ts, component, version, event, payload_json])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AuditTrail:
    def __init__(self, db: Database):
        self.db = db

    def record(
        self,
        claim_id: str,
        component: str,
        event: str,
        payload: dict[str, Any] | None = None,
        version: str = __version__,
    ) -> dict[str, Any]:
        ts = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        payload_json = json.dumps(payload or {}, sort_keys=True, ensure_ascii=False)
        with self.db.connect() as con:
            row = con.execute(
                "SELECT hash FROM audit_events WHERE claim_id=? ORDER BY id DESC LIMIT 1",
                (claim_id,),
            ).fetchone()
            prev = row["hash"] if row else GENESIS
            h = _hash(prev, ts, component, version, event, payload_json)
            con.execute(
                "INSERT INTO audit_events(claim_id, ts, component, version, event, payload_json, prev_hash, hash)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (claim_id, ts, component, version, event, payload_json, prev, h),
            )
        return {"claim_id": claim_id, "ts": ts, "component": component, "version": version,
                "event": event, "payload": payload or {}, "hash": h}

    def events(self, claim_id: str) -> list[dict[str, Any]]:
        with self.db.connect() as con:
            rows = con.execute(
                "SELECT * FROM audit_events WHERE claim_id=? ORDER BY id", (claim_id,)
            ).fetchall()
        return [
            {"ts": r["ts"], "component": r["component"], "version": r["version"],
             "event": r["event"], "payload": json.loads(r["payload_json"]), "hash": r["hash"]}
            for r in rows
        ]

    def verify(self, claim_id: str) -> bool:
        with self.db.connect() as con:
            rows = con.execute(
                "SELECT * FROM audit_events WHERE claim_id=? ORDER BY id", (claim_id,)
            ).fetchall()
        prev = GENESIS
        for r in rows:
            expected = _hash(prev, r["ts"], r["component"], r["version"], r["event"], r["payload_json"])
            if r["prev_hash"] != prev or r["hash"] != expected:
                return False
            prev = r["hash"]
        return True
