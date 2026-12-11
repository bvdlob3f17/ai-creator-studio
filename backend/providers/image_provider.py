"""Image-generation providers (backgrounds / visual material only — Chinese text is typeset by the renderer)."""
from __future__ import annotations
import base64
import json
import time
import uuid
from pathlib import Path

import httpx

from backend.core.config import ASSETS_DIR, redact
from backend.database.session import session_scope
from backend.models.tables import ModelConfig
from backend.providers.llm_provider import resolve_key


class ImageProviderError(Exception):
    pass


def get_image_config(cfg_id: int | None = None) -> dict | None:
    with session_scope() as db:
        c = db.get(ModelConfig, cfg_id) if cfg_id else None
        if c is None:
            q = db.query(ModelConfig).filter_by(kind="image", enabled=True)
            c = q.filter_by(is_default=True).first() or q.first()
        if c is None:
            return None
        return dict(id=c.id, name=c.name, provider=c.provider, base_url=c.base_url, model=c.model, key=resolve_key(c), extra=c.extra or {})


def _bump(cfg_id: int, ok: bool, err: str = ""):
    with session_scope() as db:
        c = db.get(ModelConfig, cfg_id)
        if c:
            c.call_count += 1
            if not ok:
                c.error_count += 1
                c.last_error = redact(err)[:500]


def _save(data: bytes, ext: str = "png") -> str:
    d = ASSETS_DIR / "generated"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"bg_{uuid.uuid4().hex[:10]}.{ext}"
    p.write_bytes(data)
    return str(p)


def _download(url: str) -> bytes:
    r = httpx.get(url, timeout=90, follow_redirects=True)
    r.raise_for_status()
    return r.content


def generate_background(prompt: str, cfg: dict | None = None) -> tuple[str, str]:
    """Returns (file_path, provider_name). Raises ImageProviderError."""
    cfg = cfg or get_image_config()
    if not cfg:
        raise ImageProviderError("未配置图像生成服务")
    prov = cfg["provider"]
    try:
        if prov in ("openai_image", "zhipu_image"):
            if not cfg["key"]:
                raise ImageProviderError(f"「{cfg['name']}」缺少 API Key")
            body: dict = {"model": cfg["model"], "prompt": prompt}
            if prov == "zhipu_image":
                body["size"] = "864x1152"
            else:
                body["size"] = "1024x1536" if "gpt-image" in cfg["model"] else "1024x1792"
                body["n"] = 1
            r = httpx.post(cfg["base_url"].rstrip("/") + "/images/generations", json=body, headers={"Authorization": f"Bearer {cfg['key']}"}, timeout=180)
            if r.status_code >= 400:
                raise ImageProviderError(f"HTTP {r.status_code}: {redact(r.text[:250])}")
            d = r.json()["data"][0]
            data = base64.b64decode(d["b64_json"]) if d.get("b64_json") else _download(d["url"])
            _bump(cfg["id"], True)
            return _save(data), cfg["name"]
        if prov == "comfyui":
            return _comfy(prompt, cfg), cfg["name"]
        raise ImageProviderError(f"不支持的图像服务类型：{prov}")
    except ImageProviderError as e:
        _bump(cfg["id"], False, str(e))
        raise
    except Exception as e:
        _bump(cfg["id"], False, str(e))
        raise ImageProviderError(f"{type(e).__name__}: {redact(str(e))[:250]}")


def _comfy(prompt: str, cfg: dict) -> str:
    base = cfg["base_url"].rstrip("/")
    ckpt = cfg["model"] or (cfg.get("extra") or {}).get("checkpoint", "")
    if not ckpt:
        raise ImageProviderError("ComfyUI 需要在『模型』字段填写 checkpoint 文件名")
    wf = {
        "3": {"class_type": "KSampler", "inputs": {"seed": int(time.time()) % 10**9, "steps": 24, "cfg": 7, "sampler_name": "euler", "scheduler": "normal", "denoise": 1, "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 768, "height": 1024, "batch_size": 1}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "text, letters, watermark, logo, low quality, blurry", "clip": ["4", 1]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "acs", "images": ["8", 0]}},
    }
    r = httpx.post(base + "/prompt", json={"prompt": wf}, timeout=30)
    if r.status_code != 200:
        raise ImageProviderError(f"ComfyUI 拒绝任务：{r.text[:200]}")
    pid = r.json()["prompt_id"]
    for _ in range(120):
        time.sleep(2)
        h = httpx.get(f"{base}/history/{pid}", timeout=15).json()
        if pid in h:
            for out in h[pid]["outputs"].values():
                for im in out.get("images", []):
                    img = httpx.get(f"{base}/view", params={"filename": im["filename"], "subfolder": im.get("subfolder", ""), "type": im.get("type", "output")}, timeout=30)
                    _bump(cfg["id"], True)
                    return _save(img.content)
            break
    raise ImageProviderError("ComfyUI 超时或无输出")


def test_image(cfg_id: int) -> tuple[bool, str]:
    cfg = get_image_config(cfg_id)
    if not cfg:
        return False, "配置不存在"
    if cfg["provider"] == "comfyui":
        try:
            r = httpx.get(cfg["base_url"].rstrip("/") + "/system_stats", timeout=8)
            return r.status_code == 200, "ComfyUI 可连接" if r.status_code == 200 else f"HTTP {r.status_code}"
        except Exception as e:
            return False, f"无法连接 ComfyUI：{type(e).__name__}"
    if not cfg["key"]:
        return False, "缺少 API Key（设置环境变量或在本页填写）"
    # lightweight auth probe: models list when available
    try:
        r = httpx.get(cfg["base_url"].rstrip("/") + "/models", headers={"Authorization": f"Bearer {cfg['key']}"}, timeout=15)
        if r.status_code in (401, 403):
            return False, f"认证失败 HTTP {r.status_code}（API Key 无效或无权限）"
        return True, f"服务可达（HTTP {r.status_code}）；未实际生图以避免计费"
    except Exception as e:
        return False, f"{type(e).__name__}: {redact(str(e))[:120]}"
