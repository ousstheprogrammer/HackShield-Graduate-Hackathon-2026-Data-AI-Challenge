"""Clause segmentation of the contract markdown (`## Clause C-01 - Title`)."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Clause:
    clause_id: str
    title: str
    text: str
    section: int
    source: str


_HEAD = re.compile(r"(?m)^##\s+Clause\s+(C-\d+)\s*[-\u2013\u2014]\s*(.+?)\s*$")


def parse_clauses(markdown: str, source: str = "contract") -> list[Clause]:
    heads = list(_HEAD.finditer(markdown))
    out: list[Clause] = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(markdown)
        body = " ".join(markdown[m.end():end].split())
        out.append(Clause(m.group(1), m.group(2), body, i + 1, source))
    return out
