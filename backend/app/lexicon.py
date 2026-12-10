"""Pure text helpers (no file or network IO): numbers, dates, FR/EN vocabularies.

Shared by the specialists (extraction) and by `facts.py` (read-only view used by the
fraud, consistency and arbiter components). Keeping it IO-free lets the blind
arbiter import it safely.
"""
from __future__ import annotations

import re
from datetime import date, datetime

NUM = r"\d[\d\u00a0 .,]*\d|\d"


def normalize_number(tok: str) -> float | None:
    t = tok.replace("\u00a0", "").replace(" ", "").strip(".,")
    if not t:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        head, _, tail = t.rpartition(",")
        t = head.replace(",", "") + ("." + tail if len(tail) in (1, 2) else tail)
    elif t.count(".") > 1 or (t.count(".") == 1 and len(t.rpartition(".")[2]) == 3):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


_AMOUNT_LABEL = re.compile(
    r"(?im)(?:montant(?:\s+total)?(?:\s+t\.?t\.?c\.?)?|total(?:\s+amount)?(?:\s+incl\.?\s*tax)?|amount|total)"
    r"\s*[:=]\s*(?:EUR|€)?\s*(" + NUM + r")\s*(?:EUR|€|euros?)?"
)


def find_labeled_amount(text: str) -> tuple[float | None, str | None]:
    m = _AMOUNT_LABEL.search(text)
    if not m:
        return None, None
    return normalize_number(m.group(1)), m.group(0).strip()


_DATE = r"(\d{4}-\d{2}-\d{2}|\d{2}[/.\-]\d{2}[/.\-]\d{4})"


def parse_date(s: str | None) -> date | None:
    if not s:
        return None
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def find_labeled_date(text: str, label_regex: str) -> tuple[date | None, str | None]:
    m = re.search(r"(?i)(?:" + label_regex + r")\s*[:=]\s*" + _DATE, text)
    if not m:
        return None, None
    return parse_date(m.group(1)), m.group(0).strip()


def find_zone(text: str) -> str | None:
    m = re.search(r"(?im)^\s*(?:zone(?:\s+endommag[ée]e)?|damaged\s+area|damage\s+zone)\s*[:=]\s*(.+?)\s*$", text)
    return m.group(1) if m else None


def find_reference(text: str) -> str | None:
    m = re.search(r"(?i)(?:r[ée]f[ée]rence|reference|ref\.?)\s*[:=]\s*([A-Za-z0-9\-_/]+)", text)
    return m.group(1) if m else None


_SIDE = re.compile(r"\b(lat[ée]ral\w*|side|flank|left|right|gauche|droit\w*|door|porti[èe]re\w*|aile|wing)\b", re.I)
_BUMPER = re.compile(r"\b(bumper|pare-chocs)\b", re.I)
_FRONT_STRONG = re.compile(r"\b(capot|hood)\b", re.I)
_REAR_STRONG = re.compile(r"\b(hayon|trunk|coffre)\b", re.I)
_FRONT_WEAK = re.compile(r"\b(front|avant)\b", re.I)
_REAR_WEAK = re.compile(r"\b(rear|arri[\u00e8e]re|back)\b", re.I)


def directions(text: str | None) -> set[str]:
    """Impact/damage directions mentioned in free text (FR/EN): side, front, rear.

    "front"/"avant"/"rear"/"arriere" are qualifiers. After a side word they only count when a
    bumper is also named ("portiere avant gauche" is a front-left DOOR = side panel, while
    "pare-chocs arriere" = rear bumper). A bumper word alone gives no direction.
    """
    out: set[str] = set()
    if not text:
        return out
    side, bumper = bool(_SIDE.search(text)), bool(_BUMPER.search(text))
    qualifies = (not side) or bumper
    if side:
        out.add("side")
    if _FRONT_STRONG.search(text) or (qualifies and _FRONT_WEAK.search(text)):
        out.add("front")
    if _REAR_STRONG.search(text) or (qualifies and _REAR_WEAK.search(text)):
        out.add("rear")
    return out


_NEG_COLLISION = re.compile(r"without (?:a |any )?collision|sans collision|no collision|aucune collision", re.I)
_COLLISION = re.compile(r"collision|choc|impact|heurt|accroch|crash|collid|tamponn|rear-?ended", re.I)
_MECH = re.compile(r"engine|moteur|panne|mechanical|m[ée]canique|breakdown|gearbox|bo[iî]te de vitesse", re.I)
_THEFT = re.compile(r"\bvol\b|theft|stolen|vol[ée]", re.I)
_GLASS = re.compile(r"pare-brise|windshield|windscreen|\bglass\b|bris de glace", re.I)


def infer_incident_type(text: str | None) -> str | None:
    if not text:
        return None
    if _NEG_COLLISION.search(text) and _MECH.search(text):
        return "mechanical_failure"
    if _COLLISION.search(text):
        return "collision"
    if _MECH.search(text):
        return "mechanical_failure"
    if _THEFT.search(text):
        return "theft"
    if _GLASS.search(text):
        return "glass"
    return None


_HEDGE = re.compile(
    r"alleged\w*|overnight|unknown (?:third )?part\w+|unidentified|presum\w+|pr[ée]tendu\w*|suppos[ée]\w*|"
    r"pendant la nuit|inconnu\w*|non identifi[ée]\w*", re.I)


def hedging_terms(text: str | None) -> list[str]:
    return sorted({m.group(0).lower() for m in _HEDGE.finditer(text or "")})


def normalize_coverage(label: str) -> str:
    """'dommages collision' / 'Collision damage' -> 'collision_damage'."""
    t = label.strip().lower().replace("-", " ").replace("_", " ")
    if "collision" in t:
        return "collision_damage"
    if "vol" in t.split() or "theft" in t:
        return "theft"
    if "glass" in t or "bris" in t:
        return "glass"
    if "third" in t or "responsabilit" in t:
        return "third_party_liability"
    return t.replace(" ", "_")


def clause_role(text: str, title: str = "") -> str:
    """Role of a contract clause, from its title first, then its wording (never its id)."""
    ti, t = title.lower(), text.lower()
    for pat, role in ((r"evidence", "evidence_requirement"), (r"fraud", "fraud_review"), (r"deductible", "deductible"),
                      (r"exclu", "exclusion")):
        if re.search(pat, ti):
            return role
    if re.search(r"\bexclud|\bexclusion", t):
        return "exclusion"
    if re.search(r"\bcovered\b", t):
        return "coverage"
    if re.search(r"\bdeductible", t):
        return "deductible"
    if re.search(r"\bfraud", t):
        return "fraud_review"
    if re.search(r"\bevidence", t):
        return "evidence_requirement"
    return "other"
