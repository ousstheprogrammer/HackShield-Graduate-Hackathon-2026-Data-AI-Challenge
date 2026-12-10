# AutoClaim Intelligence — Team *The Infinite Loops*
**Smarter Claims. Explainable Decisions. Trusted Insurance.**
Solution to the HackShield 2026 *VeriClaim* challenge (AXA Group Operations Morocco). The original challenge statement remains in `README.md`, `BRIEF.md`, `ARCHITECTURE.md`.

> Preliminary automated assessments on **synthetic data**. Not a binding insurance decision. A fraud-risk score is a signal that triggers human verification, never proof of fraud.

## What it does
Receives a motor-claim file (form fields + estimate + photos), extracts evidence with source references and confidences, retrieves the relevant contract clauses, checks cross-document consistency, computes an explainable fraud-risk score, and returns `covered`, `not_covered` or `human_review` with citations, a decision trace, an audit trail and a draft letter. A **blind arbiter** decides from the validated EvidenceStore only; a **citation validator** rejects any decision citing evidence or clauses that do not exist.

Core pipeline: deterministic Python (no LLM, no external API, works offline). See `docs/architecture.md`.

## Measured results (from `reports/`, reproducible with the commands below)
| Check | Result |
|---|---|
| 4 official synthetic cases (decision, route, fraud level, required citations) | 4 / 4 match `expected-results.json` |
| Automated tests | 171 passed, 0 failed; line coverage 92 % (`reports/coverage.txt`) |
| Generated dev split (136 cases, 17 scenarios) / held-out split (170 cases) | decision and route accuracy 100 % / 100 % |
| Invalid-citation rate (306 generated cases) | 0 % |
| Mean / p95 latency per claim (held-out) | 8.7 ms / 10.4 ms |

**Read these honestly:** the generated sets are labelled by our own specification (circular), so they show correct implementation, not real-world accuracy. No vision model was trained (VehiDE unavailable); image analysis is a transparent heuristic. See `docs/methodology.md` and `docs/limitations.md`.

## Prerequisites
Python 3.11 or 3.12, Node.js 18+ (frontend only). Optional: the Tesseract program, only for scanned documents (the starter's sample files need no OCR). Windows installer: <https://github.com/UB-Mannheim/tesseract/wiki> (add it to PATH).

## Install
```powershell
# from the repository root (Windows PowerShell)
python -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope Process RemoteSigned
pip install -r backend/requirements-dev.txt
cd frontend; npm install; cd ..
```
Linux/macOS: `python3 -m venv .venv && source .venv/bin/activate`, same `pip`/`npm` commands.

## Configuration
Copy `.env.example` to `.env` only if you want to change defaults. All keys are optional and prefixed `VERICLAIM_` (`DB_PATH`, `UPLOAD_DIR`, `MAX_UPLOAD_MB`, `LOG_LEVEL`). No secret is required or committed. Decision weights/thresholds: `backend/app/decision_config.json`.

## Run
```powershell
# 1. Backend (API + Swagger at http://127.0.0.1:8000/docs)
cd backend
python -m uvicorn app.main:app --reload --port 8000

# 2. Frontend (new terminal) -> http://localhost:5173
cd frontend
npm run dev
```
Open the dashboard and press **Load the 4 synthetic demo claims**.

No UI? Use the command line (from `backend/`):
```powershell
python -m app.cli sample      # starter demo claim
python -m app.cli dataset     # the 4 synthetic cases
```

## Example claim submission (API)
```powershell
$c = Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/claims -ContentType application/json -Body '{"policy_id":"POL-SYN-AUTO-001","incident_date":"2026-11-17","incident_type":"collision","description":"Lateral impact while parking.","estimated_amount_eur":1850}'
curl.exe -F "file=@data/sample-claim/repair-estimate.txt" http://127.0.0.1:8000/api/claims/$($c.claim_id)/documents
curl.exe -F "file=@data/sample-claim/damage-left-side.svg" http://127.0.0.1:8000/api/claims/$($c.claim_id)/documents
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/claims/$($c.claim_id)/analyze | ConvertTo-Json -Depth 6
```
Full request/response examples: `docs/demo-guide.md`.

## API
`POST /api/claims` · `GET /api/claims` · `GET /api/claims/{id}` · `POST /api/claims/{id}/documents` · `GET /api/claims/{id}/documents/{name}` · `POST /api/claims/{id}/analyze` · `GET /api/claims/{id}/results|evidence|fraud-analysis|decision|audit` · `POST /api/claims/{id}/review` · `GET /api/stats` · `POST /api/demo/load` · `GET /health`. Interactive docs: `/docs`.

## Tests and evaluation
```powershell
cd backend
python -m pytest -q                                   # writes reports/test_results.json
python -m pytest -q --cov=app --cov-report=term-missing   # coverage
cd ..
python -m eval.run_eval                               # writes reports/metrics.json and results/*.json
python scripts/build_report.py                        # regenerates reports/final_report.pdf from the measured files
```

## Datasets
Synthetic starter data only (`data/`). VehiDE is **not** included and not used for training; to inspect a local copy: `python scripts/vehide_inspect.py data/vehide` (follow `data/vehide/README.md`; its files are git-ignored).

## Repository map
```
backend/app/   schemas · ingestion · specialists · contract · fraud · consistency · arbiter · letter · audit · storage · orchestrator.py · main.py · cli.py
backend/tests/ 171 tests (validator, extraction, policy, fraud, official cases, perturbations, blind arbiter, API)
eval/          seeded scenario generator + metrics runner
frontend/      React + TypeScript + Tailwind + Recharts
results/       example-decision.json, decisions for the 4 cases
reports/       test_results.json, metrics.json, coverage.*, final_report.pdf
docs/          architecture, workflow, methodology, limitations, demo guide, defence Q&A, screenshots
data/policy-aliases.json   documented assumption (see docs/limitations.md)
```

## Troubleshooting
| Symptom | Fix |
|---|---|
| `externally-managed-environment` | activate the virtual environment first |
| `ModuleNotFoundError: app` | run backend commands from `backend/` |
| UI says backend unreachable | start uvicorn on port 8000; the Vite dev server proxies `/api` |
| Scanned PDF/PNG → `extraction_failed` | install Tesseract and add it to PATH (the claim safely goes to human review meanwhile) |
| Git shows ~24 modified starter files | line-ending noise only (`git diff --ignore-space-at-eol` is empty); `.gitattributes` is provided; stage specific paths |
| Port already in use | `--port 8001` and edit `frontend/vite.config.ts` proxy |

## Starter-project modifications
Added: `backend/`, `frontend/`, `eval/`, `scripts/`, `docs/`, `results/`, `reports/`, `data/policy-aliases.json`, `.gitattributes`; appended ignore rules to `.gitignore` and optional keys to `.env.example`. No starter data, contract or specification file was edited; `README.md` only received a one-line pointer to this file.
