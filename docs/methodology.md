# Methodology

## Fraud-risk scoring
`score = 1 − (1 − prior) × Π (1 − wᵢ)` (noisy-OR) over triggered indicators; `prior = 0.05` is a small base rate, not a measured one. Weights live in `backend/app/decision_config.json` and are echoed by version in each decision trace.

| Indicator | Weight | Trigger |
|---|---|---|
| amount_mismatch | up to 0.45 | declared vs estimate deviates > 10 %; grows linearly to the maximum at +170 % |
| estimate_before_incident | 0.20 | estimate dated before the declared incident |
| high_amount | 0.15 | declared amount ≥ 5 000 EUR |
| narrative_hedging | 0.10 | wording such as "alleged", "overnight", "unknown third party" |
| duplicate_claim | 0.50 | same resolved policy, date and amount (±1 %) in the claim history |
| no_visible_damage | 0.20 | physical-damage claim, but no photo shows damage |
| photo_estimate_zone_mismatch | 0.20 | damaged photo view and estimate zone disagree |
| police_date_mismatch | 0.30 | police report date differs from the declared date |

Levels: low < 0.40 ≤ medium < 0.60 ≤ high. Level is `unknown` when essential evidence is missing: missing evidence is reported as a completeness problem, never as a fraud signal. Route `fraud_review` is triggered by score ≥ 0.40 **or** an inconsistent cross-document check; the decision remains `human_review`, the explanation states "not proof", and the letter draft says "not an accusation".

**Threshold provenance.** Weights and thresholds were set by the team while looking at the four visible cases (development set) and the generated dev split. In particular CLM-SYN-004 scores 0.363, only 0.037 below the 0.40 threshold: the margin is thin and a different weight choice could flip it. We did not hard-code case ids; the difference between SYN-003 (0.68) and SYN-004 (0.363) comes from the size of the amount deviation (430 % vs 68 %) and from SYN-004 being excluded by C-02 before consistency checks matter.

## Anomaly detection (comparison, not used in the decision)
`eval/run_eval.py` compares our score with Isolation Forest, Local Outlier Factor and DBSCAN on five numeric features (relative amount deviation, estimate-incident gap in days, declared amount, number of inconsistent checks, duplicate flag) from the generated sets. Unsupervised models are fitted without labels. Results are in `reports/metrics.json` (`anomaly_experiment_*`). Suitability: Isolation Forest and LOF rank anomalies reasonably when anomalies are rare and numeric; DBSCAN depends heavily on `eps` and gave the weakest ranking here; none of them explains *why*, which is why they are not used for decisions. **The features are derived from the same signals as the rules and the labels come from the generator, so these numbers compare methods on synthetic data; they say nothing about real fraud.** No supervised model was trained: four labelled cases cannot support one.

## Policy retrieval
Contract split on `## Clause C-xx - Title` headings. Retrieval = BM25 (own implementation) + TF-IDF cosine (scikit-learn, uni/bi-grams), fused by reciprocal-rank fusion, with a minimum cosine gate. For the coverage topic the two best clauses are kept (a coverage clause and a possible exclusion); the arbiter then chooses by *clause role* (detected from the clause title and wording, not from its id) and by incident type. If nothing matches, no evidence is written and the arbiter reports the information as unavailable. Dense sentence embeddings are **not** implemented; with five clauses they would not be measurable.

## Damage analysis
No trained vision model. SVG fixtures: shapes filled with saturated red are treated as a drawn damage overlay; bounding-box area gives severity (none / minor < 1 % / moderate < 5 % / severe), and the "Zone a analyser" label gives the zone. Raster images: share of strongly red pixels, confidence fixed at 0.40 so the arbiter routes such claims to a human. VehiDE was not used for training (not in the repository, 2.35 GB, no access from the build environment). `scripts/vehide_inspect.py` inspects a local copy; training is future work.

## Evaluation protocol
1. **Official cases**: the 4 synthetic claims vs `expected-results.json` (decision, route, fraud level, required citations).
2. **Generated sets**: `eval/generator.py` builds seeded claims from 17 scenarios (valid, expired policy, mechanical failure, theft, unknown policy, missing estimate, missing photo, undamaged photo, corrupted photo, missing file, path traversal, unreadable estimate, inflated amount, estimate before incident, duplicate, direction mismatch, police-date mismatch), randomising policy, dates, amounts, direction, language (FR/EN) and wording. Labels are assigned from the scenario, independently of the pipeline code. Dev: 136 cases (seeds 1000+); held-out: 170 cases (seeds 5000+, disjoint).
3. The dev split was used while fixing defects. The held-out split was generated from disjoint seeds and run after the rules were frozen, then re-run once after refactors that changed no rule. We did not tune on the held-out results.
4. Fixed seed 0 for anything stochastic (Isolation Forest); the pipeline itself has no randomness (a test checks two runs give identical output apart from the timestamp).

**Circularity.** The rules and the labels are written by the same people from the same specification. Scores of 100 % on the generated sets show the implementation matches our own specification on varied inputs; they are **not** an estimate of accuracy on real claims. The human-review rate (82 %) is a property of the scenario mix (14 of 17 scenarios are meant to be reviewed), not a forecast.

## Defects found by the dev split (kept for transparency)
- Direction extraction treated "portiere **avant** gauche" (front-left door) as a front impact, and "pare-chocs" alone as front. Fixed by treating front/rear words as qualifiers after a side word and bumper words as direction-neutral.
- A clause role detector classified the evidence clause as a fraud clause because it mentions fraud. Fixed by reading the title first.
- The upload validator rejected the generic `application/octet-stream` MIME that browsers send for SVG; now accepted (content is still verified by magic bytes), conflicting MIME types are still refused.
