"""Image agent: damage evidence from vehicle photos.

IMPORTANT - what this is and is not
-----------------------------------
No trained model is used here (VehiDE was not available to this project, see
docs/limitations.md). Two transparent heuristics are implemented:

* SVG (the synthetic starter fixtures): structural analysis. Shapes filled with a
  saturated red are treated as a drawn damage overlay; their bounding box gives the
  area and severity, and the "Zone a analyser" text label gives the zone.
* Raster (PNG/JPG): fraction of strongly red pixels. This is only valid for synthetic
  images with a red damage marker. On real photographs it proves nothing, so its
  confidence is deliberately low (0.40) and the arbiter will route such claims to a
  human until a trained model replaces this function.
"""
from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from ..schemas.evidence_store import Evidence, SourceType

SVG_METHOD = "svg_structural_heuristic"
RASTER_METHOD = "raster_red_mask_heuristic"
_NAMED = {"red": (255, 0, 0), "crimson": (220, 20, 60)}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _color(v: str | None) -> tuple[int, int, int] | None:
    if not v or v.strip().lower() in ("none", "transparent"):
        return None
    v = v.strip().lower()
    if v in _NAMED:
        return _NAMED[v]
    m = re.fullmatch(r"#([0-9a-f]{6})", v)
    if m:
        h = m.group(1)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m = re.fullmatch(r"#([0-9a-f]{3})", v)
    if m:
        return tuple(int(c * 2, 16) for c in m.group(1))  # type: ignore[return-value]
    m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", v)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    return None


def _is_red(c: tuple[int, int, int] | None) -> bool:
    return bool(c) and c[0] >= 170 and c[1] <= 110 and c[2] <= 110  # type: ignore[index]


def _fill(el: ET.Element) -> str | None:
    if el.get("fill"):
        return el.get("fill")
    m = re.search(r"fill\s*:\s*([^;]+)", el.get("style", ""))
    return m.group(1) if m else None


def _path_bbox(d: str) -> tuple[float, float, float, float] | None:
    toks = re.findall(r"[MmLlHhVvZz]|-?\d*\.?\d+", d)
    xs: list[float] = []
    ys: list[float] = []
    x = y = 0.0
    cmd, i = "M", 0
    while i < len(toks):
        t = toks[i]
        if re.fullmatch(r"[A-Za-z]", t):
            cmd = t
            i += 1
            if cmd in "Zz":
                continue
        try:
            if cmd in "ML":
                x, y = float(toks[i]), float(toks[i + 1]); i += 2
            elif cmd in "ml":
                x, y = x + float(toks[i]), y + float(toks[i + 1]); i += 2
            elif cmd == "H":
                x = float(toks[i]); i += 1
            elif cmd == "h":
                x += float(toks[i]); i += 1
            elif cmd == "V":
                y = float(toks[i]); i += 1
            elif cmd == "v":
                y += float(toks[i]); i += 1
            else:
                return None  # curves etc. unsupported -> be conservative
        except (IndexError, ValueError):
            return None
        xs.append(x); ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def _shape_bbox(el: ET.Element) -> tuple[float, float, float, float] | None:
    t = _local(el.tag)
    try:
        if t == "rect":
            x, y, w, h = (float(el.get(k, 0)) for k in ("x", "y", "width", "height"))
            return x, y, x + w, y + h
        if t == "circle":
            cx, cy, r = (float(el.get(k, 0)) for k in ("cx", "cy", "r"))
            return cx - r, cy - r, cx + r, cy + r
        if t == "path":
            return _path_bbox(el.get("d", ""))
    except ValueError:
        return None
    return None


def severity_from_area(frac: float) -> str:
    if frac <= 0:
        return "none"
    return "minor" if frac < 0.01 else "moderate" if frac < 0.05 else "severe"


def view_name(filename: str) -> str:
    stem = Path(filename).stem.lower()
    stem = re.sub(r"^(damage|photo|img|image)[-_]", "", stem)
    return re.sub(r"[^a-z0-9]+", "-", stem).strip("-") or "view"


def analyze_svg(data: bytes) -> dict[str, Any]:
    root = ET.fromstring(data)
    vb = [float(v) for v in re.split(r"[ ,]+", root.get("viewBox", "").strip()) if v] if root.get("viewBox") else []
    w, h = (vb[2], vb[3]) if len(vb) == 4 else (float(root.get("width", 1200)), float(root.get("height", 700)))
    texts = [(el.text or "").strip() for el in root.iter() if _local(el.tag) in ("text", "title", "desc") and el.text]
    boxes = [b for el in root.iter() if _is_red(_color(_fill(el))) and (b := _shape_bbox(el))]
    zone = next((m.group(1).strip() for t in texts if (m := re.search(r"(?i)zone\s+(?:a\s+analyser|to\s+analy[sz]e)\s*:\s*(.+)", t))), None)
    area = sum(max(0.0, (b[2] - b[0]) * (b[3] - b[1])) for b in boxes) / (w * h)
    return {"damage_detected": bool(boxes), "area_fraction": round(area, 4), "zone": zone,
            "bbox": [round(v, 1) for v in (min(b[0] for b in boxes), min(b[1] for b in boxes),
                                           max(b[2] for b in boxes), max(b[3] for b in boxes))] if boxes else None,
            "labelled_clear": any(re.search(r"(?i)aucun dommage|no (?:visible )?damage|intact", t) for t in texts),
            "method": SVG_METHOD}


def analyze_raster(data: bytes) -> dict[str, Any]:
    import numpy as np
    from PIL import Image

    arr = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype(int)
    mask = (arr[..., 0] >= 170) & (arr[..., 1] <= 100) & (arr[..., 2] <= 100)
    frac = float(mask.mean())
    bbox = None
    if mask.any():
        ys, xs = np.where(mask)
        bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
    return {"damage_detected": frac >= 0.005, "area_fraction": round(frac, 4), "zone": None, "bbox": bbox,
            "labelled_clear": False, "method": RASTER_METHOD}


def image_agent(path: Path, ext: str, used_ids: set[str]) -> Evidence:
    data = path.read_bytes()
    r = analyze_svg(data) if ext == ".svg" else analyze_raster(data)
    view = view_name(path.name)
    damaged = r["damage_detected"]
    sev = severity_from_area(r["area_fraction"]) if damaged else "none"
    if r["method"] == SVG_METHOD:
        conf = 0.85 + (0.05 if (r["zone"] if damaged else r["labelled_clear"]) else 0.0)
    else:
        conf = 0.40
    eid = f"ev-image-{view}-{'damage' if damaged else 'clear'}"
    n = 2
    while eid in used_ids:
        eid, n = f"ev-image-{view}-{'damage' if damaged else 'clear'}-{n}", n + 1
    used_ids.add(eid)
    claim = (f"The image '{path.name}' shows damage" + (f" in zone '{r['zone']}'" if r["zone"] else "") + f" (severity {sev})."
             if damaged else f"The image '{path.name}' shows no notable damage.")
    if r["method"] == RASTER_METHOD:
        claim += " (Low-confidence heuristic: no trained vision model.)"
    return Evidence(evidence_id=eid, source_type=SourceType.IMAGE, source_ref=f"{path.name}#{view}", confidence=round(conf, 2),
                    claim=claim,
                    attributes={"view": view, "zone": r["zone"], "severity": sev, "damage_detected": damaged,
                                "area_fraction": r["area_fraction"], "bbox": r["bbox"], "method": r["method"]})
