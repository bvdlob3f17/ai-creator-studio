"""API router for Multimodal RAG Knowledge Bases, Vector Search & Fine-Tuning Dataset Export."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.core.config import to_bj_iso
from backend.database.session import get_db
from backend.models.tables import KnowledgeBase, KnowledgeChunk, KnowledgeDocument
from backend.services.knowledge import finetune, pipeline, retriever

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


def _kb_dict(kb: KnowledgeBase) -> dict:
    return {
        "id": kb.id,
        "name": kb.name,
        "description": kb.description,
        "embedding_model": kb.embedding_model,
        "chunk_size": kb.chunk_size,
        "chunk_overlap": kb.chunk_overlap,
        "attach_to_agent": bool(kb.attach_to_agent),
        "attach_to_cs": bool(kb.attach_to_cs),
        "doc_count": kb.doc_count,
        "chunk_count": kb.chunk_count,
        "created_at": to_bj_iso(kb.created_at),
        "updated_at": to_bj_iso(kb.updated_at),
    }


def _doc_dict(d: KnowledgeDocument) -> dict:
    return {
        "id": d.id,
        "kb_id": d.kb_id,
        "title": d.title,
        "source_type": d.source_type,
        "modality": d.modality,
        "source_uri": d.source_uri,
        "media_url": pipeline.media_rel_url(d.media_path),
        "thumb_url": pipeline.media_rel_url(d.thumb_path),
        "metadata": d.metadata_json or {},
        "pipeline_stats": d.pipeline_stats_json or {},
        "status": d.status,
        "error": d.error,
        "cleaned_preview": (d.cleaned_text or "")[:240],
        "created_at": to_bj_iso(d.created_at),
    }


@router.get("/bases")
def list_bases(db: Session = Depends(get_db)):
    rows = db.query(KnowledgeBase).order_by(KnowledgeBase.id.desc()).all()
    return {"items": [_kb_dict(r) for r in rows]}


class KbCreate(BaseModel):
    name: str
    description: str = ""
    chunk_size: int = 420
    chunk_overlap: int = 64
    attach_to_agent: bool = True
    attach_to_cs: bool = True


@router.post("/bases")
def create_base(req: KbCreate, db: Session = Depends(get_db)):
    name = (req.name or "").strip()
    if not name:
        raise HTTPException(422, "知识库名称不能为空")
    kb = KnowledgeBase(
        name=name[:120],
        description=req.description,
        chunk_size=max(120, min(req.chunk_size, 2000)),
        chunk_overlap=max(0, min(req.chunk_overlap, 400)),
        attach_to_agent=req.attach_to_agent,
        attach_to_cs=req.attach_to_cs,
    )
    db.add(kb)
    db.commit()
    db.refresh(kb)
    return _kb_dict(kb)


class KbPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    attach_to_agent: bool | None = None
    attach_to_cs: bool | None = None


@router.patch("/bases/{kb_id}")
def patch_base(kb_id: int, req: KbPatch, db: Session = Depends(get_db)):
    kb = db.get(KnowledgeBase, kb_id)
    if not kb:
        raise HTTPException(404, "知识库不存在")
    for k, v in req.model_dump(exclude_unset=True).items():
        setattr(kb, k, v)
    db.commit()
    db.refresh(kb)
    return _kb_dict(kb)


@router.delete("/bases/{kb_id}")
def delete_base(kb_id: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除知识库需要 confirm=true")
    kb = db.get(KnowledgeBase, kb_id)
    if not kb:
        raise HTTPException(404, "知识库不存在")
    db.delete(kb)
    db.commit()
    return {"ok": True}


@router.get("/bases/{kb_id}/documents")
def list_documents(kb_id: int, db: Session = Depends(get_db)):
    rows = db.query(KnowledgeDocument).filter_by(kb_id=kb_id).order_by(KnowledgeDocument.id.desc()).all()
    return {"items": [_doc_dict(d) for d in rows]}


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除文档需要 confirm=true")
    d = db.get(KnowledgeDocument, doc_id)
    if not d:
        raise HTTPException(404, "文档不存在")
    kb_id = d.kb_id
    db.delete(d)
    db.flush()
    kb = db.get(KnowledgeBase, kb_id)
    if kb:
        kb.doc_count = db.query(KnowledgeDocument).filter_by(kb_id=kb_id, status="indexed").count()
        kb.chunk_count = db.query(KnowledgeChunk).filter_by(kb_id=kb_id).count()
    db.commit()
    return {"ok": True}


class TextIngestReq(BaseModel):
    title: str = ""
    text: str = ""
    url: str = ""


@router.post("/bases/{kb_id}/ingest/text")
def ingest_text_or_url(kb_id: int, req: TextIngestReq):
    title = (req.title or "").strip()
    raw_text = (req.text or "").strip()
    source_type = "text"
    source_uri = ""
    if req.url and req.url.strip().startswith(("http://", "https://")):
        source_type = "url"
        source_uri = req.url.strip()
        try:
            u_title, u_text = pipeline.extract_from_url(source_uri)
            title = title or u_title
            raw_text = u_text
        except Exception as exc:
            raise HTTPException(400, f"网页抓取失败：{str(exc)[:180]}")
    if not raw_text:
        raise HTTPException(422, "请输入文本内容或有效 URL")
    try:
        return pipeline.ingest_document(
            kb_id=kb_id,
            title=title or raw_text.splitlines()[0][:48],
            raw_text=raw_text,
            source_type=source_type,
            modality="text",
            source_uri=source_uri,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/bases/{kb_id}/ingest/file")
async def ingest_file(kb_id: int, file: UploadFile = File(...), title: str = Form("")):
    data = await file.read()
    if not data:
        raise HTTPException(422, "上传文件为空")
    saved = pipeline.save_uploaded_kb_file(kb_id, file.filename or "upload.txt", data)
    try:
        ext_res = pipeline.extract_from_file(kb_id, saved, file.filename or saved.name)
        return pipeline.ingest_document(
            kb_id=kb_id,
            title=(title or file.filename or saved.name)[:200],
            raw_text=ext_res["raw_text"],
            source_type=ext_res["source_type"],
            modality=ext_res["modality"],
            media_path=ext_res.get("media_path", ""),
            thumb_path=ext_res.get("thumb_path", ""),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/bases/{kb_id}/chunks")
def list_chunks(kb_id: int, doc_id: int | None = None, limit: int = 80, db: Session = Depends(get_db)):
    q = db.query(KnowledgeChunk).filter(KnowledgeChunk.kb_id == kb_id)
    if doc_id:
        q = q.filter(KnowledgeChunk.doc_id == doc_id)
    rows = q.order_by(KnowledgeChunk.id.desc()).limit(max(1, min(limit, 200))).all()
    return {
        "items": [
            {
                "id": c.id,
                "doc_id": c.doc_id,
                "chunk_index": c.chunk_index,
                "content": c.content,
                "modality": c.modality,
                "media_url": pipeline.media_rel_url(c.media_path),
                "thumb_url": pipeline.media_rel_url(c.thumb_path),
                "timestamp_label": c.timestamp_label,
                "metadata": c.metadata_json or {},
                "embedding_dim": len(c.embedding_json or []),
                "token_count": c.token_count,
            }
            for c in rows
        ]
    }


class SearchReq(BaseModel):
    query: str
    kb_ids: list[int] | None = None
    top_k: int = 5
    modality: str = ""


@router.post("/search")
def search_kb(req: SearchReq):
    hits = retriever.search_knowledge(req.query, kb_ids=req.kb_ids, top_k=req.top_k, modality=req.modality)
    return {"items": hits, "count": len(hits)}


class FinetuneExportReq(BaseModel):
    format: str = "alpaca"
    limit: int = 500
    download: bool = False


@router.post("/bases/{kb_id}/export-finetune")
def export_finetune(kb_id: int, req: FinetuneExportReq):
    res = finetune.export_finetune_dataset(kb_id, fmt=req.format, limit=req.limit)
    if req.download:
        return Response(
            content=res["jsonl"],
            media_type="application/x-ndjson",
            headers={"Content-Disposition": f'attachment; filename="kb_{kb_id}_{res["format"]}.jsonl"'},
        )
    return res
