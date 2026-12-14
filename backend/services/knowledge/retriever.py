"""Hybrid Vector Cosine + Lexical BM25-style RRF Retriever for Multimodal Knowledge Bases."""
from __future__ import annotations
from typing import Any

import numpy as np

from backend.database.session import session_scope
from backend.models.tables import KnowledgeChunk, KnowledgeDocument
from backend.services.knowledge.pipeline import (
    embed_text_local,
    media_rel_url,
    tokenize_for_embedding,
)


def _lexical_score(query_tokens: set[str], doc_text: str, title: str = "") -> float:
    if not query_tokens:
        return 0.0
    doc_tokens = set(tokenize_for_embedding(f"{title} {doc_text}"))
    if not doc_tokens:
        return 0.0
    overlap = query_tokens & doc_tokens
    if not overlap:
        return 0.0
    # Weight multi-char tokens / CJK bigrams higher than single chars
    weighted = sum(1.6 if len(t) >= 2 and not t.startswith("g3:") else 0.5 for t in overlap)
    denom = sum(1.6 if len(t) >= 2 and not t.startswith("g3:") else 0.5 for t in query_tokens)
    return min(1.0, weighted / max(denom, 1e-6))


def search_knowledge(
    query: str,
    kb_ids: list[int] | None = None,
    top_k: int = 5,
    modality: str = "",
) -> list[dict[str, Any]]:
    q = (query or "").strip()
    if not q:
        return []

    q_vec = np.array(embed_text_local(q), dtype=np.float32)
    q_tokens = set(tokenize_for_embedding(q))

    with session_scope() as db:
        cq = db.query(KnowledgeChunk)
        if kb_ids:
            cq = cq.filter(KnowledgeChunk.kb_id.in_(kb_ids))
        if modality and modality != "all":
            cq = cq.filter(KnowledgeChunk.modality == modality)
        chunks = cq.all()
        if not chunks:
            return []

        doc_ids = {c.doc_id for c in chunks}
        docs = {
            d.id: d.title
            for d in db.query(KnowledgeDocument).filter(KnowledgeDocument.id.in_(doc_ids)).all()
        }

        mat = np.array([c.embedding_json or [0.0] * len(q_vec) for c in chunks], dtype=np.float32)
        vec_sims = np.dot(mat, q_vec).tolist() if mat.size else [0.0] * len(chunks)

        scored = []
        for idx, c in enumerate(chunks):
            doc_title = docs.get(c.doc_id, "")
            v_sim = max(0.0, float(vec_sims[idx]))
            l_sim = _lexical_score(q_tokens, c.content, title=doc_title)
            scored.append((idx, c, doc_title, v_sim, l_sim))

        # RRF rank fusion + direct score blend
        by_vec = [x[0] for x in sorted(scored, key=lambda x: x[3], reverse=True)]
        by_lex = [x[0] for x in sorted(scored, key=lambda x: x[4], reverse=True)]
        vec_rank = {idx: r + 1 for r, idx in enumerate(by_vec)}
        lex_rank = {idx: r + 1 for r, idx in enumerate(by_lex)}

        results = []
        for idx, c, doc_title, v_sim, l_sim in scored:
            rrf = (1.0 / (20 + vec_rank[idx])) + (1.0 / (20 + lex_rank[idx]))
            # Calibrated confidence score in [0, 1]
            confidence = min(1.0, round(0.45 * v_sim + 0.55 * l_sim + (0.08 if rrf > 0.085 else 0.0), 4))
            results.append({
                "chunk_id": c.id,
                "kb_id": c.kb_id,
                "doc_id": c.doc_id,
                "doc_title": doc_title,
                "content": c.content,
                "modality": c.modality,
                "media_url": media_rel_url(c.media_path),
                "thumb_url": media_rel_url(c.thumb_path),
                "timestamp_label": c.timestamp_label,
                "metadata": c.metadata_json or {},
                "vector_score": round(v_sim, 4),
                "lexical_score": round(l_sim, 4),
                "score": confidence,
            })

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[: max(1, min(int(top_k or 5), 20))]
