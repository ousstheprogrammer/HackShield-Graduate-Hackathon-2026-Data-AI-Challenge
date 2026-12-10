"""Reproducible evaluation: official cases, generated dev/held-out splits, anomaly comparison.

Usage (from the repo root):  python -m eval.run_eval [--per-scenario-dev 8] [--per-scenario-heldout 10]
Writes reports/metrics.json and results/*.json. All numbers are measured, none typed by hand.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from backend.app.facts import extract_facts  # noqa: E402
from backend.app.ingestion.loader import from_sample_claim, load_synthetic_dataset  # noqa: E402
from backend.app.orchestrator import PipelineContext, analyze  # noqa: E402
from eval.generator import SCENARIOS, make_split  # noqa: E402

SEED = 0
COVERAGE_MAP = {"covered": "covered", "not_covered": "not_covered", "undetermined": "human_review"}


def p95(v: list[float]) -> float:
    s = sorted(v)
    return round(s[min(len(s) - 1, int(0.95 * len(s)))], 2) if s else 0.0


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0}


def official(ctx: PipelineContext) -> dict:
    exp = {e["claim_id"]: e for e in json.loads((ctx.settings.data_root / "synthetic-dataset/expected-results.json").read_text(encoding="utf-8"))}
    rows, decisions = [], {}
    for c in load_synthetic_dataset(ctx.settings):
        r = analyze(c, ctx)
        d, e = r.decision, exp[c.claim_id]
        checks = {"decision": d.decision.value == COVERAGE_MAP[e["coverage_decision"]], "route": d.route.value == e["route"],
                  "fraud_level": d.fraud_level == e["fraud_risk"],
                  "citations": set(e["required_citations"]) <= set(d.citations)}
        rows.append({"case_id": c.claim_id, "expected": {k: e[k] for k in ("coverage_decision", "route", "fraud_risk", "required_citations")},
                     "actual": {"decision": d.decision.value, "route": d.route.value, "fraud_level": d.fraud_level, "fraud_score": d.fraud_score,
                                "citations": d.citations, "eligible_amount_eur": d.eligible_amount_eur},
                     "checks": checks, "pass": all(checks.values())})
        decisions[c.claim_id] = r.to_dict()
    return {"cases": rows, "all_pass": all(x["pass"] for x in rows), "decisions": decisions}


def run_split(cases, ctx: PipelineContext) -> dict:
    per, wrong, lat, steps = {}, [], [], {}
    tp = fp = fn = tn = ok_dec = ok_route = bad_cit = hr = ex_ok = ex_n = el_ok = el_n = 0
    agent = {"form": [0, 0], "document": [0, 0], "image": [0, 0]}
    feats = []
    for c in cases:
        r = analyze(c.claim, dataclasses.replace(ctx, history=c.history))
        d = r.decision
        lat.append(r.timings_ms["total"])
        for k, v in r.timings_ms.items():
            steps.setdefault(k, []).append(v)
        dec_ok, route_ok = d.decision.value == c.expected_decision, d.route.value == c.expected_route
        ok_dec += dec_ok; ok_route += route_ok; bad_cit += bool(r.citation_problems); hr += d.needs_human_review
        pred_pos = d.route.value == "fraud_review"
        tp += pred_pos and c.fraud_positive; fp += pred_pos and not c.fraud_positive
        fn += (not pred_pos) and c.fraud_positive; tn += (not pred_pos) and not c.fraud_positive
        s = per.setdefault(c.scenario, {"n": 0, "correct": 0}); s["n"] += 1; s["correct"] += dec_ok and route_ok
        if not (dec_ok and route_ok):
            wrong.append({"case": c.claim.claim_id, "expected": [c.expected_decision, c.expected_route], "actual": [d.decision.value, d.route.value], "explanation": d.explanation[:160]})
        if c.truth:  # extraction exact match on generated estimates
            ev = {e.evidence_id: (e.attributes or {}) for e in r.store.evidences}
            got = {"amount_eur": ev.get("ev-pdf-estimate-amount", {}).get("amount_eur"), "estimate_date": ev.get("ev-pdf-estimate-date", {}).get("estimate_date"),
                   "zone": ev.get("ev-pdf-estimate-zone", {}).get("zone")}
            for k, v in c.truth.items():
                ex_n += 1; ex_ok += got.get(k) == v
        if c.expected_eligible is not None:
            el_n += 1; el_ok += d.eligible_amount_eur == c.expected_eligible
        for a, v in r.agent_runs.items():
            agent[a][0] += v["runs"]; agent[a][1] += v["failures"]
        f = extract_facts(r.store)
        dev = abs(f.declared_amount - f.estimate_amount) / max(f.estimate_amount, 1) if f.declared_amount and f.estimate_amount else 0.0
        gap = (f.estimate_date - f.incident_date).days if f.estimate_date and f.incident_date else 0
        feats.append(([dev, gap, f.declared_amount or 0.0, float(sum(x["state"] == "inconsistent" for x in (r.store.consistency.checks or []))), float(bool(f.duplicates))],
                      int(c.fraud_positive), r.store.fraud.score))
    n = len(cases)
    return {"n_cases": n, "decision_accuracy": round(ok_dec / n, 4), "route_accuracy": round(ok_route / n, 4),
            "human_review_rate": round(hr / n, 4),
            "expected_human_review_rate": round(sum(SCENARIOS[c.scenario][1] != "automatic" for c in cases) / n, 4),
            "invalid_citation_rate": round(bad_cit / n, 4),
            "fraud_review_route": {"tp": tp, "fp": fp, "fn": fn, "tn": tn, **prf(tp, fp, fn), "false_positive_rate": round(fp / (fp + tn), 4) if fp + tn else 0.0,
                                   "false_negative_rate": round(fn / (fn + tp), 4) if fn + tp else 0.0},
            "extraction_exact_match": round(ex_ok / ex_n, 4) if ex_n else None, "extraction_fields_checked": ex_n,
            "eligible_amount_exact": round(el_ok / el_n, 4) if el_n else None,
            "latency_ms": {"mean": round(statistics.mean(lat), 2), "p95": p95(lat), "max": round(max(lat), 2)},
            "mean_step_ms": {k: round(statistics.mean(v), 2) for k, v in steps.items()},
            "agent_failure_rate_incl_injected": {a: (round(v[1] / v[0], 4) if v[0] else None) for a, v in agent.items()},
            "per_scenario": per, "errors": wrong}, feats


def anomaly(feats) -> dict:
    import numpy as np
    from sklearn.cluster import DBSCAN
    from sklearn.ensemble import IsolationForest
    from sklearn.metrics import average_precision_score, roc_auc_score
    from sklearn.neighbors import LocalOutlierFactor
    from sklearn.preprocessing import StandardScaler

    X = StandardScaler().fit_transform(np.array([f[0] for f in feats])); y = np.array([f[1] for f in feats]); rules = np.array([f[2] for f in feats])
    k = int(y.sum())
    scores = {"rules_noisy_or (our score)": rules,
              "isolation_forest": -IsolationForest(random_state=SEED, n_estimators=200).fit(X).score_samples(X),
              "local_outlier_factor": -LocalOutlierFactor(n_neighbors=20).fit(X).negative_outlier_factor_,
              "dbscan_noise": (DBSCAN(eps=1.2, min_samples=5).fit_predict(X) == -1).astype(float)}
    out = {}
    for name, s in scores.items():
        top = np.argsort(-s)[:k]
        out[name] = {"roc_auc": round(float(roc_auc_score(y, s)), 3), "average_precision": round(float(average_precision_score(y, s)), 3),
                     f"precision_at_{k}": round(float(y[top].mean()), 3)}
    return {"n": len(y), "positives": k, "unsupervised_fit_uses_no_labels": True,
            "caveat": "Labels and rules are both written by the team on synthetic data; this compares methods, it is not real-world fraud performance.",
            "methods": out}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-scenario-dev", type=int, default=8)
    ap.add_argument("--per-scenario-heldout", type=int, default=10)
    a = ap.parse_args()
    ctx = PipelineContext.default()
    t0 = time.time()
    off = official(ctx)
    tmp = Path(tempfile.mkdtemp())
    dev, dev_feats = run_split(make_split("dev", a.per_scenario_dev, tmp), ctx)
    held, held_feats = run_split(make_split("heldout", a.per_scenario_heldout, tmp), ctx)
    demo = analyze(from_sample_claim(ctx.settings.data_root / "sample-claim/claim.json", ctx.settings.data_root), ctx)
    decisions = off.pop("decisions")
    (REPO / "results").mkdir(exist_ok=True); (REPO / "reports").mkdir(exist_ok=True)
    (REPO / "results/synthetic-decisions.json").write_text(json.dumps(decisions, indent=2, ensure_ascii=False), encoding="utf-8")
    (REPO / "results/example-decision.json").write_text(json.dumps({**decisions["CLM-SYN-001"]["decision"]}, indent=2, ensure_ascii=False), encoding="utf-8")
    (REPO / "results/demo-claim-evidence-store.json").write_text(json.dumps(demo.store.to_contract_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    avg_ms = held["latency_ms"]["mean"]
    metrics = {"random_seed": SEED, "official_cases": off, "generated_dev": dev, "generated_heldout": held,
               "anomaly_experiment_dev": anomaly(dev_feats), "anomaly_experiment_heldout": anomaly(held_feats),
               "cost": {"external_api_calls_per_claim": 0, "api_cost_per_claim_eur": 0.0,
                        "note": "Core pipeline is local and deterministic; no paid API is used. Compute cost is negligible and not separately measured."},
               "protocol": "dev split used for developing rules and thresholds; held-out split generated from disjoint seeds and evaluated after the rules were frozen.",
               "wall_clock_s": round(time.time() - t0, 1)}
    (REPO / "reports/metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"official_all_pass": off["all_pass"], "dev": {k: dev[k] for k in ("n_cases", "decision_accuracy", "route_accuracy", "human_review_rate", "invalid_citation_rate")},
                      "heldout": {k: held[k] for k in ("n_cases", "decision_accuracy", "route_accuracy", "human_review_rate", "invalid_citation_rate", "fraud_review_route", "extraction_exact_match", "latency_ms")},
                      "heldout_errors": held["errors"], "anomaly_heldout": metrics["anomaly_experiment_heldout"]["methods"]}, indent=1))


if __name__ == "__main__":
    main()
