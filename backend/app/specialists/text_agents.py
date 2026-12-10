"""Form agent and document agent: write structured evidence, never decisions."""
from __future__ import annotations

import io
from pathlib import Path

from ..ingestion.loader import ClaimInput
from ..pdflib import pdf_lib
from ..lexicon import (find_labeled_amount, find_labeled_date, find_reference, find_zone, infer_incident_type,
                       parse_date)
from ..schemas.evidence_store import Evidence, SourceType


class ExtractionFailed(Exception):
    pass


def form_agent(claim: ClaimInput) -> list[Evidence]:
    """Turn the declared form fields into evidence. Missing fields produce no evidence."""
    ev: list[Evidence] = []
    ref = "claim.json"
    d = parse_date(claim.incident_date)
    if d:
        ev.append(Evidence(evidence_id="ev-form-incident-date", source_type=SourceType.FORM,
                           source_ref=f"{ref}#/incident/date", confidence=1.0,
                           claim=f"The declared incident date is {d.isoformat()}.",
                           attributes={"incident_date": d.isoformat()}))
    itype, inferred = claim.incident_type, False
    if not itype:
        itype, inferred = infer_incident_type(claim.description), True
    if itype:
        ev.append(Evidence(evidence_id="ev-form-incident-type", source_type=SourceType.FORM,
                           source_ref=f"{ref}#/incident/type", confidence=0.75 if inferred else 1.0,
                           claim=f"The incident type is {itype}" + (" (inferred from the description)." if inferred else "."),
                           attributes={"incident_type": itype, "inferred": inferred}))
    if claim.description:
        ev.append(Evidence(evidence_id="ev-form-description", source_type=SourceType.FORM,
                           source_ref=f"{ref}#/incident/description", confidence=1.0,
                           claim="The claimant provided an incident description.",
                           attributes={"description": claim.description}))
    if claim.declared_amount is not None:
        ev.append(Evidence(evidence_id="ev-form-amount", source_type=SourceType.FORM,
                           source_ref=f"{ref}#/estimated_amount_eur", confidence=1.0,
                           claim=f"The claimed amount is {claim.declared_amount:g} EUR.",
                           attributes={"amount_eur": float(claim.declared_amount)}))
    if claim.policy_id:
        ev.append(Evidence(evidence_id="ev-form-policy-id", source_type=SourceType.FORM,
                           source_ref=f"{ref}#/policy_id", confidence=1.0,
                           claim=f"The claim references policy {claim.policy_id}.",
                           attributes={"policy_id": claim.policy_id}))
    return ev


def read_document_text(path: Path, ext: str) -> tuple[str, float, str]:
    """Return (text, confidence, method). PDF text layer first, OCR as fallback."""
    if ext == ".txt":
        return path.read_text(encoding="utf-8"), 0.99, "plain_text"
    if ext == ".pdf":
        fitz = pdf_lib()

        with fitz.open(path) as doc:
            text = "\n".join(p.get_text() for p in doc)
        if text.strip():
            return text, 0.97, "pdf_text_layer"
        return _ocr_pdf(path)
    return _ocr_image(path.read_bytes())


def _ocr_image(data: bytes) -> tuple[str, float, str]:
    try:
        import pytesseract
        from PIL import Image

        img = Image.open(io.BytesIO(data)).convert("L")
        d = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
        words = [(w, float(c)) for w, c in zip(d["text"], d["conf"]) if w.strip() and float(c) >= 0]
        if not words:
            raise ExtractionFailed("OCR found no text")
        conf = sum(c for _, c in words) / len(words) / 100.0
        return pytesseract.image_to_string(img), round(min(0.95, conf) * 0.95, 3), "tesseract_ocr"
    except ExtractionFailed:
        raise
    except Exception as exc:  # noqa: BLE001 - Tesseract missing or failing
        raise ExtractionFailed(f"OCR unavailable or failed: {type(exc).__name__}: {exc}") from exc


def _ocr_pdf(path: Path) -> tuple[str, float, str]:
    fitz = pdf_lib()
    with fitz.open(path) as doc:
        parts, confs = [], []
        for page in doc:
            pix = page.get_pixmap(dpi=200)
            t, c, _ = _ocr_image(pix.tobytes("png"))
            parts.append(t)
            confs.append(c)
    return "\n".join(parts), min(confs) if confs else 0.0, "tesseract_ocr_pdf"


def classify_document(name: str, text: str) -> str:
    blob = f"{name} {text[:400]}".lower()
    if any(k in blob for k in ("police", "constat", "rapport de", "accident report")):
        return "police_report"
    if any(k in blob for k in ("devis", "estimate", "repair", "r\u00e9paration", "reparation")):
        return "estimate"
    return "unknown"


def document_agent(name: str, text: str, confidence: float, method: str) -> list[Evidence]:
    """Extract structured fields from an estimate or police report (FR/EN)."""
    kind = classify_document(name, text)
    ev: list[Evidence] = []
    if kind == "estimate":
        amount, snippet = find_labeled_amount(text)
        if amount is not None:
            ev.append(Evidence(evidence_id="ev-pdf-estimate-amount", source_type=SourceType.PDF,
                               source_ref=f"{name}#{snippet}", confidence=confidence,
                               claim=f"The repair estimate states an amount of {amount:g} EUR.",
                               attributes={"amount_eur": amount, "method": method}))
        d, snippet = find_labeled_date(text, r"date\s+du\s+devis|date\s+d['\u2019]estimation|estimate\s+date|date\s+of\s+(?:the\s+)?estimate")
        if d:
            ev.append(Evidence(evidence_id="ev-pdf-estimate-date", source_type=SourceType.PDF,
                               source_ref=f"{name}#{snippet}", confidence=confidence,
                               claim=f"The repair estimate is dated {d.isoformat()}.",
                               attributes={"estimate_date": d.isoformat(), "method": method}))
        zone = find_zone(text)
        if zone:
            ev.append(Evidence(evidence_id="ev-pdf-estimate-zone", source_type=SourceType.PDF,
                               source_ref=f"{name}#Zone", confidence=confidence,
                               claim=f"The repair estimate covers: {zone}.", attributes={"zone": zone, "method": method}))
        ref = find_reference(text)
        if ref:
            ev.append(Evidence(evidence_id="ev-pdf-estimate-reference", source_type=SourceType.PDF,
                               source_ref=f"{name}#Reference", confidence=confidence,
                               claim=f"The estimate reference is {ref}.", attributes={"reference": ref}))
        if amount is None:
            raise ExtractionFailed(f"{name}: estimate recognised but no amount could be extracted")
    elif kind == "police_report":
        d, snippet = find_labeled_date(text, r"date\s+du\s+(?:sinistre|constat|accident)|date\s+of\s+(?:the\s+)?(?:accident|incident)|accident\s+date")
        if d is None:
            raise ExtractionFailed(f"{name}: police report recognised but no incident date found")
        ev.append(Evidence(evidence_id="ev-pdf-police-date", source_type=SourceType.PDF,
                           source_ref=f"{name}#{snippet}", confidence=confidence,
                           claim=f"The police report gives the accident date {d.isoformat()}.",
                           attributes={"police_date": d.isoformat(), "method": method}))
    else:
        raise ExtractionFailed(f"{name}: document type not recognised (estimate / police report)")
    return ev
