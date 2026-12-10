# Architecture

```
claim.json / API upload
   │
   ▼  ingestion/validator.py   extension · size · MIME · magic bytes · corruption · path safety  ──► invalid_input
   │
   ▼  orchestrator.py          deterministic Python pipeline; each step timed and audited
   ├─ specialists/text_agents.py   form agent + document agent (TXT, PDF text layer, OCR fallback)  ──► ev-form-*, ev-pdf-*
   ├─ specialists/image_agent.py   damage heuristic for SVG / PNG / JPG                              ──► ev-image-*
   ├─ policy + history             policies.json (+ documented alias) and duplicate lookup           ──► ev-policy-*, ev-history-*
   ├─ consistency/auditor.py       4-state checks → official consistent / ambiguous / inconsistent
   ├─ fraud/aggregator.py          weighted rules, noisy-OR, explained indicators
   └─ contract/{parser,retriever,reasoner}.py   clause split, BM25 + TF-IDF, retrieved clauses      ──► ev-contract-c-*
   │
   ▼  EvidenceStore  (schemas/evidence_store.py = Pydantic mirror of contracts/evidence-store.schema.json,
   │                  also validated against the official JSON schema file before the arbiter runs)
   ▼  arbiter/arbiter.py       BLIND: reads only the EvidenceStore. No file, network or DB access.
   ▼  arbiter/citation_validator.py   L1 existence · L2 support · L3 sufficiency; failure → citation_invalid → human_review
   ▼  letter/drafter.py        template draft letter (never sent)
   ▼  audit/trail.py + storage/sqlite.py   hash-chained audit trail, decisions, reviews
```

## Components and responsibilities
| Component | Input | Output | Deterministic |
|---|---|---|---|
| Validator | file | validated file or error code | yes |
| Form / document agents | claim fields, text | evidence with source reference and confidence | yes (regex; OCR confidence comes from Tesseract) |
| Image agent | SVG/PNG/JPG | damage evidence | yes (heuristic, **not a trained model**) |
| Consistency auditor | facts from the store | checks + overall status | yes |
| Fraud aggregator | facts from the store | score, level, indicators | yes |
| Contract reasoner | claim facts, contract text | clause evidence | yes |
| Blind arbiter | EvidenceStore | decision, route, citations, trace | yes |
| Citation validator | store + decision | problems | yes |

No LLM is used anywhere in the pipeline. The `.env.example` LLM keys of the starter are unused; the system never depends on an external service.

## Why the arbiter is blind (and how that is enforced)
`arbiter.py`, `citation_validator.py`, `facts.py`, `lexicon.py` and the `schemas` package import no IO library. `tests/test_blind_arbiter_and_citations.py` checks this three ways: (1) static: no `os`, `io`, `pathlib`, `sqlite3`, sockets, HTTP libraries, and no internal import of ingestion, specialists, storage or config; (2) dynamic: `open`, `Path.read_text/read_bytes/exists` are patched to raise while the four official cases are arbitrated from a serialised EvidenceStore; (3) behavioural: editing one evidence in the store changes the decision, proving the store is the only input.

## EvidenceStore conventions
- Ids: `ev-<source>-<field>` (e.g. `ev-pdf-estimate-amount`, `ev-image-left-side-damage`, `ev-contract-c-01`).
- `source_type` is one of the official values: `form`, `image`, `pdf`, `audio`, `contract`. The starter treats `repair-estimate.txt` as a `pdf` document; so do we. Policy facts coming from `policies.json` are `contract` evidence.
- Optional additions (allowed by the official schema): `fraud.level`, `fraud.indicators`, `consistency.checks`.
- A value that cannot be extracted produces **no** evidence (never a guessed value) and an entry in `ev-form-attachments.extraction_failed`.

## Decision rules (order matters; configurable in `backend/app/decision_config.json`)
1. Incident date missing → human_review (`invalid_input`).
2. Policy unknown → human_review.
3. Incident outside policy period → not_covered (cites the coverage clause).
4. Mechanical failure → not_covered (cites the exclusion clause); theft/glass/unknown type → human_review (no clause available).
5. Policy lacks collision cover → not_covered.
6. Rejected or unreadable attachment → human_review.
7. Repair estimate or damage photo missing → human_review (evidence clause; never a fraud signal).
8. Inconsistent evidence or fraud score ≥ review threshold → route `fraud_review`, decision stays human_review.
9. Lowest extraction confidence < 0.70 → human_review (`low_quality`).
10. Any unverifiable check → human_review.
11. Otherwise covered, eligible amount = estimate − deductible.

Exclusion and validity are evaluated before evidence-completeness and consistency because they depend only on form and policy data; a missing photo cannot change an exclusion.

## Database
SQLite (stdlib): `claims`, `documents`, `evidence_stores`, `decisions`, `reviews`, `audit_events` (hash chain). Replaces the optional Supabase of the starter.
