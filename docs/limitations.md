# Limitations and assumptions

## What this prototype is not
- It is **not** a trained AI model for vision, fraud or retrieval. It is a deterministic, explainable rules pipeline. Every claim of "AI" in the report is limited to: OCR (Tesseract, when installed), TF-IDF/BM25 retrieval and optional anomaly-detection comparison.
- Output is a **preliminary automated assessment** on synthetic data, never a legally binding insurance decision.

## Data
- Only 4 labelled synthetic cases plus 1 demo claim were provided. No real claims, no real fraud labels.
- VehiDE (2.35 GB) was not available; no vision model was trained or evaluated.
- Generated evaluation sets reuse our own rules for labelling (circular, see methodology).
- No vehicle registration, policyholder identity or repeated-registration data exists in the starter files, so those checks from the master prompt are not implemented.
- Audio evidence (declared optional by the challenge) is not supported.

## Assumptions made (documented, easy to remove)
- `POL-SYN-001` (demo claim) is aliased to `POL-SYN-AUTO-001` in `data/policy-aliases.json`: the starter's demo claim references a policy absent from `policies.json`, with identical date, amount, coverage and deductible. Without the alias the claim goes to human review ("policy not found").
- `repair-estimate.txt` is treated as a `pdf` source, as in the starter's expected store.
- Prior 0.05 and the indicator weights are expert choices, not fitted.
- The incident type is inferred from keywords (FR/EN) when not declared, with reduced confidence (0.75) and a limitation note.

## Known weaknesses
- CLM-SYN-004 scores 0.363 against a 0.40 threshold; the margin is thin.
- Direction matching is keyword-based; paraphrases without those words yield `unverifiable`, which routes to human review (conservative).
- Raster photos always route to human review (heuristic confidence 0.40).
- The duplicate detector matches exact policy + date + amount only, and only against claims stored in the same database.
- OCR needs the Tesseract program; without it scanned documents fail with `extraction_failed` and go to human review. The sample files need no OCR.
- The audit hash chain is tamper-*evident*, not tamper-proof (someone with database write access can rebuild it). No authentication or role separation exists on the API; it must not be exposed publicly.
- Analysis is synchronous. Docker was not provided.
- The frontend was exercised end to end with a headless browser on desktop and phone widths (screenshots in `docs/screenshots/`), but has no automated UI tests.

## Not measured
Real-world accuracy, false-positive rate on real claims, cost on cloud infrastructure, behaviour under load, accessibility audit.
