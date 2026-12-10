"""Command line interface: run the pipeline without the API.

    python -m app.cli sample                 # the starter demo claim (data/sample-claim)
    python -m app.cli dataset                # the 4 synthetic cases, with expected-vs-actual
    python -m app.cli claim path/to/claim.json
Run from the `backend/` directory. Add --json to print the full result.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .ingestion.loader import from_sample_claim, load_synthetic_dataset
from .orchestrator import PipelineContext, analyze


def _show(r, as_json: bool) -> None:
    d = r.decision
    if as_json:
        print(json.dumps(r.to_dict(), indent=2, ensure_ascii=False))
        return
    print(f"{d.claim_id}: {d.decision.value.upper()} | route={d.route.value} | fraud={d.fraud_score:.2f} ({d.fraud_level}) | "
          f"confidence={d.confidence:.2f} | {r.timings_ms['total']} ms")
    print(f"  citations: {', '.join(d.citations) or '-'}")
    print(f"  {d.explanation}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="autoclaim")
    ap.add_argument("cmd", choices=["sample", "dataset", "claim"])
    ap.add_argument("path", nargs="?")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    ctx = PipelineContext.default()
    root = ctx.settings.data_root
    if a.cmd == "sample":
        _show(analyze(from_sample_claim(root / "sample-claim" / "claim.json", root), ctx), a.json)
    elif a.cmd == "dataset":
        for c in load_synthetic_dataset(ctx.settings):
            _show(analyze(c, ctx), a.json)
    else:
        if not a.path:
            ap.error("claim requires a path to a claim.json")
        p = Path(a.path).resolve()
        _show(analyze(from_sample_claim(p, p.parent), ctx), a.json)


if __name__ == "__main__":
    main()
