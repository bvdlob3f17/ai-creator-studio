"""Clean Knowledge Base chunks into standard SFT Fine-Tuning JSONL datasets (Alpaca / ShareGPT / Multimodal LLaVA)."""
from __future__ import annotations
import json
from typing import Any

from backend.database.session import session_scope
from backend.models.tables import KnowledgeChunk, KnowledgeDocument
from backend.services.knowledge.pipeline import media_rel_url


def export_finetune_dataset(kb_id: int, fmt: str = "alpaca", limit: int = 500) -> dict[str, Any]:
    fmt = (fmt or "alpaca").lower()
    if fmt not in ("alpaca", "sharegpt", "multimodal_llava"):
        fmt = "alpaca"

    with session_scope() as db:
        chunks = (
            db.query(KnowledgeChunk)
            .filter(KnowledgeChunk.kb_id == kb_id)
            .order_by(KnowledgeChunk.doc_id.asc(), KnowledgeChunk.chunk_index.asc())
            .limit(max(1, min(int(limit or 500), 5000)))
            .all()
        )
        doc_ids = {c.doc_id for c in chunks}
        docs = {
            d.id: d.title
            for d in db.query(KnowledgeDocument).filter(KnowledgeDocument.id.in_(doc_ids)).all()
        }

        records: list[dict[str, Any]] = []
        for c in chunks:
            title = docs.get(c.doc_id, "知识片段")
            meta = c.metadata_json or {}
            kws = "、".join((meta.get("keywords") or [])[:4])
            question = f"请根据资料《{title}》说明「{kws or title}」的核心内容与操作要点。"
            answer = c.content.strip()
            media_url = media_rel_url(c.media_path)

            if fmt == "alpaca":
                records.append({
                    "instruction": question,
                    "input": f"模态：{c.modality}；来源：{title}",
                    "output": answer,
                })
            elif fmt == "sharegpt":
                records.append({
                    "conversations": [
                        {"from": "system", "value": "你是基于企业知识库的专业 AI 助手，请严格依据知识库内容准确回答。"},
                        {"from": "human", "value": question},
                        {"from": "gpt", "value": answer},
                    ]
                })
            else:
                rec: dict[str, Any] = {
                    "id": f"kb_{kb_id}_chunk_{c.id}",
                    "conversations": [
                        {"from": "human", "value": f"<image>\n{question}" if c.modality == "image" else question},
                        {"from": "gpt", "value": answer},
                    ],
                }
                if media_url:
                    rec["media"] = media_url
                    rec["modality"] = c.modality
                records.append(rec)

        jsonl = "\n".join(json.dumps(r, ensure_ascii=False) for r in records)
        return {
            "format": fmt,
            "count": len(records),
            "preview": records[:5],
            "jsonl": jsonl,
        }
