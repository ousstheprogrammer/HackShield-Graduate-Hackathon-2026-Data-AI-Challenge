"""Hybrid retrieval over contract clauses: BM25 (lexical) + TF-IDF cosine, fused with RRF.

Honest scope: the contract has 5 clauses, so retrieval quality is not a meaningful
benchmark here. Dense sentence embeddings are NOT implemented; TF-IDF cosine is the
second signal. The design (fusion + gating) is the part that scales.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .parser import Clause

_STOP = set("a an the of to in on or and is are be by for with when it its as at that this from without not".split())


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP]


@dataclass(frozen=True)
class Hit:
    clause: Clause
    bm25: float  # normalised to [0,1] by the best clause for this query
    cosine: float
    fused: float


class HybridRetriever:
    def __init__(self, clauses: list[Clause], k1: float = 1.5, b: float = 0.75):
        self.clauses = clauses
        self.k1, self.b = k1, b
        self.docs = [tokenize(f"{c.title} {c.text}") for c in clauses]
        self.avgdl = sum(map(len, self.docs)) / max(1, len(self.docs))
        self.df = Counter(t for d in self.docs for t in set(d))
        self.vec = TfidfVectorizer(tokenizer=tokenize, lowercase=False, token_pattern=None, ngram_range=(1, 2))
        self.matrix = self.vec.fit_transform([f"{c.title} {c.text}" for c in clauses])

    def _bm25(self, q: list[str], doc: list[str]) -> float:
        n, tf, score = len(self.docs), Counter(doc), 0.0
        for t in set(q):
            if t not in tf:
                continue
            idf = math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))
            score += idf * tf[t] * (self.k1 + 1) / (tf[t] + self.k1 * (1 - self.b + self.b * len(doc) / self.avgdl))
        return score

    def search(self, query: str, k: int = 1, min_cosine: float = 0.05) -> list[Hit]:
        q = tokenize(query)
        bm = [self._bm25(q, d) for d in self.docs]
        cos = list(cosine_similarity(self.vec.transform([query]), self.matrix)[0])
        top = max(bm) or 1.0
        r_bm = {i: r for r, i in enumerate(sorted(range(len(bm)), key=lambda i: -bm[i]))}
        r_cos = {i: r for r, i in enumerate(sorted(range(len(cos)), key=lambda i: -cos[i]))}
        hits = [Hit(self.clauses[i], bm[i] / top, float(cos[i]), 1 / (60 + r_bm[i] + 1) + 1 / (60 + r_cos[i] + 1))
                for i in range(len(self.clauses)) if bm[i] > 0 and cos[i] >= min_cosine]
        return sorted(hits, key=lambda h: -h.fused)[:k]
