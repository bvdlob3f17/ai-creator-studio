"""Unified LLM client: OpenAI-compatible + Anthropic. Sync (httpx)."""
from __future__ import annotations
import json
import logging
import os
import re
import httpx

from backend.core.config import redact, now_utc
from backend.database.session import session_scope
from backend.models.tables import ModelConfig
from backend.providers import cli_agent as cli

log = logging.getLogger("llm")
CLI_PROVIDERS = ("claude_cli", "codex_cli", "custom_cli")


class LLMError(Exception):
    fatal = False


import time as _time
_AUTH_FAILED: dict[int, float] = {}  # cfg_id -> ts of last auth failure (circuit breaker, 10 min)


def clear_auth_failure(cfg_id: int | None = None) -> None:
    if cfg_id is None:
        _AUTH_FAILED.clear()
    else:
        _AUTH_FAILED.pop(cfg_id, None)


def _auth_blocked(cfg_id: int) -> bool:
    ts = _AUTH_FAILED.get(cfg_id)
    return bool(ts and _time.time() - ts < 600)


def resolve_key(cfg: ModelConfig) -> str:
    if cfg.api_key_local:
        return cfg.api_key_local
    if cfg.api_key_env:
        return os.environ.get(cfg.api_key_env, "")
    return ""


def get_config(kind: str = "llm", cfg_id: int | None = None) -> dict | None:
    """Return a plain dict snapshot of the default enabled config (with key resolved)."""
    with session_scope() as db:
        q = db.query(ModelConfig).filter_by(kind=kind, enabled=True)
        c = db.get(ModelConfig, cfg_id) if cfg_id else None
        if c is None:
            c = q.filter_by(is_default=True).first() or q.first()
        if c is None:
            return None
        return dict(id=c.id, name=c.name, provider=c.provider, base_url=c.base_url, model=c.model, key=resolve_key(c), extra=c.extra or {})


def _record(cfg_id: int, ok: bool, err: str = "") -> None:
    try:
        with session_scope() as db:
            c = db.get(ModelConfig, cfg_id)
            if c:
                c.call_count += 1
                if not ok:
                    c.error_count += 1
                    c.last_error = redact(err)[:500]
    except Exception:
        pass


def llm_available() -> bool:
    c = get_config("llm")
    if not c:
        return False
    if c["provider"] in CLI_PROVIDERS:
        return bool(cli.find_cli(c["provider"], c.get("base_url", "")))
    return bool(c["key"] and not _auth_blocked(c["id"]))


def _is_zhipu_thinking_model(cfg: dict) -> bool:
    base = (cfg.get("base_url") or "").lower()
    model = (cfg.get("model") or "").lower()
    return "bigmodel.cn" in base or model.startswith(("glm-4.5", "glm-4.6", "glm-4.7", "glm-5", "glm-z1"))


def chat(
    messages: list[dict],
    temperature: float = 0.7,
    max_tokens: int = 3500,
    timeout: float = 120,
    cfg: dict | None = None,
    json_mode: bool = False,
    disable_thinking: bool | None = None,
) -> str:
    cfg = cfg or get_config("llm")
    if not cfg:
        raise LLMError("未配置大模型")
    if cfg["provider"] in CLI_PROVIDERS:
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        prompt = "\n\n".join(m["content"] for m in messages if m["role"] != "system")
        try:
            text = cli.run_cli_prompt(cfg["provider"], prompt, system=system, model=cfg.get("model", ""), cli_path=cfg.get("base_url", ""), timeout=int(timeout))
            _record(cfg["id"], True)
            return text or ""
        except Exception as e:
            msg = redact(str(e))[:300]
            _record(cfg["id"], False, msg)
            raise LLMError(msg)
    if not cfg["key"]:
        raise LLMError(f"模型「{cfg['name']}」缺少 API Key（请设置环境变量或在『模型与 API』中配置）")
    if _auth_blocked(cfg["id"]) and not cfg.get("_force"):
        e0 = LLMError(f"模型「{cfg['name']}」API Key 认证失败(401)，已暂停调用；请更新密钥后在『模型与 API』点击测试")
        e0.fatal = True
        raise e0
    try:
        if cfg["provider"] == "anthropic":
            system = "\n".join(m["content"] for m in messages if m["role"] == "system")
            msgs = [m for m in messages if m["role"] != "system"]
            r = httpx.post(cfg["base_url"].rstrip("/") + "/v1/messages", timeout=timeout,
                           headers={"x-api-key": cfg["key"], "anthropic-version": "2023-06-01"},
                           json={"model": cfg["model"], "max_tokens": max_tokens, "temperature": temperature, "system": system, "messages": msgs})
            r.raise_for_status()
            text = "".join(b.get("text", "") for b in r.json().get("content", []))
        else:
            url = cfg["base_url"].rstrip("/") + "/chat/completions"
            headers = {"Authorization": f"Bearer {cfg['key']}"}
            payload = {"model": cfg["model"], "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
            extra_flags: dict = {}
            if json_mode:
                extra_flags["response_format"] = {"type": "json_object"}
            should_disable = (
                disable_thinking
                if disable_thinking is not None
                else (_is_zhipu_thinking_model(cfg) and not (cfg.get("extra") or {}).get("enable_thinking"))
            )
            if should_disable and _is_zhipu_thinking_model(cfg):
                extra_flags["thinking"] = {"type": "disabled"}

            r = httpx.post(url, timeout=timeout, headers=headers, json={**payload, **extra_flags})
            if r.status_code == 400 and extra_flags:
                r = httpx.post(url, timeout=timeout, headers=headers, json=payload)
            r.raise_for_status()
            choice = (r.json().get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            text = msg.get("content") or ""
            if not text.strip() and msg.get("reasoning_content") and choice.get("finish_reason") == "length":
                _record(cfg["id"], False, "模型思考过程耗尽了 max_tokens，未输出最终内容")
                raise LLMError("模型思考过程耗尽了 max_tokens，未输出最终内容")
        _record(cfg["id"], True)
        return text or ""
    except LLMError:
        raise
    except httpx.HTTPStatusError as e:
        msg = f"HTTP {e.response.status_code}: {redact(e.response.text[:300])}"
        _record(cfg["id"], False, msg)
        err = LLMError(msg)
        if e.response.status_code in (401, 403):
            _AUTH_FAILED[cfg["id"]] = _time.time()
            err.fatal = True
        raise err
    except Exception as e:
        msg = f"{type(e).__name__}: {redact(str(e))[:300]}"
        _record(cfg["id"], False, msg)
        raise LLMError(msg)


def _try_loads(s: str):
    if not s or not s.strip():
        return None
    for candidate in (s.strip(), re.sub(r",\s*([}\]])", r"\1", s.strip())):
        try:
            obj = json.loads(candidate, strict=False)
            if isinstance(obj, (dict, list)):
                return obj
        except Exception:
            pass
    return None


def _scan_raw_decode(s: str):
    decoder = json.JSONDecoder(strict=False)
    first_obj = s.find("{")
    first_arr = s.find("[")
    # If an object starts before any array, never return an inner nested array from a truncated object
    chars = ("{",) if (first_obj >= 0 and (first_arr < 0 or first_obj < first_arr)) else ("{", "[")
    for ch in chars:
        idx = 0
        while True:
            pos = s.find(ch, idx)
            if pos < 0:
                break
            try:
                obj, _ = decoder.raw_decode(s, pos)
                if isinstance(obj, (dict, list)):
                    return obj
            except Exception:
                pass
            idx = pos + 1
    return None


def _repair_truncated_json(s: str):
    start_obj = s.find("{")
    start_arr = s.find("[")
    if start_obj < 0 and start_arr < 0:
        return None
    if start_obj >= 0 and (start_arr < 0 or start_obj < start_arr):
        start = start_obj
    else:
        start = start_arr
    frag = s[start:]
    stack: list[str] = []
    in_str = False
    escape = False
    for ch in frag:
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch in "{[":
                stack.append("}" if ch == "{" else "]")
            elif ch in "}]" and stack and ch == stack[-1]:
                stack.pop()
    if not stack and not in_str:
        return _try_loads(frag)
    repaired = frag
    if in_str:
        if repaired.endswith("\\"):
            repaired = repaired[:-1]
        repaired += '"'
    # Strip dangling trailing colon / incomplete key or trailing comma before closing
    repaired = re.sub(r",\s*\"[^\"]*\"\s*:\s*$", "", repaired)
    repaired = re.sub(r",\s*\"[^\"]*\"\s*$", "", repaired)
    repaired = re.sub(r",\s*$", "", repaired)
    repaired += "".join(reversed(stack))
    obj = _try_loads(repaired)
    if isinstance(obj, (dict, list)) and len(obj) > 0:
        return obj
    return None


def extract_json(text: str):
    if not text or not text.strip():
        raise LLMError("模型返回为空，无法解析 JSON")
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S | re.I).strip()
    if "<think>" in cleaned.lower():
        m_brace = re.search(r"[\[{]", cleaned)
        if m_brace:
            cleaned = cleaned[m_brace.start():]
    candidates = [re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.S | re.I).strip()]
    for blk in re.findall(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.S | re.I):
        if blk.strip():
            candidates.append(blk.strip())

    for cand in candidates:
        obj = _try_loads(cand)
        if obj is not None:
            return obj
    for cand in candidates:
        obj = _scan_raw_decode(cand)
        if obj is not None:
            return obj
    for cand in candidates:
        obj = _repair_truncated_json(cand)
        if obj is not None:
            return obj

    snippet = redact(re.sub(r"\s+", " ", text.strip()))[:120]
    raise LLMError(f"模型返回内容不是有效 JSON（返回片段：{snippet}）")


def chat_json(system: str, user: str, temperature: float = 0.4, max_tokens: int = 3500, retries: int = 1, timeout: float = 120):
    last = None
    for attempt in range(retries + 1):
        try:
            sys_prompt = system + "\n只输出一个合法 JSON，不要任何解释或 markdown 围栏。"
            temp = temperature
            if attempt > 0:
                sys_prompt += "\n注意：上一轮输出解析失败，请直接输出紧凑合法的 JSON 对象，字符串内换行用 \\n，不要 Markdown 代码块或任何多余文字。"
                temp = min(temperature, 0.3)
            out = chat(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user}],
                temperature=temp,
                max_tokens=max_tokens,
                timeout=timeout,
                json_mode=True,
                disable_thinking=True,
            )
            return extract_json(out)
        except LLMError as e:
            last = e
            if e.fatal:
                break
    raise last  # type: ignore


def test_llm(cfg_id: int) -> tuple[bool, str]:
    clear_auth_failure(cfg_id)
    with session_scope() as db:
        c = db.get(ModelConfig, cfg_id)
        cfg = dict(id=c.id, name=c.name, provider=c.provider, base_url=c.base_url, model=c.model, key=resolve_key(c), extra=c.extra or {})
    if cfg["provider"] in CLI_PROVIDERS:
        return cli.test_cli_engine(cfg["provider"], cli_path=cfg["base_url"], model=cfg["model"])
    try:
        out = chat([{"role": "user", "content": "回复 OK 两个字母即可"}], max_tokens=20, timeout=40, cfg=cfg)
        return True, f"连通成功，模型返回：{out.strip()[:40]}"
    except LLMError as e:
        return False, str(e)
