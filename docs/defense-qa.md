# Answers to the defence questions (SUBMISSION.md)

**1. What is deterministic and what is probabilistic?**
Everything in the decision path is deterministic: validation, regex extraction, SVG/pixel heuristics, BM25 + TF-IDF retrieval, consistency checks, noisy-OR fraud score, the arbiter and the citation validator (a test runs the same case twice and compares outputs). The only probabilistic components are Tesseract OCR (confidence per word, used when scanned documents are submitted) and the unsupervised anomaly detectors, which are used only in the offline comparison and never in a decision. No LLM is used.

**2. How do you guarantee the arbiter never sees raw files?**
By construction and by test. The arbiter function takes an `EvidenceStore` and a config dict only. Its module and everything it imports contain no IO imports (static AST test). A dynamic test patches `open`, `Path.read_text`, `Path.read_bytes` and `Path.exists` to raise and still obtains the four official decisions from a serialised store. A third test edits one evidence and shows the decision changes accordingly.

**3. What happens if the model invents an evidence id or a clause?**
The citation validator checks existence (L1), support (L2) and sufficiency (L3). A decision with an unknown id or clause is replaced by a `human_review` fallback with error state `citation_invalid`, the problems are written to the decision trace and the audit trail. Tests inject a faulty arbiter into the orchestrator and check this end to end. Measured invalid-citation rate on the 306 generated cases: 0 (reports/metrics.json). Note that our arbiter is rule-based, so an invented citation can only occur through a bug; the validator is the safety net that would also protect a future LLM arbiter.

**4. Which cases are never handled without a human?**
Missing or unreadable incident date; unknown policy; unsupported incident type (theft, glass, unknown); rejected or unreadable attachment; missing repair estimate or damage photo; any inconsistent cross-document check or fraud score ≥ 0.40; extraction confidence < 0.70; any unverifiable check. Raster photos always (low-confidence heuristic). Only `covered` with everything consistent, and `not_covered` by period or exclusion, are automatic.

**5. What did you measure, and what did you not?**
Measured (reports/metrics.json, reports/test_results.json, reports/coverage.json): official-case agreement, accuracy, human-review rate, invalid-citation rate, fraud-route confusion, extraction exact match, latency and per-agent failure rate on generated synthetic sets; 171 automated tests and line coverage. Not measured: accuracy on real claims or real fraud, a trained vision model, embedding retrieval, cloud cost, load behaviour. Generated-set scores are circular (same team wrote rules and labels) and must not be read as real-world performance.
