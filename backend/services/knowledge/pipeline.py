"""6-stage Multimodal ETL Pipeline: Extract -> Clean -> Dedup -> Chunk -> Metadata -> Vectorize -> Store."""
from __future__ import annotations
import hashlib
import json
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from bs4 import BeautifulSoup
from pypdf import PdfReader

from backend.core.config import ASSETS_DIR, DATA_DIR
from backend.database.session import session_scope
from backend.models.tables import KnowledgeBase, KnowledgeChunk, KnowledgeDocument
from backend.services.viral.media_extractor import (
    extract_image_text,
    extract_video_content,
    find_ffmpeg,
)

EMBED_DIM = 384
_WORD_RE = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fa5]")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_STOPWORDS = {
    "的", "了", "在", "是", "和", "与", "或", "及", "对", "为", "这", "那", "有", "也",
    "可以", "支持", "使用", "进行", "一个", "我们", "你们", "用户", "系统", "内容",
    "the", "and", "for", "with", "that", "this", "from", "are", "you",
}


def media_rel_url(path_str: str) -> str:
    if not path_str:
        return ""
    try:
        p = Path(path_str)
        if not p.is_absolute():
            p = DATA_DIR / p
        rel = p.resolve().relative_to(DATA_DIR.resolve())
        return "/media/" + rel.as_posix()
    except Exception:
        return ""


def clean_text(raw: str) -> str:
    txt = (raw or "").replace("\r\n", "\n").replace("\r", "\n")
    txt = _CTRL_RE.sub("", txt)
    lines = []
    for ln in txt.splitlines():
        s = re.sub(r"[ \t\u3000]+", " ", ln).strip()
        if not s:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        lines.append(s)
    return "\n".join(lines).strip()


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chunk_text(text: str, chunk_size: int = 420, overlap: int = 64) -> list[str]:
    clean = (text or "").strip()
    if not clean:
        return []
    chunk_size = max(120, min(int(chunk_size or 420), 2000))
    overlap = max(0, min(int(overlap or 64), chunk_size // 2))

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", clean) if p.strip()]
    chunks: list[str] = []
    cur = ""

    def flush_cur():
        nonlocal cur
        if cur.strip():
            chunks.append(cur.strip())
        cur = ""

    for para in paragraphs:
        if len(para) > chunk_size:
            flush_cur()
            # Split long paragraph by sentences or fixed window with overlap
            sents = re.split(r"(?<=[。！？.!?\n])", para)
            buf = ""
            for s in sents:
                if not s:
                    continue
                if len(buf) + len(s) <= chunk_size:
                    buf += s
                else:
                    if buf.strip():
                        chunks.append(buf.strip())
                    if len(s) > chunk_size:
                        step = max(80, chunk_size - overlap)
                        for i in range(0, len(s), step):
                            sub = s[i : i + chunk_size].strip()
                            if sub:
                                chunks.append(sub)
                        buf = ""
                    else:
                        tail = buf[-overlap:] if overlap and len(buf) > overlap else ""
                        buf = (tail + s).strip()
            if buf.strip():
                chunks.append(buf.strip())
            continue

        cand = f"{cur}\n\n{para}".strip() if cur else para
        if len(cand) <= chunk_size:
            cur = cand
        else:
            flush_cur()
            if overlap and chunks:
                tail = chunks[-1][-overlap:]
                cur = f"{tail}\n{para}".strip() if len(tail) + len(para) <= chunk_size else para
            else:
                cur = para

    flush_cur()
    return chunks


def extract_metadata(text: str, title: str = "", modality: str = "text") -> dict[str, Any]:
    tokens = re.findall(r"[\u4e00-\u9fa5]{2,8}|[A-Za-z][A-Za-z0-9_\-]{2,20}", text or "")
    freq: dict[str, int] = {}
    for tok in tokens:
        tl = tok.lower()
        if tl in _STOPWORDS:
            continue
        freq[tok] = freq.get(tok, 0) + 1
    top_kw = [k for k, _ in sorted(freq.items(), key=lambda x: (-x[1], -len(x[0])))[:8]]
    ts_match = re.search(r"\b(\d{2}:\d{2})\b", text or "")
    return {
        "title": title,
        "modality": modality,
        "keywords": top_kw,
        "summary": (text or "").replace("\n", " ").strip()[:140],
        "timestamp_label": ts_match.group(1) if ts_match else "",
    }


def tokenize_for_embedding(text: str) -> list[str]:
    clean = (text or "").lower()
    raw_tokens = _WORD_RE.findall(clean)
    feats: list[str] = []
    cjk_buf: list[str] = []
    for tok in raw_tokens:
        if len(tok) == 1 and "\u4e00" <= tok <= "\u9fa5":
            cjk_buf.append(tok)
            feats.append(tok)
        else:
            if len(cjk_buf) >= 2:
                for i in range(len(cjk_buf) - 1):
                    feats.append(cjk_buf[i] + cjk_buf[i + 1])
            cjk_buf = []
            feats.append(tok)
            if len(tok) >= 4:
                for i in range(len(tok) - 2):
                    feats.append(f"g3:{tok[i:i+3]}")
    if len(cjk_buf) >= 2:
        for i in range(len(cjk_buf) - 1):
            feats.append(cjk_buf[i] + cjk_buf[i + 1])
    return feats


def embed_text_local(text: str) -> list[float]:
    """Deterministic 384-dim L2-normalized signed feature-hashing vector (word + CJK bigram + char 3-gram)."""
    vec = np.zeros(EMBED_DIM, dtype=np.float32)
    feats = tokenize_for_embedding(text)
    if not feats:
        return vec.tolist()
    for f in feats:
        h = hashlib.blake2b(f.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(h, "little")
        idx = val % EMBED_DIM
        sign = 1.0 if ((val >> 16) & 1) else -1.0
        weight = 1.6 if (len(f) >= 2 and not f.startswith("g3:")) else 0.8
        vec[idx] += sign * weight
    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec /= norm
    return [round(float(x), 6) for x in vec]


def embed_texts(texts: list[str]) -> list[list[float]]:
    return [embed_text_local(t) for t in texts]


def _make_video_poster(video_path: Path, out_jpg: Path) -> str:
    ff = find_ffmpeg()
    if not ff:
        return ""
    try:
        out_jpg.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [ff, "-y", "-ss", "0.5", "-i", str(video_path), "-vframes", "1", "-q:v", "3", str(out_jpg)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
        return str(out_jpg.relative_to(DATA_DIR)) if out_jpg.exists() else ""
    except Exception:
        return ""


def extract_from_url(url: str) -> tuple[str, str]:
    r = httpx.get(url, timeout=15.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer"]):
        tag.decompose()
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else url
    text = soup.get_text("\n")
    return title[:180], text


def extract_from_file(kb_id: int, file_path: Path, orig_name: str) -> dict[str, Any]:
    ext = file_path.suffix.lower()
    rel_media = str(file_path.resolve().relative_to(DATA_DIR.resolve()))

    if ext in (".txt", ".md", ".markdown", ".csv", ".json", ".log"):
        raw = file_path.read_text(encoding="utf-8", errors="replace")
        if ext == ".json":
            try:
                obj = json.loads(raw)
                raw = json.dumps(obj, ensure_ascii=False, indent=2)
            except Exception:
                pass
        return {"modality": "text", "source_type": "text", "raw_text": raw, "media_path": "", "thumb_path": ""}

    if ext == ".pdf":
        reader = PdfReader(str(file_path))
        pages = [p.extract_text() or "" for p in reader.pages]
        return {"modality": "text", "source_type": "pdf", "raw_text": "\n\n".join(pages), "media_path": rel_media, "thumb_path": ""}

    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        txt, method = extract_image_text(file_path, prefer_ocr=True)
        raw = f"[图片文档：{orig_name} | 识别方式：{method}]\n{txt}".strip()
        return {"modality": "image", "source_type": "image", "raw_text": raw, "media_path": rel_media, "thumb_path": rel_media}

    if ext in (".mp4", ".mov", ".mkv", ".webm", ".avi"):
        work_dir = ASSETS_DIR / "kb" / str(kb_id) / "video_extract" / file_path.stem
        work_dir.mkdir(parents=True, exist_ok=True)
        res = extract_video_content(file_path, work_dir)
        poster_rel = _make_video_poster(file_path, work_dir / "poster.jpg")
        if not poster_rel and res.get("keyframes"):
            first_url = res["keyframes"][0].get("url", "")
            if first_url.startswith("/media/"):
                poster_rel = first_url[len("/media/") :]
        parts = [f"[视频文档：{orig_name} | 时长：{res.get('duration_sec', 0)}s]"]
        if res.get("transcript"):
            parts.append("【语音口播转写】\n" + res["transcript"])
        if res.get("timeline_text"):
            parts.append("【画面关键帧与时间轴】\n" + res["timeline_text"])
        elif res.get("keyframes"):
            kf_lines = [f"[{k.get('timestamp', '00:00')}] {k.get('ocr_text', '')}" for k in res["keyframes"] if k.get("ocr_text")]
            if kf_lines:
                parts.append("【画面文字提取】\n" + "\n".join(kf_lines))
        return {
            "modality": "video",
            "source_type": "video",
            "raw_text": "\n\n".join(parts),
            "media_path": rel_media,
            "thumb_path": poster_rel,
        }

    raise ValueError(f"暂不支持的文件格式：{ext}")


def ingest_document(
    kb_id: int,
    title: str,
    raw_text: str,
    source_type: str = "text",
    modality: str = "text",
    source_uri: str = "",
    media_path: str = "",
    thumb_path: str = "",
) -> dict[str, Any]:
    """Run full 6-stage ETL on extracted content and persist KnowledgeDocument + KnowledgeChunks."""
    with session_scope() as db:
        kb = db.get(KnowledgeBase, kb_id)
        if not kb:
            raise ValueError("知识库不存在")
        chunk_size = kb.chunk_size or 420
        overlap = kb.chunk_overlap or 64

    cleaned = clean_text(raw_text)
    if not cleaned:
        raise ValueError("清洗后有效文本为空，无法入库")

    doc_hash = _sha256(f"{modality}:{cleaned}")

    with session_scope() as db:
        dup_doc = (
            db.query(KnowledgeDocument)
            .filter(KnowledgeDocument.kb_id == kb_id, KnowledgeDocument.content_hash == doc_hash, KnowledgeDocument.status == "indexed")
            .first()
        )
        if dup_doc:
            return {
                "status": "dedup_skipped",
                "document_id": dup_doc.id,
                "title": dup_doc.title,
                "chunks_added": 0,
                "pipeline_stats": {"dedup_skipped": True, "raw_chars": len(raw_text), "cleaned_chars": len(cleaned)},
            }

        raw_chunks = chunk_text(cleaned, chunk_size=chunk_size, overlap=overlap)
        existing_hashes = {
            h[0] for h in db.query(KnowledgeChunk.chunk_hash).filter(KnowledgeChunk.kb_id == kb_id).all()
        }

        deduped_chunks: list[tuple[str, str]] = []
        seen_local: set[str] = set()
        for ch in raw_chunks:
            ch_hash = _sha256(ch)
            if ch_hash in existing_hashes or ch_hash in seen_local:
                continue
            seen_local.add(ch_hash)
            deduped_chunks.append((ch, ch_hash))

        doc_meta = extract_metadata(cleaned, title=title, modality=modality)
        stats = {
            "raw_chars": len(raw_text),
            "cleaned_chars": len(cleaned),
            "total_chunks": len(raw_chunks),
            "dedup_removed": len(raw_chunks) - len(deduped_chunks),
            "indexed_chunks": len(deduped_chunks),
            "embedding_dim": EMBED_DIM,
        }

        doc = KnowledgeDocument(
            kb_id=kb_id,
            title=title[:200],
            source_type=source_type,
            modality=modality,
            source_uri=source_uri,
            content_hash=doc_hash,
            raw_text=raw_text[:40000],
            cleaned_text=cleaned[:40000],
            media_path=media_path,
            thumb_path=thumb_path,
            metadata_json=doc_meta,
            pipeline_stats_json=stats,
            status="indexed",
        )
        db.add(doc)
        db.flush()

        vectors = embed_texts([c[0] for c in deduped_chunks]) if deduped_chunks else []
        for idx, ((ch_txt, ch_hash), vec) in enumerate(zip(deduped_chunks, vectors)):
            c_meta = extract_metadata(ch_txt, title=title, modality=modality)
            db.add(
                KnowledgeChunk(
                    kb_id=kb_id,
                    doc_id=doc.id,
                    chunk_index=idx,
                    chunk_hash=ch_hash,
                    content=ch_txt,
                    modality=modality,
                    media_path=media_path,
                    thumb_path=thumb_path,
                    timestamp_label=c_meta.get("timestamp_label", ""),
                    metadata_json=c_meta,
                    embedding_json=vec,
                    token_count=len(ch_txt),
                )
            )

        kb = db.get(KnowledgeBase, kb_id)
        if kb:
            kb.doc_count = db.query(KnowledgeDocument).filter_by(kb_id=kb_id, status="indexed").count()
            kb.chunk_count = db.query(KnowledgeChunk).filter_by(kb_id=kb_id).count()

        return {
            "status": "indexed",
            "document_id": doc.id,
            "title": doc.title,
            "modality": modality,
            "media_url": media_rel_url(media_path),
            "thumb_url": media_rel_url(thumb_path),
            "chunks_added": len(deduped_chunks),
            "pipeline_stats": stats,
            "metadata": doc_meta,
        }


def save_uploaded_kb_file(kb_id: int, filename: str, data: bytes) -> Path:
    dest_dir = ASSETS_DIR / "kb" / str(kb_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(filename or "upload.bin").suffix.lower() or ".bin"
    dest = dest_dir / f"{uuid.uuid4().hex[:12]}{ext}"
    dest.write_bytes(data)
    return dest
