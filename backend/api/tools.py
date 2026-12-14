"""API router for AI Tools, MCP Servers & Agent Skills Hub."""
from __future__ import annotations
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.core.config import to_bj_iso
from backend.database.session import get_db
from backend.models.tables import AiExtension
from backend.services.tools import hub

router = APIRouter(prefix="/api/tools", tags=["tools"])


def _ext_dict(e: AiExtension) -> dict:
    return {
        "id": e.id,
        "slug": e.slug,
        "name": e.name,
        "ext_type": e.ext_type,
        "transport": e.transport,
        "description": e.description,
        "command": e.command,
        "args": e.args_json or [],
        "env": {k: ("****" if v else "") for k, v in (e.env_json or {}).items()},
        "endpoint_url": e.endpoint_url,
        "headers": {k: ("****" if "auth" in k.lower() or "key" in k.lower() else v) for k, v in (e.headers_json or {}).items()},
        "skill_markdown": e.skill_markdown,
        "tags": e.tags_json or [],
        "enabled": bool(e.enabled),
        "attach_to_agent": bool(e.attach_to_agent),
        "attach_to_cs": bool(e.attach_to_cs),
        "last_test_ok": e.last_test_ok,
        "last_test_msg": e.last_test_msg,
        "call_count": e.call_count,
        "created_at": to_bj_iso(e.created_at),
        "updated_at": to_bj_iso(e.updated_at),
    }


def _make_slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-") or "ext"
    return f"{base[:40]}-{uuid.uuid4().hex[:6]}"


@router.get("/templates")
def list_templates():
    return {"items": hub.EXTENSION_TEMPLATES}


@router.get("")
def list_extensions(ext_type: str = "", q: str = "", db: Session = Depends(get_db)):
    hub.ensure_default_extensions(db)
    db.commit()
    query = db.query(AiExtension)
    if ext_type and ext_type != "all":
        query = query.filter(AiExtension.ext_type == ext_type)
    rows = query.order_by(AiExtension.id.desc()).all()
    qn = (q or "").strip().lower()
    if qn:
        rows = [
            r for r in rows
            if qn in f"{r.name} {r.description} {r.slug} {' '.join(r.tags_json or [])}".lower()
        ]
    return {"items": [_ext_dict(r) for r in rows]}


class ExtensionCreate(BaseModel):
    name: str
    slug: str = ""
    ext_type: str = "mcp"
    transport: str = "stdio"
    description: str = ""
    command: str = ""
    args: list[str] = Field(default_factory=list)
    env: dict = Field(default_factory=dict)
    endpoint_url: str = ""
    headers: dict = Field(default_factory=dict)
    skill_markdown: str = ""
    tags: list[str] = Field(default_factory=list)
    enabled: bool = True
    attach_to_agent: bool = True
    attach_to_cs: bool = False


@router.post("")
def create_extension(req: ExtensionCreate, db: Session = Depends(get_db)):
    name = (req.name or "").strip()
    if not name:
        raise HTTPException(422, "扩展名称不能为空")
    slug = (req.slug or "").strip() or _make_slug(name)
    if db.query(AiExtension).filter(AiExtension.slug == slug).first():
        slug = _make_slug(name)
    row = AiExtension(
        slug=slug,
        name=name[:120],
        ext_type=req.ext_type,
        transport=req.transport,
        description=req.description,
        command=req.command,
        args_json=req.args,
        env_json=req.env,
        endpoint_url=req.endpoint_url,
        headers_json=req.headers,
        skill_markdown=req.skill_markdown,
        tags_json=req.tags,
        enabled=req.enabled,
        attach_to_agent=req.attach_to_agent,
        attach_to_cs=req.attach_to_cs,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _ext_dict(row)


@router.post("/install-template/{slug}")
def install_template(slug: str, db: Session = Depends(get_db)):
    tpl = next((t for t in hub.EXTENSION_TEMPLATES if t["slug"] == slug), None)
    if not tpl:
        raise HTTPException(404, "未找到对应模板")
    existing = db.query(AiExtension).filter(AiExtension.slug == slug).first()
    if existing:
        existing.enabled = True
        db.commit()
        return {"installed": True, "already_existed": True, "item": _ext_dict(existing)}

    row = AiExtension(
        slug=tpl["slug"],
        name=tpl["name"],
        ext_type=tpl["ext_type"],
        transport=tpl["transport"],
        description=tpl["description"],
        command=tpl.get("command", ""),
        args_json=tpl.get("args", []),
        env_json=tpl.get("env", {}),
        endpoint_url=tpl.get("endpoint_url", ""),
        headers_json=tpl.get("headers", {}),
        skill_markdown=tpl.get("skill_markdown", ""),
        tags_json=tpl.get("tags", []),
        enabled=True,
        attach_to_agent=tpl.get("attach_to_agent", True),
        attach_to_cs=tpl.get("attach_to_cs", False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"installed": True, "already_existed": False, "item": _ext_dict(row)}


@router.post("/import-skill-file")
async def import_skill_file(
    file: UploadFile = File(...),
    name: str = Form(""),
    attach_to_agent: bool = Form(True),
    attach_to_cs: bool = Form(False),
    db: Session = Depends(get_db),
):
    raw = (await file.read()).decode("utf-8", errors="replace").strip()
    if not raw:
        raise HTTPException(422, "导入的 Skill 文件为空")
    first_h = next((ln.lstrip("# ").strip() for ln in raw.splitlines() if ln.strip().startswith("#")), "")
    final_name = (name or first_h or file.filename or "导入 Skill")[:120]
    row = AiExtension(
        slug=_make_slug(final_name),
        name=final_name,
        ext_type="skill",
        transport="markdown",
        description=f"从文件 {file.filename} 导入的 Agent Skill 规范",
        skill_markdown=raw,
        tags_json=["Skill", "导入"],
        enabled=True,
        attach_to_agent=attach_to_agent,
        attach_to_cs=attach_to_cs,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _ext_dict(row)


class ExtensionPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    command: str | None = None
    args: list[str] | None = None
    endpoint_url: str | None = None
    skill_markdown: str | None = None
    enabled: bool | None = None
    attach_to_agent: bool | None = None
    attach_to_cs: bool | None = None


@router.patch("/{ext_id}")
def patch_extension(ext_id: int, req: ExtensionPatch, db: Session = Depends(get_db)):
    row = db.get(AiExtension, ext_id)
    if not row:
        raise HTTPException(404, "扩展不存在")
    data = req.model_dump(exclude_unset=True)
    if "args" in data:
        row.args_json = data.pop("args")
    for k, v in data.items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return _ext_dict(row)


@router.delete("/{ext_id}")
def delete_extension(ext_id: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除扩展需要 confirm=true")
    row = db.get(AiExtension, ext_id)
    if not row:
        raise HTTPException(404, "扩展不存在")
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.post("/{ext_id}/test")
def test_extension_endpoint(ext_id: int, db: Session = Depends(get_db)):
    row = db.get(AiExtension, ext_id)
    if not row:
        raise HTTPException(404, "扩展不存在")
    ok, msg = hub.test_extension(row)
    row.last_test_ok = ok
    row.last_test_msg = msg
    db.commit()
    return {"ok": ok, "message": msg, "item": _ext_dict(row)}
