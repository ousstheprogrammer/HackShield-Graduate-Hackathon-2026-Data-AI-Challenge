# IMPLEMENTATION_PLAN — AutoClaim Intelligence (VeriClaim challenge)

Team: **The Infinite Loops** · Branch: `BRANCH_THE_INFINITE_LOOPS` · Written from the actual repository contents (ZIP uploaded 2026-12-09).

> The official challenge is **VeriClaim**. "AutoClaim Intelligence" is our product name; every grading artefact (schema, citations, routing) follows the VeriClaim contracts.

---

## 1. Existing architecture (what the starter really contains)

There is **no source code** in the starter. It is a specification kit:

| Path | Role |
| --- | --- |
| `BRIEF.md`, `README.md`, `ARCHITECTURE.md` | Subject, three ambition levels (base / intermediate / advanced), reference pipeline |
| `EVALUATION.md`, `EVALUATOR_GUIDE.md`, `RESULTS_EXPECTATIONS.md`, `SUBMISSION.md` | Grading grid (100 pts), per-criterion anchors, expected outputs and metrics, hand-in checklist |
| `contracts/evidence-store.schema.json` | **The only formal interface**: `claim_id`, `domain`, `evidences[]`, `fraud{score,signals}`, `consistency{status,issues}` |
| `data/sample-claim/` | Demo claim `CLM-DEMO-001`: `claim.json`, 3 SVG photos, `repair-estimate.txt`, `expected-evidence-store.json` |
| `data/synthetic-dataset/` | 4 claims, 4 policies, 5-clause contract (C-01..C-05), `expected-results.json` |
| `data/vehide/README.md` | Download instructions only (≈2.35 GB, not in repo) |
| `.env.example` | Optional LLM / Supabase / Langfuse keys (all optional) |
| `Sinistres_Fraude_VeriClaim_Fiche_Projet_Hackathon.docx` | French framing document, suggested stack and models |

Architecture mandated by `ARCHITECTURE.md`: deterministic orchestrator → specialist agents (image / PDF / form) → **EvidenceStore** → contract reasoner + fraud aggregator → consistency auditor → **blind arbiter** → decision or human review → letter.

## 2. Hard requirements found in the repo (and not in our master prompt)

1. **Blind arbiter.** The arbiter may read only a validated EvidenceStore, never raw files. Must be testable by running it with raw files unavailable.
2. **Citation validation.** Every cited `evidence_id` must exist in the EvidenceStore; every cited clause (`C-0x`) must exist in the contract. Invalid output is **rejected and observable** (`citation_invalid`). Target: 0 % invalid citations.
3. **Official error states:** `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review`.
4. **Required test cases and expectations** (evaluator will run these four):

| Case | Decision | Route | Fraud risk | Must cite |
| --- | --- | --- | --- | --- |
| CLM-SYN-001 | covered (eligible = 1850 − 300 = 1550 €) | automatic | low | C-01, C-05 |
| CLM-SYN-002 | undetermined → human review | human_review | unknown | C-03 |
| CLM-SYN-003 | undetermined, contradictions flagged, no accusation | fraud_review | high | C-01, C-04 |
| CLM-SYN-004 | not_covered | automatic | low | C-02 |

5. **Perturbation test** (evaluator deletes a file, changes a date, or supplies an unreadable file): system must explain the failure and keep a usable state.
6. **Output example** `results/example-decision.json` with: `claim_id, decision, route, fraud_score, fraud_signals, eligible_amount_eur, citations, confidence, needs_human_review, explanation`.
7. **Metrics required:** decision accuracy, routing precision, human-review rate, invalid-citation rate, fraud P/R/F1 + confusion matrix *if labels exist*, extraction exact-match, mean and p95 latency, per-agent failure rate, estimated cost per claim.
8. **Red flags that cost points:** claiming a high score proves fraud; uncited decisions; tuning and testing on the same cases without discussion; arbiter receiving raw files; secrets or personal data in the repo.

## 3. Conflicts between the master prompt and the official contracts (resolution)

| Topic | Master prompt | Official repo | **We implement** |
| --- | --- | --- | --- |
| Fraud score | 0–100 | `0..1` in schema | Store `0..1`; UI may show ×100 |
| Consistency status | CONSISTENT / INCONSISTENT / MISSING / UNVERIFIABLE | `consistent / ambiguous / inconsistent` | 4-state per check internally; aggregated to the official 3 states (any inconsistent → inconsistent; any missing/unverifiable → ambiguous) |
| Decisions | COVERED / NOT_COVERED / HUMAN_REVIEW | `covered`, `not_covered`, routes `automatic / human_review / fraud_review` | Lowercase in JSON, uppercase in UI; `fraud_review` is a route, not a decision |
| Input formats | PDF/JPG/PNG | Sample claim uses **SVG** and a `.txt` acting as PDF | Also accept SVG and TXT |
| Evidence IDs | not specified | `^ev-[a-z0-9-]+$` | `ev-<source>-<field>` |
| Languages | English | Repo mixes French (sample claim, estimate) and English (synthetic dataset) | Bilingual FR/EN extraction patterns |
| Audio | optional | optional | Out of scope; documented |

## 4. Data inconsistencies discovered in the starter (to handle, not hide)

- `claims.json` uses policy ids `POL-SYN-AUTO-00x`; `sample-claim/claim.json` uses `POL-SYN-001`, which does **not exist** in `policies.json`. Coverage strings differ too (`dommages collision` vs `collision_damage`). → normalisation table + `policy_not_found` handling.
- Claim attachments use relative paths such as `../sample-claim/...`. → resolve inside a whitelisted data root, never outside it (path-traversal protection).
- CLM-SYN-002 attaches only the front-bumper photo, which shows **no damage**, yet the claim reports a 4200 € front impact. Expected route is *human review for missing evidence*, **not** fraud. → missing repair estimate must dominate; the "no visible damage" finding is recorded as a signal, not an accusation.
- CLM-SYN-003 and CLM-SYN-004 both reuse `repair-estimate.txt` (1850 €, dated 2026-11-18). For SYN-003 (declared 9800 €, incident 2026-11-25) this yields an amount mismatch and an estimate dated *before* the incident: the intended contradictions. For **SYN-004** (declared 3100 €, incident 2026-11-28) the same mismatch exists, yet the expected fraud risk is **low**. → See Risk R1.
- `.gitignore` excludes `data/raw/` only; VehiDE images under `data/vehide/` are not ignored. → add ignore rules before downloading anything.
- `git status` reports 24 modified files, but `git diff --ignore-space-at-eol` is empty: **line-ending noise only** (CRLF). Do not `git add .` blindly; set `core.autocrlf` or add `.gitattributes`.

## 5. Proposed architecture

```
Incoming claim (claim.json | claims.json entry | API upload)
   │
   ▼
[Validator] ext / size / MIME / corruption / path safety ──► invalid_input
   │
[Classifier] doc type by deterministic rules (form / estimate / photo / contract)
   │
[Orchestrator = plain Python state machine, retries, per-agent error states]
   ├── Form agent      → ev-form-*
   ├── Document agent  → ev-pdf-*   (TXT, PDF text layer via PyMuPDF, OCR fallback via Tesseract)
   └── Image agent     → ev-image-* (SVG/PNG/JPG: pixel-level damage-region detection, zone mapping)
   │                       all write into
   ▼
[EvidenceStore]  Pydantic model ≡ contracts/evidence-store.schema.json, + validator
   │
   ├── Contract reasoner: clause segmentation → BM25 + TF-IDF (optional embeddings) → clause evidence ev-contract-c-0x
   ├── Fraud aggregator: transparent weighted rules (+ optional anomaly model, see §7)
   └── Consistency auditor: form↔estimate↔photo↔policy checks, 4-state
   │
   ▼
[Blind arbiter]  input = validated EvidenceStore ONLY  →  decision, route, citations, eligible amount
   │
[Citation validator] reject → citation_invalid → human_review
   │
[Letter drafter] template-based draft (LLM optional, never required)
   │
[Audit trail] every step: timestamp, component, version, inputs hash, outputs
```

**Deterministic vs probabilistic:** the whole core path is deterministic (rules, BM25, regex, pixel analysis). An LLM is an *optional* enhancer behind an interface, with the system fully working when it is absent. Anything probabilistic that we add is reported separately.

### Planned layout (added next to the starter files; starter files untouched)

```
backend/app/{config.py, main.py, orchestrator.py}
backend/app/schemas/        evidence_store.py, claim.py, decision.py
backend/app/ingestion/      validator.py, loader.py, classifier.py
backend/app/specialists/    form_agent.py, document_agent.py, image_agent.py
backend/app/contract/       parser.py, retriever.py, reasoner.py
backend/app/fraud/          rules.py, anomaly.py, aggregator.py
backend/app/consistency/    auditor.py
backend/app/arbiter/        arbiter.py, citation_validator.py
backend/app/letter/         drafter.py
backend/app/audit/          trail.py
backend/app/storage/        sqlite.py
backend/app/api/            routes
backend/tests/
eval/                       perturbation generator, metrics runner
frontend/                   React + TS + Tailwind + Recharts
results/example-decision.json
reports/                    test_results.json, metrics.json, final_report.pdf
docs/
```

## 6. Decision logic (configurable, evaluated in this order)

1. Validation fails → `human_review`, state `invalid_input`.
2. Policy unknown / expired on incident date → `not_covered` only if the contract evidence supports it, else `human_review`.
3. Incident type excluded by a retrieved clause (C-02) → `not_covered`, automatic.
4. Essential evidence missing (C-03) → `human_review`, never fraud.
5. Material contradictions or fraud score ≥ review threshold (C-04) → route `fraud_review`, decision stays undetermined; wording: "signal, not proof".
6. Covered + consistent + low fraud + sufficient confidence (C-01) → `covered`, eligible amount = estimate − deductible (C-05).
7. Anything else → `human_review`.

Thresholds and weights live in one YAML file, versioned, and are echoed in every decision trace.

## 7. Honest scoping of the ML parts

| Part | Reality in this repo | Plan |
| --- | --- | --- |
| Fraud supervised model | Only 4 labelled cases | **No supervised model on these.** Rules are the primary scorer. |
| Isolation Forest / LOF / DBSCAN | Meaningless on 4 rows | Optional experiment on the public CC0 Kaggle fraud set (`shivamb/vehicle-claim-fraud-detection`) **run on the user's machine**; reported only if run. Otherwise "not evaluated". |
| Vehicle damage CV | VehiDE (2.35 GB) not in repo; sandbox has no Kaggle access | Ship a transparent pixel-level detector for the synthetic SVG fixtures, labelled as *fixture heuristic, not a trained model*. Provide a VehiDE training script (Colab-ready) that the user runs; no metrics claimed until it is run. |
| Embeddings | Contract has 5 clauses | BM25 + TF-IDF by default; Sentence-Transformers optional. Retrieval quality on 5 clauses is not a meaningful benchmark and will be reported as such. |
| OCR | Sample files need none (TXT, SVG) | Tesseract/PyMuPDF path implemented and tested on generated scanned samples; degrades gracefully if Tesseract is missing (common on Windows). |

## 8. Testing & evaluation strategy

- Pytest: the 4 official cases against `expected-results.json`; perturbations (delete a file, shift a date, corrupt a file); API; audit trail; citation validator rejecting invented ids; blind-arbiter test (raw files absent / arbiter module has no file-IO imports).
- **Held-out evaluation:** a seeded generator creates perturbed variants from the four cases and the demo claim. Split into dev / held-out; thresholds are tuned on dev only. Labels come from the perturbation type, and this circularity (rules written by us, labels written by us) is stated in the report. Generated-set metrics are never presented as real-world performance.
- Metrics from `RESULTS_EXPECTATIONS.md`, measured by script and written to `reports/metrics.json`; the PDF report reads that file instead of re-typing numbers.

## 9. Risks and limitations

- **R1 — Tuning to four visible cases.** SYN-003 and SYN-004 share an inconsistent estimate yet need opposite fraud ratings. We will not hard-code case ids. Principled differences: SYN-004 is excluded by C-02 before collision-consistency checks apply, and signal weight scales with the relative deviation (≈ +68 % vs ≈ +430 %). Whether the score really lands "low" for SYN-004 is an experimental result we will report, not assume.
- R2 — Tiny corpus: all accuracy numbers on 4–N synthetic cases show *pipeline correctness*, not generalisation.
- R3 — No trained vision model unless the user runs the VehiDE script.
- R4 — Windows setup friction (Tesseract, optional model downloads); core path must run with `pip install` only.
- R5 — Scope: audio, Supabase, Langfuse out of scope. Replaced by SQLite and a local audit table; documented.
- R6 — Preliminary automated assessment only, not a legally binding insurance decision.

## 10. Roadmap

| Phase | Deliverable | Done when |
| --- | --- | --- |
| 1 | This analysis | ✔ |
| 2 | Backend skeleton, Pydantic EvidenceStore mirroring the JSON schema, SQLite, config, `.gitignore` fixes | schema round-trips `expected-evidence-store.json`; `/health` and `/docs` work |
| 3 | Validator, loader, form / document / image agents, OCR fallback | sample claim → EvidenceStore with ids matching the expected file |
| 4 | Contract parser, retriever, reasoner | each of C-01..C-05 retrieved for the right queries, with citations |
| 5 | Fraud rules + scoring config (anomaly experiment optional) | signals explained; scores recorded for all 4 cases |
| 6 | Consistency auditor | 4-state checks with evidence ids |
| 7 | Blind arbiter, citation validator, letter, audit trail, orchestrator | 4 official cases pass; invalid citation is rejected |
| 8 | Frontend | dashboard, submission, claim detail with evidence/fraud/clauses/audit, review portal |
| 9 | Integration tests + perturbations | `reports/test_results.json` generated |
| 10 | Evaluation harness | `reports/metrics.json` generated by script |
| 11 | README, docs, PDF report | report numbers read from metrics file |
| 12 | Compliance audit against `SUBMISSION.md` and `EVALUATOR_GUIDE.md` | every checkbox mapped to a file |

## 11. Open items needing the team

- Team member names and emails for the PDF (placeholders until provided).
- Python version on the team machine (target 3.11–3.12).
- How organizers want the submission delivered: `COLLABORATION.md` refers to `BendaoudHamza/Hackathon_src` with a `team-xx` branch, while the clone came from the `HackShield-…` repo and the working branch is `BRANCH_THE_INFINITE_LOOPS`. Confirm the target.

---

## 12. Status at submission (written after implementation)

| Phase | Status | Where |
|---|---|---|
| 1 Inspection and architecture | Done | this file |
| 2 Backend foundation, EvidenceStore, SQLite, audit chain | Done | `backend/app/{schemas,storage,audit,main.py}` |
| 3 Ingestion, extraction, OCR fallback | Done (OCR needs Tesseract) | `ingestion/`, `specialists/` |
| 4 Policy intelligence | Done (BM25 + TF-IDF; **no embeddings**) | `contract/` |
| 5 Fraud detection | Done (rules + noisy-OR); anomaly models compared offline only | `fraud/`, `eval/run_eval.py` |
| 6 Cross-document consistency | Done | `consistency/` |
| 7 Blind arbiter, citation validator, letter, orchestrator | Done | `arbiter/`, `letter/`, `orchestrator.py` |
| 8 Frontend | Done; exercised with a headless browser, no automated UI tests | `frontend/`, `docs/screenshots/` |
| 9 Integration tests | 171 tests, 92 % line coverage | `backend/tests/`, `reports/test_results.json` |
| 10 Evaluation | Done on official + generated sets (circular labels, see methodology) | `eval/`, `reports/metrics.json` |
| 11 Report and docs | Done; **team names and emails are placeholders** | `reports/final_report.pdf`, `docs/`, `README_AUTOCLAIM.md` |
| 12 Compliance audit | See checklist below | |

### Deviations from the plan
- No vision model was trained (VehiDE not available); a transparent heuristic is used and labelled as such.
- No supervised fraud model and no embedding retrieval (not meaningful on 4 labelled cases and a 5-clause contract).
- Docker was not provided.
- Thresholds were set on the visible cases and the dev split; CLM-SYN-004 passes with a thin margin (0.363 vs 0.40). See `docs/methodology.md`.

### SUBMISSION.md checklist
- Code and instructions: `README_AUTOCLAIM.md`, `backend/`, `frontend/`.
- Demo of the 4 official cases and the demo claim: `python -m app.cli dataset`, UI, `docs/demo-guide.md`.
- EvidenceStore conforming to the official schema: validated against `contracts/evidence-store.schema.json` on every run.
- Example decision file: `results/example-decision.json`.
- Metrics, error analysis, latency, cost: `reports/metrics.json`, `reports/final_report.pdf`.
- Defence answers: `docs/defense-qa.md`.
- No secrets or personal data: none present (`.env.example` only contains optional placeholders).
