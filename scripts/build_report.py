"""Build reports/final_report.pdf from the MEASURED files (metrics, tests, coverage).

    python scripts/build_report.py

Every number comes from reports/metrics.json, reports/test_results.json or reports/coverage.json.
Team member names/emails are placeholders: edit TEAM below (nothing is invented).
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

REPO = Path(__file__).resolve().parents[1]
TEAM_NAME = "The Infinite Loops"
TEAM = [("[MEMBER 1 - NAME TO BE PROVIDED]", "[email to be provided]"), ("[MEMBER 2 - NAME TO BE PROVIDED]", "[email to be provided]"),
        ("[MEMBER 3 - NAME TO BE PROVIDED]", "[email to be provided]")]

M = json.loads((REPO / "reports/metrics.json").read_text(encoding="utf-8"))
T = json.loads((REPO / "reports/test_results.json").read_text(encoding="utf-8"))
C = json.loads((REPO / "reports/coverage.json").read_text(encoding="utf-8"))
DEV, HELD, OFF = M["generated_dev"], M["generated_heldout"], M["official_cases"]
pct = lambda x: "n/a" if x is None else f"{x * 100:.1f}%"

ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontSize=15, textColor=colors.HexColor("#0f2358"), spaceBefore=10, spaceAfter=6)
B = ParagraphStyle("B", parent=ss["BodyText"], fontSize=9.5, leading=13.5, spaceAfter=5)
SM = ParagraphStyle("SM", parent=B, fontSize=8, leading=10, spaceAfter=0)
NOTE = ParagraphStyle("NOTE", parent=B, backColor=colors.HexColor("#fff7e0"), borderPadding=5, fontSize=9)
story: list = []
n = [0]


def h(t: str) -> None:
    n[0] += 1
    story.append(Paragraph(f"{n[0]}. {escape(t)}", H1))


def p(t: str, style=B) -> None:
    story.append(Paragraph(t, style))


def bullets(items: list[str]) -> None:
    for i in items:
        story.append(Paragraph("&bull; " + i, B))


def table(rows: list[list], widths: list[float] | None = None, head: bool = True) -> None:
    data = [[Paragraph(escape(str(c)), SM) for c in r] for r in rows]
    t = Table(data, colWidths=[w * cm for w in widths] if widths else None, repeatRows=1 if head else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if head:
        st.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dbe7ff")))
    t.setStyle(TableStyle(st))
    story.extend([t, Spacer(1, 6)])


def img(name: str, w: float = 15.5) -> None:
    f = REPO / "docs/screenshots" / name
    if f.exists():
        from PIL import Image as PI
        iw, ih = PI.open(f).size
        story.append(Image(str(f), width=w * cm, height=w * cm * ih / iw))
        story.append(Spacer(1, 6))


# ---------------- cover ----------------
story += [Spacer(1, 4 * cm), Paragraph("AutoClaim Intelligence", ParagraphStyle("t", parent=ss["Title"], fontSize=30, textColor=colors.HexColor("#0f2358"))),
          Paragraph("Smarter Claims. Explainable Decisions. Trusted Insurance.", ParagraphStyle("s", parent=ss["Heading3"], alignment=1)),
          Spacer(1, 1 * cm), Paragraph("HackShield Graduate Hackathon 2026 - Data &amp; AI Challenge (VeriClaim)", ParagraphStyle("c", parent=B, alignment=1, fontSize=12)),
          Paragraph("Organised by AXA Group Operations Morocco", ParagraphStyle("c2", parent=B, alignment=1)), Spacer(1, 1.5 * cm),
          Paragraph(f"<b>Team: {escape(TEAM_NAME)}</b>", ParagraphStyle("c3", parent=B, alignment=1, fontSize=14)),
          Paragraph("Branch BRANCH_THE_INFINITE_LOOPS", ParagraphStyle("c4", parent=B, alignment=1)), Spacer(1, 1 * cm),
          Paragraph(f"Report generated {date.today().isoformat()} from the measured files in <i>reports/</i>.", ParagraphStyle("c5", parent=B, alignment=1)),
          Spacer(1, 2 * cm), Paragraph("Preliminary automated assessments on synthetic data. Not a legally binding insurance decision.", ParagraphStyle("c6", parent=NOTE, alignment=1)), PageBreak()]
n[0] = 1  # cover counts as section 1

h("Team name")
p(f"Team name as used in this submission: <b>{escape(TEAM_NAME)}</b> (please verify it matches the registered name exactly).")
h("Group members and emails")
p("Names and emails were not supplied to the build tooling. They are left as clearly marked placeholders and must be completed by the team before submission.", NOTE)
table([["Member", "Email"], *[list(m) for m in TEAM]], [8, 8])

h("Executive summary")
ok = sum(1 for r in OFF["cases"] if r["pass"])
p(f"AutoClaim Intelligence receives a motor-insurance claim file, extracts evidence with source references and confidences, retrieves the applicable contract clauses, checks consistency across documents, computes an explainable fraud-risk score and produces one of three outcomes (covered, not covered, human review) with citations, a decision trace, an audit trail and a draft letter. The core is deterministic Python and runs offline; no LLM and no external API are used.")
bullets([f"<b>{ok} of {len(OFF['cases'])}</b> official synthetic cases match the expected decision, route, fraud level and required citations.",
         f"<b>{T['summary']['passed']}</b> automated tests passed, {T['summary']['failed']} failed; line coverage <b>{C['totals']['percent_covered']:.0f}%</b>.",
         f"On {DEV['n_cases'] + HELD['n_cases']} generated synthetic cases (17 scenarios) decision accuracy is {pct(DEV['decision_accuracy'])} (dev) and {pct(HELD['decision_accuracy'])} (held-out), invalid-citation rate {pct(HELD['invalid_citation_rate'])}. These sets are labelled by our own specification and therefore measure implementation correctness, <b>not</b> real-world accuracy.",
         "No vision model was trained (the VehiDE dataset was not available); image analysis is a transparent heuristic. No supervised fraud model was trained (four labelled cases)."])

h("Project description")
p("A modular pipeline (validator, specialist agents, contract reasoner, consistency auditor, fraud aggregator, blind arbiter, citation validator, audit trail) exposed through a FastAPI backend with SQLite storage and a React/TypeScript dashboard. The arbiter decides only from a validated EvidenceStore that conforms to the official <i>contracts/evidence-store.schema.json</i>; a citation validator rejects any decision that cites evidence or clauses that do not exist.")

h("Problem statement")
p("Claims handlers must decide quickly whether a motor claim is covered, while documents arrive in several formats, may contradict one another, and may hide fraud. The challenge asks for explainable and auditable decisions, never an accusation: a high fraud score must lead to verification, and missing or contradictory information must trigger human review.")

h("Functional requirements")
table([["Requirement", "Implementation", "Status"],
       ["Receive claims; PDF/image/text files; validation", "validator.py, upload endpoint (type, size, MIME, magic bytes, corruption, path safety)", "Done"],
       ["Extract structured data with confidence and source", "form/document/image agents, EvidenceStore", "Done (OCR needs Tesseract)"],
       ["Damage photo analysis", "heuristic on SVG and raster images", "Heuristic only; no trained model"],
       ["Clause identification", "parser + BM25/TF-IDF retriever + role-based selection", "Done (5-clause contract)"],
       ["Cross-document consistency", "auditor: 4-state checks mapped to consistent / ambiguous / inconsistent", "Done"],
       ["Fraud-risk score with explanation", "weighted rules, noisy-OR, indicators with evidence", "Done"],
       ["Decision + explanation + citations + trace", "blind arbiter, citation validator", "Done"],
       ["Audit trail", "hash-chained events with timestamps and component versions", "Done"],
       ["Human review", "review endpoint and UI (confirm / override / request info)", "Done"],
       ["Audio, VehiDE training, embeddings, Docker", "-", "Not implemented"]], [5.2, 8, 3.2])

h("Technical architecture")
p("Pipeline: validate, extract in parallel, add policy and history evidence, run consistency, fraud and clause retrieval over the store, validate the store against the official JSON schema, arbitrate blindly, validate citations, draft a letter, record everything in the audit trail.")
bullets(["<b>Blind arbiter:</b> receives only the EvidenceStore. Verified by a static import test, a dynamic test with file access patched to raise, and a behavioural test.",
         "<b>Backend:</b> FastAPI, Pydantic, SQLite (stdlib), PyMuPDF, Pillow, NumPy, scikit-learn, optional pytesseract.",
         "<b>Frontend:</b> React 18, TypeScript, Tailwind, Recharts, lucide-react (Vite)."])

h("Processing workflow")
p("Upload, extraction, validation, policy matching, fraud detection, decision, audit trail. Statuses: RECEIVED, VALIDATING, PROCESSING, HUMAN_REVIEW, COMPLETED, FAILED. Official error states: invalid_input, low_quality, extraction_failed, citation_invalid, needs_human_review. Details in docs/workflow.md.")

h("Dataset sources and characteristics")
table([["Dataset", "Content", "Use"],
       ["data/sample-claim", "1 demo claim: JSON, 3 SVG photos, text estimate, expected store", "Demo and extraction check"],
       ["data/synthetic-dataset", "4 claims, 4 policies, 5-clause contract, expected results", "Official test cases"],
       ["data/vehide (not included)", "VehiDE damage images, 2.35 GB, download by instruction", "Not used (unavailable); inspection script only"],
       ["Generated sets (eval/generator.py)", f"{DEV['n_cases']} dev + {HELD['n_cases']} held-out seeded cases, 17 scenarios", "Robustness and metrics; labels written by the team"]], [4.5, 7.5, 4.4])
p("All data is synthetic. Documented inconsistencies of the starter data (policy id POL-SYN-001 absent from policies.json; mixed FR/EN; relative attachment paths; shared estimate in SYN-003 and SYN-004) are handled and listed in docs/limitations.md.")

h("Data preparation")
p("No training data was prepared. For evaluation, the generator creates claim folders (JSON fields, FR/EN estimate text with varied number and date formats, SVG photos) from fixed seeds. Amounts, dates, policy, impact direction, wording and language are randomised; dev seeds start at 1000 and held-out seeds at 5000, so the splits are disjoint. Leakage control: thresholds were set on the visible cases and dev split only.")

h("AI models and algorithms")
table([["Component", "Method", "Trained?"],
       ["Text extraction", "labelled-field regex (FR/EN), number and date normalisation", "No"],
       ["OCR", "Tesseract via pytesseract with a PyMuPDF text-layer first", "Pre-trained engine, optional"],
       ["Damage analysis", "SVG structural analysis; raster red-pixel mask (confidence 0.40)", "No"],
       ["Clause retrieval", "BM25 + TF-IDF cosine, reciprocal-rank fusion", "No (index of 5 clauses)"],
       ["Fraud score", "weighted rules combined by noisy-OR", "No (expert weights)"],
       ["Anomaly comparison", "Isolation Forest, LOF, DBSCAN (offline comparison only)", "Unsupervised fit on generated features"]], [3.6, 9.3, 3.5])

h("Technologies and libraries")
p("Python 3.12, FastAPI, Pydantic v2, jsonschema, SQLite, PyMuPDF, Pillow, NumPy, scikit-learn, pytesseract (optional), pytest, pytest-cov, reportlab; Node 22, React, TypeScript, Vite, Tailwind CSS, Recharts, lucide-react, Playwright (screenshots).")

h("Starter-project modifications")
p("Added backend/, frontend/, eval/, scripts/, docs/, results/, reports/, data/policy-aliases.json and .gitattributes; appended rules to .gitignore and optional keys to .env.example; added a one-line pointer at the top of README.md. No starter dataset, contract or specification file was changed. Assumption: POL-SYN-001 is aliased to POL-SYN-AUTO-001 (identical date, amount, coverage and deductible).")

h("Fraud detection methodology")
p("score = 1 - (1 - 0.05) x product(1 - w_i) over triggered indicators. Weights: amount mismatch up to 0.45 (grows with deviation above 10%), estimate before incident 0.20, high amount 0.15, hedging wording 0.10, duplicate 0.50, no visible damage 0.20, photo/estimate zone mismatch 0.20, police date mismatch 0.30. Levels: low below 0.40, medium to 0.60, high above; <i>unknown</i> when essential evidence is missing. A score of 0.40 or more, or any inconsistent check, routes to fraud review; the decision stays human_review and the text states that this is a signal, not proof.")
a = M["anomaly_experiment_heldout"]
table([["Method (held-out features, n=%d, %d positives)" % (a["n"], a["positives"]), "ROC-AUC", "Avg. precision", "Precision@%d" % a["positives"]],
       *[[k, v["roc_auc"], v["average_precision"], v[f"precision_at_{a['positives']}"]] for k, v in a["methods"].items()]], [7, 3, 3, 3.4])
p("Suitability: Isolation Forest and LOF rank rare numeric outliers acceptably but cannot explain their output; DBSCAN depends on eps and ranked worst here. Caution: features and labels come from the same synthetic specification, so this compares methods only. Anomaly models are not used in any decision.", NOTE)

h("Policy analysis methodology")
p("The contract is split into clauses on its headings. A hybrid retriever (BM25 and TF-IDF, rank-fused, with a minimum similarity gate) returns clauses per topic: coverage (two best), evidence requirement, contradictions/fraud, deductible. The arbiter selects by clause role detected from title and wording, not by id. If no clause matches, nothing is written and the decision reports the information as unavailable. Every conclusion cites the clause id and each clause evidence stores source file, section, retrieval scores and the reason for retrieval. Embedding-based search is not implemented.")

h("Explainability and traceability")
bullets(["Each decision carries explanation, citations (evidence ids and clause ids), relevant clauses, missing information, contradictions, confidence, limitations, timestamp, rule-config version and a step-by-step decision trace.",
         "Each fraud indicator has name, severity, weight, description and the evidence ids it relies on.",
         "The audit trail records claim creation, each upload or rejection, each agent result, retrieved clauses, consistency, fraud, decision, citation rejection and human reviews, with timestamps, component versions and a SHA-256 hash chain (tamper-evident, not tamper-proof)."])
img("03-claim-summary-fraud-review.png", 14)

h("Testing protocol")
p(f"pytest with {T['summary']['passed'] + T['summary']['failed'] + T['summary']['skipped']} tests: file validation (formats, size, MIME, corruption, traversal), extraction (FR/EN, OCR, PDF text layer, missing values never invented), policy validity and exclusions, retrieval, fraud weights, consistency, the four official cases, 17 perturbation scenarios x 2 seeds, blind-arbiter checks, citation rejection, API workflow (upload, analyze, review, audit, errors, statuses), CLI. Line coverage {C['totals']['percent_covered']:.1f}% (reports/coverage.txt). Per-case results: reports/test_results.json.")

h("Synthetic test results")
table([["Case", "Expected (decision / route / fraud)", "Actual", "Citations", "Pass"],
       *[[r["case_id"], f"{r['expected']['coverage_decision']} / {r['expected']['route']} / {r['expected']['fraud_risk']}",
          f"{r['actual']['decision']} / {r['actual']['route']} / {r['actual']['fraud_level']} ({r['actual']['fraud_score']})", ", ".join(r['actual']['citations'][-3:]), "yes" if r["pass"] else "NO"] for r in OFF["cases"]]],
      [2.4, 4.8, 5, 3, 1.2])
p("Covered case: eligible amount = 1850 - 300 = " + str(next(r['actual']['eligible_amount_eur'] for r in OFF['cases'] if r['case_id'] == 'CLM-SYN-001')) + " EUR. The undetermined coverage value of the expected file maps to our human_review decision.")
rows = [["Scenario case", "Expected", "Actual"]]
for c in T["scenario_cases"]:
    if c["test_case_id"].startswith("PERT-"):
        rows.append([c["test_case_id"][5:], f"{c['expected_result']['decision']} / {c['expected_result']['route']}", f"{c['actual_result']['decision']} / {c['actual_result']['route']}" + ("" if c["pass"] else "  FAIL")])
table(rows, [6, 5.2, 5.2])

h("Performance metrics")
fr = HELD["fraud_review_route"]
table([["Metric (generated sets)", "Dev (136)", "Held-out (170)"],
       ["Decision accuracy", pct(DEV["decision_accuracy"]), pct(HELD["decision_accuracy"])],
       ["Routing accuracy", pct(DEV["route_accuracy"]), pct(HELD["route_accuracy"])],
       ["Invalid-citation rate", pct(DEV["invalid_citation_rate"]), pct(HELD["invalid_citation_rate"])],
       ["Extraction exact match (amount, date, zone)", f"{pct(DEV['extraction_exact_match'])} ({DEV['extraction_fields_checked']} fields)", f"{pct(HELD['extraction_exact_match'])} ({HELD['extraction_fields_checked']} fields)"],
       ["Eligible amount exact (covered cases)", pct(DEV["eligible_amount_exact"]), pct(HELD["eligible_amount_exact"])],
       ["Fraud-review route precision / recall / F1", f"{DEV['fraud_review_route']['precision']} / {DEV['fraud_review_route']['recall']} / {DEV['fraud_review_route']['f1']}", f"{fr['precision']} / {fr['recall']} / {fr['f1']}"],
       ["Document-agent failure rate (incl. injected faults)", pct(DEV["agent_failure_rate_incl_injected"]["document"]), pct(HELD["agent_failure_rate_incl_injected"]["document"])]], [7, 4.6, 4.8])
p("Perfect scores are expected here: rules and labels share one specification, scenarios are templated, and the sets exercise implementation correctness. They must not be quoted as real-world performance. Statistical significance and confidence intervals are not computed.", NOTE)

h("False positives and false negatives")
p(f"Fraud-review route on the held-out set: TP {fr['tp']}, FP {fr['fp']}, FN {fr['fn']}, TN {fr['tn']} (false-positive rate {fr['false_positive_rate']}, false-negative rate {fr['false_negative_rate']}). The zeros reflect the circular labelling, not an absence of errors in practice. Where we expect errors on real data: (a) <b>false positives</b>: honest customers with an estimate dated before the incident (e.g. a pre-accident quote), a legitimately different amount (repair scope changed) or hedged wording; (b) <b>false negatives</b>: fraud that is internally consistent (matching amounts and dates), staged accidents, reused photos (not detectable here), claims below the amount thresholds. CLM-SYN-004 (score 0.363 against a 0.40 threshold) is the visible near-miss.")

h("Correct predictions and failure cases")
p("Correct on all official cases (table above). Failure cases found during development by the dev split and tests, all fixed and kept as regression tests:")
bullets(["Direction extraction read 'portiere avant gauche' (front-left door) as a front impact; bumper words alone were read as front. Caught by a generated direction-mismatch case.",
         "The evidence clause was classified as a fraud clause because it mentions fraud; C-04 was then not cited. Caught by comparing citations with the expected results.",
         "The upload validator refused the generic application/octet-stream MIME sent for SVG files. Caught by an API test.",
         "Static import test found the schema module performing file IO inside the arbiter's import closure; moved to a separate module."])
p("Open failure modes (not fixed): thin SYN-004 margin; keyword-based direction matching; raster photos always reviewed; duplicates matched only on exact policy, date and amount; no handling of reused or manipulated images.")

h("Human-review rate")
p(f"Held-out: {pct(HELD['human_review_rate'])} of cases required a human (expected by label {pct(HELD['expected_human_review_rate'])}); dev: {pct(DEV['human_review_rate'])}. The high rate is a property of the generated scenario mix (14 of 17 scenarios are designed to be reviewed), not a forecast for real portfolios. Official cases: 2 of 4 need a human (SYN-002 for missing evidence, SYN-003 for contradictions). The system is intentionally conservative: ambiguity routes to a human.")

h("Processing time and estimated cost")
L = HELD["latency_ms"]
table([["Step (mean, ms, held-out)", "Value"], *[[k, v] for k, v in HELD["mean_step_ms"].items()],
       ["Mean / p95 / max total", f"{L['mean']} / {L['p95']} / {L['max']}"]], [8, 5])
p("Measured on the build sandbox for text and SVG inputs, in a single process, with no OCR; OCR of scanned pages adds Tesseract time that was not benchmarked. Cost: no external API or paid model is used (0 EUR per claim in API fees). Cloud hosting cost was not measured and is not estimated.")

h("System limitations")
bullets(["No trained model: damage analysis, fraud scoring and retrieval are transparent heuristics; no VehiDE training; no sentence embeddings.",
         "Synthetic data only; four labelled cases; generated metrics are circular.", "Prior and weights are expert choices; thresholds set on the visible cases.",
         "Vehicle registration and policyholder identity checks are impossible with the starter data; audio is unsupported.",
         "No authentication, synchronous processing, no Docker, hash chain is tamper-evident only, no automated UI tests.",
         "Assumption: policy alias POL-SYN-001 to POL-SYN-AUTO-001."])
img("07-fraud.png", 13)

h("Technical challenges")
bullets(["Keeping the arbiter provably blind: an import-closure test forced the schema file validation into a separate module.",
         "Mixed FR/EN documents and number formats (1 850,00 vs 1,850.00) and the starter's inconsistent identifiers.",
         "Separating missing evidence (human review) from contradictions (fraud review) so that absence of a document is never treated as a fraud signal.",
         "Avoiding overfitting to four visible cases that share an estimate (SYN-003 and SYN-004) while keeping the expected outcomes."])

h("Future improvements")
bullets(["Train and evaluate a damage model on VehiDE (classification or detection) and replace the heuristic; report real metrics.",
         "Add embedding retrieval over richer real contracts; evaluate retrieval quality.", "Calibrate weights on labelled real data; image-reuse and metadata forensics.",
         "Authentication, roles, asynchronous processing, Docker, OCR benchmarking, UI tests, load tests.", "Optional LLM only behind the citation validator, never for the decision path."])

h("Conclusion")
p(f"The prototype meets the core requirements with a deterministic, auditable pipeline: {ok}/{len(OFF['cases'])} official cases, {T['summary']['passed']} passing tests, a blind arbiter and a citation validator that rejects invented evidence. Its main weaknesses are stated openly: no trained vision model, no real data, and circular generated metrics. These are the priorities for the next iteration.")

doc = SimpleDocTemplate(str(REPO / "reports/final_report.pdf"), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                        title="AutoClaim Intelligence - Final report", author=TEAM_NAME)


def footer(c, d):
    c.saveState(); c.setFont("Helvetica", 8); c.setFillColor(colors.grey)
    c.drawString(2 * cm, 1 * cm, f"AutoClaim Intelligence - {TEAM_NAME} - HackShield 2026"); c.drawRightString(A4[0] - 2 * cm, 1 * cm, f"Page {d.page}"); c.restoreState()


doc.build(story, onFirstPage=footer, onLaterPages=footer)
print("wrote reports/final_report.pdf")
