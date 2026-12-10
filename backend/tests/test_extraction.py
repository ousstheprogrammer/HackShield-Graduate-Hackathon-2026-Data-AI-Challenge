import shutil
from datetime import date

import pytest

from app.lexicon import (clause_role, directions, find_labeled_amount, hedging_terms, infer_incident_type,
                         normalize_coverage, normalize_number, parse_date)
from app.specialists.image_agent import analyze_raster, analyze_svg, image_agent, severity_from_area
from app.specialists.text_agents import ExtractionFailed, document_agent, read_document_text

try:
    import pymupdf as fitz
except ImportError:
    import fitz

HAS_TESS = shutil.which("tesseract") is not None


@pytest.mark.parametrize("tok,val", [("1850", 1850.0), ("1 850,00", 1850.0), ("1.850,50", 1850.5), ("1,850.00", 1850.0),
                                     ("1850.5", 1850.5), ("1.850", 1850.0), ("12,5", 12.5)])
def test_number_formats(tok, val):
    assert normalize_number(tok) == val


@pytest.mark.parametrize("text,val", [("Montant total TTC: 1850 EUR", 1850.0), ("Total amount: EUR 2,300.00", 2300.0),
                                      ("Montant: 1 200,50 €", 1200.5)])
def test_labeled_amount(text, val):
    assert find_labeled_amount(text)[0] == val


def test_dates():
    assert parse_date("2026-11-17") == date(2026, 11, 17) and parse_date("17/11/2026") == date(2026, 11, 17)
    assert parse_date("garbage") is None and parse_date(None) is None


@pytest.mark.parametrize("text,dirs", [("aile avant gauche et portiere avant gauche", {"side"}), ("pare-chocs avant", {"front"}),
                                       ("pare-chocs arriere", {"rear"}), ("Lateral impact while parking.", {"side"}),
                                       ("Major damage reported", set())])
def test_directions(text, dirs):
    assert directions(text) == dirs


@pytest.mark.parametrize("text,t", [("Engine failure without a collision.", "mechanical_failure"), ("Choc lateral gauche", "collision"),
                                    ("Car stolen", "theft"), ("nothing here", None)])
def test_incident_type_inference(text, t):
    assert infer_incident_type(text) == t


def test_hedging_and_coverage_and_role():
    assert hedging_terms("Major damage after an alleged overnight incident") == ["alleged", "overnight"]
    assert normalize_coverage("dommages collision") == "collision_damage" and normalize_coverage("glass") == "glass"
    assert clause_role("Missing evidence does not prove fraud.", "Evidence requirement") == "evidence_requirement"


FR = "DEVIS DE REPARATION\nReference: DEV-9\nZone: aile avant gauche\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n"
EN = "REPAIR ESTIMATE\nReference: R-1\nDamaged area: front bumper\nTotal amount: EUR 1,850.00\nEstimate date: 18/11/2026\n"


@pytest.mark.parametrize("text", [FR, EN])
def test_estimate_extraction_fr_en(text):
    ev = {e.evidence_id: e for e in document_agent("repair-estimate.txt", text, 0.99, "plain_text")}
    assert ev["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850.0
    assert ev["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"
    assert ev["ev-pdf-estimate-amount"].confidence == 0.99 and ev["ev-pdf-estimate-amount"].source_ref.startswith("repair-estimate.txt#")


def test_missing_amount_is_not_invented():
    with pytest.raises(ExtractionFailed):
        document_agent("repair-estimate.txt", "DEVIS\nMontant: [illisible]\nDate du devis: 2026-11-18\n", 0.99, "plain_text")


def test_police_report_date():
    ev = document_agent("police-report.txt", "POLICE REPORT\nDate of accident: 2026-11-17\n", 0.99, "plain_text")
    assert ev[0].evidence_id == "ev-pdf-police-date" and ev[0].attributes["police_date"] == "2026-11-17"


def test_unknown_document_type_rejected():
    with pytest.raises(ExtractionFailed):
        document_agent("notes.txt", "shopping list", 0.99, "plain_text")


def test_pdf_text_layer(tmp_path):
    p = tmp_path / "devis.pdf"
    d = fitz.open(); pg = d.new_page()
    for i, line in enumerate(FR.splitlines()):
        pg.insert_text((72, 72 + 18 * i), line)
    d.save(p); d.close()
    text, conf, method = read_document_text(p, ".pdf")
    assert method == "pdf_text_layer" and "1850" in text
    assert any(e.evidence_id == "ev-pdf-estimate-amount" for e in document_agent("devis.pdf", text, conf, method))


@pytest.mark.skipif(not HAS_TESS, reason="Tesseract not installed")
def test_ocr_on_rendered_image(tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("L", (900, 260), 255); dr = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 30)
    except OSError:
        font = ImageFont.load_default()
    dr.text((20, 20), "REPAIR ESTIMATE", fill=0, font=font)
    dr.text((20, 80), "Total amount: EUR 1850.00", fill=0, font=font)
    dr.text((20, 140), "Estimate date: 2026-11-18", fill=0, font=font)
    p = tmp_path / "estimate-scan.png"; img.save(p)
    text, conf, method = read_document_text(p, ".png")
    assert method == "tesseract_ocr" and 0 < conf < 0.96
    ev = {e.evidence_id: e for e in document_agent("estimate-scan.png", text, conf, method)}
    assert ev["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850.0
    assert ev["ev-pdf-estimate-amount"].confidence < 0.99  # OCR is less certain than plain text


def test_svg_damage_detection():
    red = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="M10 10 L30 10 L30 30 L10 30 Z" fill="#dc4b4b"/><text>Zone a analyser : capot</text></svg>'
    r = analyze_svg(red.encode())
    assert r["damage_detected"] and r["zone"] == "capot" and r["bbox"] == [10.0, 10.0, 30.0, 30.0] and r["area_fraction"] == 0.04
    clean = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="#eeeeee"/></svg>'
    assert not analyze_svg(clean.encode())["damage_detected"]


def test_severity_bands():
    assert [severity_from_area(x) for x in (0, 0.005, 0.03, 0.2)] == ["none", "minor", "moderate", "severe"]


def test_raster_heuristic_is_low_confidence(tmp_path):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (100, 100), (200, 200, 200)); ImageDraw.Draw(img).rectangle([10, 10, 40, 40], fill=(220, 30, 30))
    p = tmp_path / "photo1.png"; img.save(p)
    assert analyze_raster(p.read_bytes())["damage_detected"]
    ev = image_agent(p, ".png", set())
    assert ev.confidence == 0.40 and "no trained vision model" in ev.claim.lower()


def test_image_evidence_ids_unique_for_same_view(tmp_path):
    p = tmp_path / "damage-left-side.svg"; p.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>', encoding="utf-8")
    used: set[str] = set()
    assert image_agent(p, ".svg", used).evidence_id != image_agent(p, ".svg", used).evidence_id
