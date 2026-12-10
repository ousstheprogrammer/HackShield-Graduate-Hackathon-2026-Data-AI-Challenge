# Processing workflow

Upload → Extraction → Validation → Policy matching → Fraud detection → Decision → Audit trail.

1. **Claim creation** (`POST /api/claims`): metadata validated by Pydantic; status `RECEIVED`; audit event `claim_created`.
2. **Upload** (`POST /api/claims/{id}/documents`): size capped while streaming (413), filename sanitised, extension/MIME/magic bytes/corruption checked (422 with an official error state); invalid files are deleted; every outcome is audited.
3. **Analyze** (`POST /api/claims/{id}/analyze`): status `VALIDATING` → `PROCESSING`.
   - attachments re-validated and confined to the claim directory (path traversal → `path_traversal`);
   - specialists run in parallel; a failing agent becomes an `extraction_failed` entry, never a crash;
   - policy, history (duplicates) and attachment summary evidence are added;
   - consistency, fraud and contract retrieval read the store; the final EvidenceStore is validated against the official JSON schema;
   - blind arbiter decides; citation validator checks; draft letter is generated.
4. **Result** stored; status `COMPLETED` (automatic) or `HUMAN_REVIEW`; `FAILED` only on an unexpected internal error (audited, HTTP 500).
5. **Human review** (`POST /api/claims/{id}/review`): confirm, override (final decision required) or request information; comment mandatory; the automated decision is never overwritten.
6. **Audit** (`GET /api/claims/{id}/audit`): timeline plus `chain_valid`.

## Status values
`RECEIVED`, `VALIDATING`, `PROCESSING`, `ANALYZED` (reserved for a future asynchronous mode; analysis currently completes synchronously), `HUMAN_REVIEW`, `COMPLETED`, `FAILED`.

## Error states (official)
`invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review`.
