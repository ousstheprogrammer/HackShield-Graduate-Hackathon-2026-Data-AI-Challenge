"""Contract reasoner: retrieve the clauses relevant to a claim and write them as evidence.

For each *topic* (coverage, evidence requirement, contradictions/fraud, deductible) the
retriever returns the best matching clause from the real contract. Nothing is invented:
if no clause matches, no evidence is written and the arbiter reports the information as
unavailable.
"""
from __future__ import annotations

from ..facts import Facts
from ..schemas.evidence_store import Evidence, SourceType
from .retriever import HybridRetriever

TYPE_WORDS = {
    "collision": "collision damage impact",
    "mechanical_failure": "mechanical failure engine breakdown without collision",
    "theft": "theft", "glass": "glass",
}

TOPICS = {
    "evidence": "claimant must provide description of the incident and reasonable evidence of the damage; missing evidence",
    "contradiction": "material contradictions between declared date, damage description, repair estimate and history require fraud review; fraud signal is not proof",
    "deductible": "deductible stated in the policy is subtracted from eligible repair amount when covered claim is accepted",
}


def build_contract_evidence(f: Facts, retriever: HybridRetriever, source_name: str) -> list[Evidence]:
    queries = {"coverage": f"coverage {TYPE_WORDS.get(f.incident_type or '', '')} {f.description}".strip(), **TOPICS}
    seen: dict[str, Evidence] = {}
    for topic, query in queries.items():
        # coverage: keep the 2 best clauses (a coverage clause AND a possible exclusion); the
        # arbiter then selects by clause role and incident type. Other topics: best clause.
        for h in retriever.search(query, k=2 if topic == "coverage" else 1):
            cid = h.clause.clause_id
            if cid in seen:
                seen[cid].attributes["topics"].append(topic)  # type: ignore[index]
                continue
            seen[cid] = Evidence(
                evidence_id=f"ev-contract-{cid.lower()}", source_type=SourceType.CONTRACT,
                source_ref=f"{source_name}#{cid}", confidence=round(min(0.99, 0.55 + h.cosine), 2),
                claim=f"Clause {cid} ({h.clause.title}): {h.clause.text}",
                attributes={"clause_id": cid, "title": h.clause.title, "text": h.clause.text,
                            "section": h.clause.section, "topics": [topic],
                            "why": f"Retrieved for topic '{topic}' (BM25 {h.bm25:.2f}, TF-IDF cosine {h.cosine:.2f}).",
                            "bm25": round(h.bm25, 3), "cosine": round(h.cosine, 3), "fused": round(h.fused, 5)})
    return list(seen.values())
