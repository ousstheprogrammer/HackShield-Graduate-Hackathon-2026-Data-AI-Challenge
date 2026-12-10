# Demo guide

All requests and responses below were captured from a real run of this code (claim equivalent to the synthetic case CLM-SYN-003). IDs and timestamps differ on each run. The same flow is available in the web UI (screenshots in `docs/screenshots/`).

Start the API: `cd backend && python -m uvicorn app.main:app --port 8000`, then open <http://127.0.0.1:8000/docs> (Swagger).

## 1. Create a claim
`POST /api/claims`
```json
{
  "policy_id": "POL-SYN-AUTO-003",
  "incident_date": "2026-11-25",
  "incident_type": "collision",
  "description": "Major damage reported after an alleged overnight incident.",
  "estimated_amount_eur": 9800
}
```
Response `201`:
```json
{
  "claim_id": "CLM-20261210-46F3F6",
  "status": "RECEIVED",
  "metadata": {
    "policy_id": "POL-SYN-AUTO-003",
    "incident_date": "2026-11-25",
    "incident_type": "collision",
    "description": "Major damage reported after an alleged overnight incident.",
    "estimated_amount_eur": 9800.0,
    "reported_by": "policyholder"
  },
  "created_at": "2026-12-10T00:19:16+00:00",
  "updated_at": "2026-12-10T00:19:16+00:00"
}
```

## 2. Upload documents (validated server-side)
`POST /api/claims/{claim_id}/documents` (multipart `file=`) for `repair-estimate.txt` and `damage-left-side.svg` returns `201` with filename, kind, SHA-256 and size.

An invalid file (`notes.exe`) is refused with `422` and an official error state, and is not kept:
```json
{
  "detail": {
    "code": "unsupported_extension",
    "reason": "extension .exe not allowed",
    "error_state": "invalid_input"
  }
}
```

## 3. Analyze
`POST /api/claims/{claim_id}/analyze` → `200`. Excerpt of `decision`:
```json
{
  "claim_id": "CLM-20261210-46F3F6",
  "decision": "human_review",
  "route": "fraud_review",
  "fraud_score": 0.68,
  "fraud_level": "high",
  "citations": [
    "ev-form-amount",
    "ev-form-description",
    "ev-form-incident-date",
    "ev-pdf-estimate-amount",
    "ev-pdf-estimate-date",
    "C-01",
    "C-04"
  ],
  "confidence": 0.99,
  "needs_human_review": true,
  "explanation": "Routed to fraud review: the file contains contradictions or risk indicators (fraud-risk score 0.68, level high). These are signals that require verification, not proof of fraud, and no accusation is made. See clause C-04.",
  "error_state": "needs_human_review",
  "missing_information": []
}
```

## 4. Fraud analysis (indicators, not proof)
`GET /api/claims/{claim_id}/fraud-analysis`
```json
{
  "fraud_risk_score": 0.68,
  "risk_level": "high",
  "indicators": [
    {
      "name": "amount_mismatch",
      "weight": 0.45,
      "severity": "HIGH",
      "description": "Declared 9800 EUR differs from the estimate 1850 EUR by 430%.",
      "evidence": [
        "ev-form-amount",
        "ev-pdf-estimate-amount"
      ]
    },
    {
      "name": "estimate_before_incident",
      "weight": 0.2,
      "severity": "MEDIUM",
      "description": "The repair estimate (2026-11-18) predates the declared incident (2026-11-25).",
      "evidence": [
        "ev-pdf-estimate-date",
        "ev-form-incident-date"
      ]
    },
    {
      "name": "high_amount",
      "weight": 0.15,
      "severity": "MEDIUM",
      "description": "Declared amount 9800 EUR is above the review level of 5000 EUR.",
      "evidence": [
        "ev-form-amount"
      ]
    },
    {
      "name": "narrative_hedging",
      "weight": 0.1,
      "severity": "LOW",
      "description": "The description uses unverifiable wording: alleged, overnight.",
      "evidence": [
        "ev-form-description"
      ]
    }
  ],
  "signals": [
    "amount_mismatch: Declared 9800 EUR differs from the estimate 1850 EUR by 430%.",
    "estimate_before_incident: The repair estimate (2026-11-18) predates the declared incident (2026-11-25).",
    "high_amount: Declared amount 9800 EUR is above the review level of 5000 EUR.",
    "narrative_hedging: The description uses unverifiable wording: alleged, overnight."
  ],
  "note": "A risk indicator is not proof of fraud; it triggers verification by a human."
}
```

## 5. Audit trail (component order of this run)
`GET /api/claims/{claim_id}/audit` → `chain_valid: True`, 15 events, each with timestamp, component, component version, payload and hash:
```
 1. claims_api.claim_created
 2. ingestion.document_uploaded
 3. ingestion.document_uploaded
 4. ingestion.document_rejected
 5. orchestrator.analysis_started
 6. ingestion.attachment_validated
 7. ingestion.attachment_validated
 8. form_agent.extraction_ok
 9. document_agent.extraction_ok
10. image_agent.extraction_ok
11. contract_reasoner.clauses_retrieved
12. consistency_auditor.checks_done
13. fraud_aggregator.score_computed
14. arbiter.decision_made
15. orchestrator.analysis_completed
```

## 6. Human review
`POST /api/claims/{claim_id}/review`
```json
{"reviewer": "alice", "action": "override", "final_decision": "not_covered", "comment": "Estimate date checked with the garage."}
```
The automated decision stays stored and unchanged; the review is appended to the audit trail.

## Scenario walk-through (what to show an evaluator)
| Scenario | How to reproduce | Expected |
|---|---|---|
| Valid claim | `python -m app.cli sample` | covered, eligible amount 1550 EUR, citations C-01 and C-05 |
| Exclusion | CLM-SYN-004 | not_covered, automatic, cites C-02 |
| Missing evidence | CLM-SYN-002 | human_review, fraud risk `unknown`, cites C-03 |
| Contradictions | CLM-SYN-003 | fraud_review route, wording "signal, not proof", cites C-01 and C-04 |
| Delete a file | remove `repair-estimate.txt` from a case | human_review, `missing_information: repair_estimate` |
| Change a date | set the incident date after the estimate date | fraud_review (estimate predates the incident) |
| Unreadable file | upload a corrupted PNG | refused with `corrupted_file` / `invalid_input` |
| Invented citation | `pytest -k invented` | rejected, error state `citation_invalid` |
