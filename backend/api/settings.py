from __future__ import annotations
import os
import uuid
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.core.config import mask_secret, now_utc, to_bj_iso
from backend.database.session import get_db
from backend.models.tables import AppSetting, ModelConfig, Source, ContentTemplate
from backend.providers import llm_provider as llm, image_provider as imgp
from backend.workflows import scheduler as sch

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/kv/{key}")
def get_kv(key: str, db: Session = Depends(get_db)):
    if key not in ("persona", "publishing", "system"):
        raise HTTPException(404)
    r = db.get(AppSetting, key)
    return r.value if r else {}


@router.put("/kv/{key}")
def put_kv(key: str, value: dict, db: Session = Depends(get_db)):
    if key not in ("persona", "publishing", "system"):
        raise HTTPException(404)
    r = db.get(AppSetting, key)
    if not r:
        r = AppSetting(key=key, value={})
        db.add(r)
    r.value = {**(r.value or {}), **value}
    db.commit()
    return r.value


def model_dict(c: ModelConfig) -> dict:
    key = llm.resolve_key(c)
    is_cli = c.provider in ("claude_cli", "codex_cli", "custom_cli")
    cli_ok = False
    if is_cli:
        from backend.providers import cli_agent
        cli_ok = bool(cli_agent.find_cli(c.provider, c.base_url))
    return {"id": c.id, "name": c.name, "kind": c.kind, "provider": c.provider, "base_url": c.base_url, "model": c.model, "api_key_env": c.api_key_env,
            "key_configured": cli_ok if is_cli else (bool(key) or c.provider in ("comfyui", "playwright")), "key_masked": "本地 CLI" if is_cli else mask_secret(key),
            "key_source": "cli" if is_cli else ("local" if c.api_key_local else ("env" if key else "none")),
            "is_default": c.is_default, "enabled": c.enabled, "last_test_at": to_bj_iso(c.last_test_at), "last_test_ok": c.last_test_ok, "last_test_msg": c.last_test_msg,
            "call_count": c.call_count, "error_count": c.error_count, "last_error": c.last_error, "extra": c.extra or {}}


@router.get("/models")
def models(db: Session = Depends(get_db)):
    return [model_dict(c) for c in db.query(ModelConfig).order_by(ModelConfig.kind, ModelConfig.id).all()]


class ModelIn(BaseModel):
    name: str | None = None
    kind: str | None = None
    provider: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key_env: str | None = None
    api_key: str | None = None  # stored locally in SQLite (gitignored); never returned
    is_default: bool | None = None
    enabled: bool | None = None


@router.post("/models")
def add_model(req: ModelIn, db: Session = Depends(get_db)):
    if not (req.name and req.kind and req.provider):
        raise HTTPException(422, "name/kind/provider 必填")
    c = ModelConfig(name=req.name, kind=req.kind, provider=req.provider, base_url=req.base_url or "", model=req.model or "", api_key_env=req.api_key_env or "", api_key_local=req.api_key or "", enabled=req.enabled is not False)
    db.add(c)
    db.commit()
    return model_dict(c)


@router.patch("/models/{mid}")
def patch_model(mid: int, req: ModelIn, db: Session = Depends(get_db)):
    c = db.get(ModelConfig, mid)
    if not c:
        raise HTTPException(404)
    data = req.model_dump(exclude_unset=True)
    if "api_key" in data:
        k = data.pop("api_key")
        if k is not None:
            c.api_key_local = k.strip()
            llm.clear_auth_failure(mid)
    for k, v in data.items():
        setattr(c, k, v)
    if data.get("is_default"):
        for o in db.query(ModelConfig).filter(ModelConfig.kind == c.kind, ModelConfig.id != mid).all():
            o.is_default = False
        c.enabled = True
    db.commit()
    return model_dict(c)


@router.delete("/models/{mid}")
def del_model(mid: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除需要确认")
    c = db.get(ModelConfig, mid)
    if c:
        db.delete(c)
        db.commit()
    return {"ok": True}


@router.post("/models/{mid}/test")
def test_model(mid: int, db: Session = Depends(get_db)):
    c = db.get(ModelConfig, mid)
    if not c:
        raise HTTPException(404)
    kind, prov, base, key_name = c.kind, c.provider, c.base_url, c.api_key_env
    if kind == "llm":
        ok, msg = llm.test_llm(mid)
    elif kind == "image":
        ok, msg = imgp.test_image(mid)
    elif kind == "search":
        ok, msg = _test_search(c)
    elif prov == "playwright":
        ok, msg = _test_playwright()
    else:
        ok, msg = False, "该类型暂无测试"
    db.expire_all()
    c = db.get(ModelConfig, mid)
    c.last_test_at, c.last_test_ok, c.last_test_msg = now_utc(), ok, msg
    db.commit()
    return {"ok": ok, "message": msg}


def _test_search(c: ModelConfig):
    import httpx
    key = llm.resolve_key(c)
    try:
        if c.provider == "tavily":
            if not key:
                return False, "缺少 TAVILY_API_KEY"
            r = httpx.post("https://api.tavily.com/search", json={"api_key": key, "query": "AI", "max_results": 1}, timeout=20)
            return r.status_code == 200, "Tavily 可用" if r.status_code == 200 else f"HTTP {r.status_code}"
        if c.provider == "github":
            h = {"Authorization": f"Bearer {key}"} if key else {}
            r = httpx.get("https://api.github.com/rate_limit", headers=h, timeout=15)
            if r.status_code in (401, 403) and key:
                return False, f"GitHub Token 被拒绝（HTTP {r.status_code}），采集时将自动退回匿名访问（限额较低）"
            lim = r.json().get("resources", {}).get("core", {})
            return r.status_code == 200, f"GitHub 可用，剩余额度 {lim.get('remaining')}/{lim.get('limit')}" + ("（已认证）" if key else "（匿名）")
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:120]}"
    return False, "未知搜索服务"


def _test_playwright():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
                try:
                    b = pw.chromium.launch(**kw)
                    b.close()
                    return True, f"Playwright 可启动浏览器（{kw.get('channel', 'bundled chromium')}）"
                except Exception:
                    continue
        return False, "未能启动任何浏览器"
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:120]}"


@router.get("/sources")
def sources(db: Session = Depends(get_db)):
    return [{"id": s.id, "key": s.key, "name": s.name, "type": s.type, "url": s.url, "is_official": s.is_official, "enabled": s.enabled, "config": s.config, "last_status": s.last_status,
             "last_error": s.last_error, "last_count": s.last_count, "last_fetch_at": to_bj_iso(s.last_fetch_at)} for s in db.query(Source).order_by(Source.id).all()]


class SourceIn(BaseModel):
    name: str | None = None
    type: str | None = None
    url: str | None = None
    is_official: bool | None = None
    enabled: bool | None = None
    config: dict | None = None


@router.post("/sources")
def add_source(req: SourceIn, db: Session = Depends(get_db)):
    if not (req.name and req.type and req.url):
        raise HTTPException(422, "name/type/url 必填")
    if req.type not in ("rss", "hackernews", "github", "github_trending", "arxiv", "tavily"):
        raise HTTPException(422, "不支持的类型")
    key = f"custom_{abs(hash(req.url)) % 10**8}"
    s = Source(key=key, name=req.name, type=req.type, url=req.url, is_official=bool(req.is_official), config=req.config or {}, enabled=True)
    db.add(s)
    db.commit()
    return {"id": s.id}


@router.patch("/sources/{sid}")
def patch_source(sid: int, req: SourceIn, db: Session = Depends(get_db)):
    s = db.get(Source, sid)
    if not s:
        raise HTTPException(404)
    for k, v in req.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/sources/{sid}")
def del_source(sid: int, confirm: bool = False, db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "删除需要确认")
    s = db.get(Source, sid)
    if s:
        db.delete(s)
        db.commit()
    return {"ok": True}


@router.get("/templates")
def templates(db: Session = Depends(get_db)):
    from backend.services.writing.template_library import template_dict
    rows = db.query(ContentTemplate).order_by(ContentTemplate.kind.desc(), ContentTemplate.id.asc()).all()
    return [template_dict(t) for t in rows]


@router.get("/templates/{tid}")
def get_template(tid: int, db: Session = Depends(get_db)):
    from backend.services.writing.template_library import template_dict
    t = db.get(ContentTemplate, tid)
    if not t:
        raise HTTPException(404, "模板不存在")
    return template_dict(t)


class TemplateCreateIn(BaseModel):
    kind: str = "writing"
    name: str
    description: str = ""
    config: dict = {}


@router.post("/templates")
def create_template(req: TemplateCreateIn, db: Session = Depends(get_db)):
    from backend.services.writing.template_library import default_config_for, template_dict
    if req.kind not in ("writing", "visual"):
        raise HTTPException(422, "kind 必须是 writing 或 visual")
    name = (req.name or "").strip()
    if not name:
        raise HTTPException(422, "模板名称不能为空")
    key = f"custom_{uuid.uuid4().hex[:8]}"
    base = default_config_for(req.kind, "news_flash" if req.kind == "writing" else "memo_note")
    base.update(req.config or {})
    base["is_builtin"] = False
    base["customized"] = True
    t = ContentTemplate(key=key, kind=req.kind, name=name[:64], description=req.description.strip(), config=base)
    db.add(t)
    db.commit()
    db.refresh(t)
    return template_dict(t)


class TemplatePatchIn(BaseModel):
    name: str | None = None
    description: str | None = None
    config: dict | None = None


@router.patch("/templates/{tid}")
def patch_template(tid: int, req: TemplatePatchIn, db: Session = Depends(get_db)):
    from backend.services.writing.template_library import ensure_template_config, template_dict
    t = db.get(ContentTemplate, tid)
    if not t:
        raise HTTPException(404, "模板不存在")
    if req.name is not None and req.name.strip():
        t.name = req.name.strip()[:64]
    if req.description is not None:
        t.description = req.description.strip()
    if req.config is not None:
        merged = ensure_template_config(t)
        merged.update(req.config)
        merged["customized"] = True
        t.config = merged
    db.commit()
    db.refresh(t)
    return template_dict(t)


@router.post("/templates/{tid}/reset")
def reset_template(tid: int, db: Session = Depends(get_db)):
    from backend.services.writing.template_library import default_config_for, template_dict
    t = db.get(ContentTemplate, tid)
    if not t:
        raise HTTPException(404, "模板不存在")
    cfg = default_config_for(t.kind, t.key)
    cfg["customized"] = False
    t.config = cfg
    db.commit()
    db.refresh(t)
    return template_dict(t)


@router.delete("/templates/{tid}")
def delete_template(tid: int, db: Session = Depends(get_db)):
    from backend.services.writing.template_library import template_dict
    t = db.get(ContentTemplate, tid)
    if not t:
        raise HTTPException(404, "模板不存在")
    if template_dict(t)["is_builtin"]:
        raise HTTPException(400, "内置模板不支持删除，可使用「恢复默认」")
    db.delete(t)
    db.commit()
    return {"ok": True}


class TemplateOptimizeIn(BaseModel):
    goal: str = ""


@router.post("/templates/{tid}/optimize")
def optimize_template_ep(tid: int, req: TemplateOptimizeIn):
    from backend.services.writing.template_library import optimize_template
    try:
        return optimize_template(tid, goal=req.goal)
    except KeyError:
        raise HTTPException(404, "模板不存在")


class TemplateUseIn(BaseModel):
    topic_input: str = ""
    use_ai: bool = False
    article_id: int | None = None


@router.post("/templates/{tid}/use")
def use_template_ep(tid: int, req: TemplateUseIn):
    from backend.services.writing.template_library import create_work_from_template
    try:
        return create_work_from_template(tid, topic_input=req.topic_input, use_ai=req.use_ai, article_id=req.article_id)
    except KeyError:
        raise HTTPException(404, "模板或作品不存在")


@router.get("/templates/{tid}/preview-html")
def preview_template_html(tid: int, slide: str = "cover", db: Session = Depends(get_db)):
    from backend.services.writing.template_library import render_template_preview
    t = db.get(ContentTemplate, tid)
    if not t:
        raise HTTPException(404, "模板不存在")
    return HTMLResponse(render_template_preview(t, slide_kind=slide))


@router.get("/env-status")
def env_status():
    names = ["GLM_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "TAVILY_API_KEY", "GITHUB_PERSONAL_ACCESS_TOKEN", "COMFYUI_BASE_URL"]
    return {n: bool(os.environ.get(n)) for n in names}
