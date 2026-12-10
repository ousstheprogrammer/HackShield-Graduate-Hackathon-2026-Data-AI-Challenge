"""FastAPI entry point: claim management, document upload, analysis, results, audit, review."""
from __future__ import annotations

import dataclasses
import logging
import shutil
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from . import __version__
from .audit import AuditTrail
from .config import Settings, get_settings
from .ingestion.loader import AttachmentRef, ClaimInput, load_synthetic_dataset
from .ingestion.validator import ValidationFailure, safe_filename, validate_file
from .orchestrator import PipelineContext, analyze
from .schemas.common import ClaimStatus, Decision, Route
from .schemas.evidence_store import EvidenceStore
from .storage import Database

log = logging.getLogger("autoclaim")


class ClaimCreate(BaseModel):
    """Claim metadata. Free text is stored but never written to application logs."""

    model_config = ConfigDict(extra="forbid")

    policy_id: str | None = Field(default=None, max_length=64)
    incident_date: date
    incident_type: str | None = Field(default=None, max_length=64)
    description: str = Field(min_length=1, max_length=2000)
    estimated_amount_eur: float = Field(ge=0, le=10_000_000)
    reported_by: str = Field(default="policyholder", max_length=64)


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewer: str = Field(min_length=1, max_length=80)
    action: Literal["confirm", "override", "request_info"]
    final_decision: Decision | None = None
    comment: str = Field(min_length=3, max_length=2000)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    db = Database(settings.db_path)
    audit = AuditTrail(db)
    base_ctx = PipelineContext.default(settings)

    app = FastAPI(
        title="AutoClaim Intelligence API", version=__version__,
        description="Explainable automobile claim triage (VeriClaim hackathon, team The Infinite Loops). "
        "Outputs are preliminary automated assessments on synthetic data, not binding insurance decisions.")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
    app.state.db, app.state.audit, app.state.settings = db, audit, settings

    def need(claim_id: str) -> dict[str, Any]:
        c = db.get_claim(claim_id)
        if not c:
            raise HTTPException(404, f"claim {claim_id} not found")
        return c

    def claim_input(c: dict[str, Any]) -> ClaimInput:
        m, cdir = c["metadata"], settings.upload_dir / c["claim_id"]
        docs = db.list_documents(c["claim_id"])
        return ClaimInput(claim_id=c["claim_id"], policy_id=m.get("policy_id"), incident_date=m.get("incident_date"),
                          incident_type=m.get("incident_type"), description=m.get("description", ""),
                          declared_amount=m.get("estimated_amount_eur"),
                          attachments=[AttachmentRef(d["filename"]) for d in docs], base_dir=cdir, allowed_root=cdir)

    def history_for(claim_id: str) -> list[dict[str, Any]]:
        out = []
        for o in db.list_claims():
            if o["claim_id"] == claim_id:
                continue
            m = o["metadata"]
            rid, _ = base_ctx.registry.resolve(m.get("policy_id"))
            out.append({"claim_id": o["claim_id"], "policy_id": rid, "date": m.get("incident_date"), "amount": m.get("estimated_amount_eur")})
        return out

    def store_file(claim_id: str, src: Path, filename: str, claimed_mime: str | None = None) -> dict[str, Any]:
        """Validate then keep a file for a claim. Invalid files are never kept."""
        cdir = settings.upload_dir / claim_id
        cdir.mkdir(parents=True, exist_ok=True)
        name = safe_filename(filename)
        dest = cdir / name
        if dest.exists():
            dest = cdir / f"{len(list(cdir.iterdir()))}_{name}"
        shutil.copyfile(src, dest)
        try:
            vf = validate_file(dest, settings.max_upload_mb, claimed_mime)
        except ValidationFailure as e:
            dest.unlink(missing_ok=True)
            audit.record(claim_id, "ingestion", "document_rejected", {"filename": name, "code": e.code, "reason": e.reason})
            raise
        db.add_document(claim_id, dest.name, str(dest), vf.kind, vf.sha256, vf.size)
        audit.record(claim_id, "ingestion", "document_uploaded", {"filename": dest.name, "kind": vf.kind, "sha256": vf.sha256[:16], "size": vf.size})
        return {"filename": dest.name, "kind": vf.kind, "sha256": vf.sha256, "size": vf.size}

    def run_analysis(claim_id: str) -> dict[str, Any]:
        c = need(claim_id)
        db.set_status(claim_id, ClaimStatus.VALIDATING)
        audit.record(claim_id, "orchestrator", "analysis_started", {})
        try:
            db.set_status(claim_id, ClaimStatus.PROCESSING)
            ctx = dataclasses.replace(base_ctx, history=history_for(claim_id),
                                      audit=lambda comp, ev, payload: audit.record(claim_id, comp, ev, payload))
            res = analyze(claim_input(c), ctx)
        except Exception as exc:  # noqa: BLE001
            db.set_status(claim_id, ClaimStatus.FAILED)
            audit.record(claim_id, "orchestrator", "analysis_failed", {"error": type(exc).__name__, "detail": str(exc)[:300]})
            log.exception("analysis failed id=%s", claim_id)
            raise HTTPException(500, f"analysis failed: {type(exc).__name__}") from exc
        db.save_evidence_store(res.store)
        db.save_decision(claim_id, res.to_dict()["decision"] | {"letter": res.letter, "timings_ms": res.timings_ms})
        db.set_status(claim_id, ClaimStatus.HUMAN_REVIEW if res.decision.needs_human_review else ClaimStatus.COMPLETED)
        audit.record(claim_id, "orchestrator", "analysis_completed", {"status": db.get_claim(claim_id)["status"], "total_ms": res.timings_ms["total"]})
        return {"claim_id": claim_id, "status": db.get_claim(claim_id)["status"], **res.to_dict()}

    @app.get("/health", tags=["system"])
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__}

    @app.post("/api/claims", status_code=201, tags=["claims"])
    def create_claim(body: ClaimCreate) -> dict[str, Any]:
        claim = db.create_claim(body.model_dump(mode="json"))
        audit.record(claim["claim_id"], "claims_api", "claim_created", {"policy_id": body.policy_id, "has_description": True})
        log.info("claim created id=%s", claim["claim_id"])
        return claim

    @app.get("/api/claims", tags=["claims"])
    def list_claims(status: ClaimStatus | None = Query(default=None)) -> list[dict[str, Any]]:
        out = []
        for c in db.list_claims(status):
            d = db.latest_decision(c["claim_id"])
            out.append({**c, "decision": d["decision"] if d else None, "route": d["route"] if d else None,
                        "fraud_score": d["fraud_score"] if d else None, "fraud_level": d["fraud_level"] if d else None})
        return out

    @app.get("/api/claims/{claim_id}", tags=["claims"])
    def get_claim(claim_id: str) -> dict[str, Any]:
        c = need(claim_id)
        return {**c, "documents": db.list_documents(claim_id), "reviews": db.list_reviews(claim_id)}

    @app.post("/api/claims/{claim_id}/documents", status_code=201, tags=["claims"])
    async def upload_document(claim_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
        need(claim_id)
        tmp = settings.upload_dir / f".incoming-{claim_id}"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        size = 0
        with tmp.open("wb") as fh:  # stream with a hard size cap (do not trust Content-Length)
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_mb * 1024 * 1024:
                    fh.close()
                    tmp.unlink(missing_ok=True)
                    audit.record(claim_id, "ingestion", "document_rejected", {"filename": safe_filename(file.filename or ""), "code": "file_too_large"})
                    raise HTTPException(413, f"file exceeds {settings.max_upload_mb} MB")
                fh.write(chunk)
        try:
            return store_file(claim_id, tmp, file.filename or "upload", file.content_type)
        except ValidationFailure as e:
            raise HTTPException(422, {"code": e.code, "reason": e.reason, "error_state": e.state.value}) from e
        finally:
            tmp.unlink(missing_ok=True)

    @app.get("/api/claims/{claim_id}/documents/{filename}", tags=["claims"])
    def download_document(claim_id: str, filename: str) -> FileResponse:
        """Serve a stored document for preview. Only files registered for this claim are served."""
        need(claim_id)
        doc = next((d for d in db.list_documents(claim_id) if d["filename"] == filename), None)
        path = Path(doc["stored_path"]).resolve() if doc else None
        root = (settings.upload_dir / claim_id).resolve()
        if not doc or not path or root not in path.parents or not path.is_file():
            raise HTTPException(404, "document not found")
        media = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8"}
        return FileResponse(path, media_type=media.get(path.suffix.lower(), "application/octet-stream"),
                            headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'", "X-Content-Type-Options": "nosniff"})

    @app.post("/api/claims/{claim_id}/analyze", tags=["analysis"])
    def analyze_claim(claim_id: str) -> dict[str, Any]:
        return run_analysis(claim_id)

    def stored(claim_id: str) -> tuple[EvidenceStore, dict[str, Any]]:
        need(claim_id)
        store, dec = db.get_evidence_store(claim_id), db.latest_decision(claim_id)
        if not store or not dec:
            raise HTTPException(409, "claim has not been analyzed yet; call POST /analyze first")
        return store, dec

    @app.get("/api/claims/{claim_id}/results", tags=["analysis"])
    def results(claim_id: str) -> dict[str, Any]:
        store, dec = stored(claim_id)
        return {"claim": need(claim_id), "evidence_store": store.to_contract_dict(), "decision": dec}

    @app.get("/api/claims/{claim_id}/evidence", tags=["analysis"])
    def evidence(claim_id: str) -> dict[str, Any]:
        store, _ = stored(claim_id)
        return store.to_contract_dict()

    @app.get("/api/claims/{claim_id}/fraud-analysis", tags=["analysis"])
    def fraud_analysis(claim_id: str) -> dict[str, Any]:
        store, _ = stored(claim_id)
        f = store.fraud
        return {"fraud_risk_score": f.score, "risk_level": f.level, "indicators": f.indicators, "signals": f.signals,
                "note": "A risk indicator is not proof of fraud; it triggers verification by a human."}

    @app.get("/api/claims/{claim_id}/decision", tags=["analysis"])
    def decision(claim_id: str) -> dict[str, Any]:
        return stored(claim_id)[1]

    @app.get("/api/claims/{claim_id}/audit", tags=["audit"])
    def get_audit(claim_id: str) -> dict[str, Any]:
        need(claim_id)
        return {"claim_id": claim_id, "chain_valid": audit.verify(claim_id), "events": audit.events(claim_id)}

    @app.post("/api/claims/{claim_id}/review", tags=["review"])
    def review(claim_id: str, body: ReviewIn) -> dict[str, Any]:
        c = need(claim_id)
        _, dec = stored(claim_id)
        if body.action == "override" and body.final_decision is None:
            raise HTTPException(422, "override requires final_decision")
        db.add_review(claim_id, body.reviewer, body.action, body.final_decision.value if body.final_decision else None, body.comment)
        audit.record(claim_id, "human_review", f"review_{body.action}", {"reviewer": body.reviewer, "automated_decision": dec["decision"],
                                                                         "final_decision": body.final_decision.value if body.final_decision else dec["decision"]})
        if body.action != "request_info":
            db.set_status(claim_id, ClaimStatus.COMPLETED)
        return {**db.get_claim(claim_id), "reviews": db.list_reviews(claim_id)}

    @app.get("/api/stats", tags=["dashboard"])
    def stats() -> dict[str, Any]:
        claims = db.list_claims()
        decs = [(c, db.latest_decision(c["claim_id"])) for c in claims]
        done = [(c, d) for c, d in decs if d]
        times = [d["timings_ms"]["total"] for _, d in done if d.get("timings_ms")]
        return {"total": len(claims), "processed": len(done),
                "requiring_review": sum(1 for _, d in done if d["needs_human_review"]),
                "covered": sum(1 for _, d in done if d["decision"] == Decision.COVERED.value),
                "not_covered": sum(1 for _, d in done if d["decision"] == Decision.NOT_COVERED.value),
                "fraud_review": sum(1 for _, d in done if d["route"] == Route.FRAUD_REVIEW.value),
                "high_risk": sum(1 for _, d in done if d["fraud_level"] == "high"),
                "avg_processing_ms": round(sum(times) / len(times), 1) if times else None,
                "fraud_level_distribution": dict(Counter(d["fraud_level"] for _, d in done)),
                "by_status": dict(Counter(c["status"] for c in claims))}

    @app.post("/api/demo/load", tags=["demo"])
    def load_demo() -> list[dict[str, Any]]:
        """Load the 4 synthetic starter cases through the normal upload + analyze path (idempotent)."""
        out = []
        for ci in load_synthetic_dataset(settings):
            if db.get_claim(ci.claim_id):
                out.append({"claim_id": ci.claim_id, "skipped": True})
                continue
            db.create_claim({"policy_id": ci.policy_id, "incident_date": ci.incident_date, "incident_type": ci.incident_type,
                             "description": ci.description, "estimated_amount_eur": ci.declared_amount, "reported_by": "policyholder"}, ci.claim_id)
            audit.record(ci.claim_id, "claims_api", "claim_created", {"policy_id": ci.policy_id, "source": "synthetic-dataset"})
            for a in ci.attachments:
                src = (ci.base_dir / a.path).resolve()
                if settings.data_root.resolve() in src.parents and src.is_file():
                    try:
                        store_file(ci.claim_id, src, src.name)
                    except ValidationFailure:
                        pass  # recorded in the audit trail; analysis will flag the incomplete file set
            r = run_analysis(ci.claim_id)
            out.append({"claim_id": ci.claim_id, "decision": r["decision"]["decision"], "route": r["decision"]["route"]})
        return out

    return app


app = create_app()
