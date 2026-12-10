"""Inspect a local copy of the VehiDE dataset (never committed, see .gitignore).

    python scripts/vehide_inspect.py data/vehide

Prints what is actually in the folder: image count, annotation files, annotation structure
(VIA-style JSON assumed, see data/vehide/README.md) and region attribute keys. It trains
nothing. A vision model is NOT part of this submission (see docs/limitations.md).
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

IMG = {".jpg", ".jpeg", ".png"}


def inspect(root: Path) -> dict:
    root = Path(root)
    if not root.is_dir():
        return {"error": f"{root} is not a directory"}
    images = [p for p in root.rglob("*") if p.suffix.lower() in IMG]
    jsons = sorted(root.rglob("*.json"))
    info: dict = {"root": str(root), "n_images": len(images), "annotation_files": [p.name for p in jsons], "annotations": {}}
    for j in jsons:
        try:
            data = json.loads(j.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            info["annotations"][j.name] = {"error": f"unreadable: {e}"}
            continue
        entries = data.get("_via_img_metadata", data) if isinstance(data, dict) else {}
        n_regions, keys = 0, Counter()
        for v in entries.values() if isinstance(entries, dict) else []:
            regions = v.get("regions", []) if isinstance(v, dict) else []
            regions = list(regions.values()) if isinstance(regions, dict) else regions
            n_regions += len(regions)
            for r in regions:
                keys.update((r.get("region_attributes") or {}).keys())
        info["annotations"][j.name] = {"n_entries": len(entries), "n_regions": n_regions, "region_attribute_keys": dict(keys)}
    return info


if __name__ == "__main__":
    print(json.dumps(inspect(Path(sys.argv[1] if len(sys.argv) > 1 else "data/vehide")), indent=2))
