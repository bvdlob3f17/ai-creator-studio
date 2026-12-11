"""WorkBuddy-style CLI Agent engine layer: Claude Code CLI, Codex CLI, and custom CLIs."""
from __future__ import annotations
import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Iterator

from backend.core.config import ROOT, redact

_LOCK = threading.Lock()
ACTIVE_PROCS: dict[str, subprocess.Popen] = {}

CLAUDE_FALLBACKS = [
    str(Path.home() / ".local" / "bin" / "claude.exe"),
    str(Path.home() / ".local" / "bin" / "claude"),
]
CODEX_FALLBACKS = [
    str(Path.home() / "AppData" / "Roaming" / "npm" / "codex.cmd"),
]


class CLIAgentError(Exception):
    pass


def find_cli(provider: str, custom_path: str = "") -> str | None:
    if custom_path and Path(custom_path).exists():
        return custom_path
    if provider == "claude_cli":
        return shutil.which("claude") or next((p for p in CLAUDE_FALLBACKS if Path(p).exists()), None)
    if provider == "codex_cli":
        p = shutil.which("codex.cmd") or shutil.which("codex")
        if p:
            return p
        return next((x for x in CODEX_FALLBACKS if Path(x).exists()), None)
    if provider == "custom_cli" and custom_path:
        return shutil.which(custom_path) or custom_path
    return None


def _cli_version(exe: str) -> str:
    try:
        r = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8)
        return (r.stdout or r.stderr or "").strip().splitlines()[0][:80]
    except Exception:
        return ""


def detect_cli_engines() -> list[dict]:
    out = []
    for prov, name in (("claude_cli", "Claude Code CLI"), ("codex_cli", "Codex CLI")):
        exe = find_cli(prov)
        out.append({
            "provider": prov,
            "name": name,
            "available": bool(exe),
            "path": exe or "",
            "version": _cli_version(exe) if exe else "",
        })
    return out


def _kill_proc_tree(proc: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            proc.terminate()
    except Exception:
        pass


def stop_session(session_key: str) -> bool:
    with _LOCK:
        proc = ACTIVE_PROCS.pop(session_key, None)
    if proc and proc.poll() is None:
        _kill_proc_tree(proc)
        return True
    return False


def _clean_env() -> dict[str, str]:
    e = os.environ.copy()
    e["PYTHONIOENCODING"] = "utf-8"
    e.pop("CLAUDECODE", None)  # allow nested claude invocation if launched from inside claude
    return e


def run_cli_prompt(provider: str, prompt: str, system: str = "", model: str = "", cwd: str | None = None, cli_path: str = "", timeout: int = 120) -> str:
    """Single-turn non-interactive prompt via stdin (safe for Chinese & long prompts)."""
    exe = find_cli(provider, cli_path)
    if not exe:
        raise CLIAgentError(f"未检测到 {provider} 可执行文件，请确认已安装或在设置中指定路径")
    workdir = cwd or str(ROOT)

    if provider == "claude_cli":
        cmd = [exe, "-p", "--output-format", "json", "--tools", ""]
        if model:
            cmd += ["--model", model]
        if system:
            cmd += ["--append-system-prompt", system]
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=workdir, env=_clean_env(), timeout=timeout)
        if r.returncode != 0:
            raise CLIAgentError(redact((r.stderr or r.stdout or f"exit {r.returncode}")[:400]))
        txt = (r.stdout or "").strip()
        try:
            j = json.loads(txt)
            if isinstance(j, dict):
                if j.get("is_error"):
                    raise CLIAgentError(str(j.get("result") or "Claude CLI returned error")[:300])
                return str(j.get("result") or "")
        except json.JSONDecodeError:
            pass
        return txt

    if provider == "codex_cli":
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tf:
            out_file = tf.name
        try:
            full_prompt = f"[System Instruction]\n{system}\n\n[User Request]\n{prompt}" if system else prompt
            cmd = [exe, "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--ephemeral", "-C", workdir, "-o", out_file]
            if model:
                cmd += ["-m", model]
            cmd.append("-")
            r = subprocess.run(cmd, input=full_prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=workdir, env=_clean_env(), timeout=timeout)
            if r.returncode != 0:
                raise CLIAgentError(redact((r.stderr or r.stdout or f"exit {r.returncode}")[:400]))
            out = Path(out_file).read_text("utf-8", errors="replace").strip() if Path(out_file).exists() else ""
            return out or (r.stdout or "").strip()
        finally:
            Path(out_file).unlink(missing_ok=True)

    if provider == "custom_cli":
        full_prompt = f"{system}\n\n{prompt}" if system else prompt
        r = subprocess.run([exe], input=full_prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=workdir, env=_clean_env(), timeout=timeout)
        if r.returncode != 0:
            raise CLIAgentError(redact((r.stderr or r.stdout or f"exit {r.returncode}")[:400]))
        return (r.stdout or "").strip()

    raise CLIAgentError(f"不支持的 CLI 引擎：{provider}")


def stream_cli_agent(
    session_key: str,
    provider: str,
    prompt: str,
    system: str = "",
    cwd: str | None = None,
    permission_mode: str = "safe_readonly",
    cli_session_id: str = "",
    cli_path: str = "",
    model: str = "",
) -> Iterator[dict]:
    """Stream normalized WorkBuddy-style events from a local CLI Agent subprocess."""
    exe = find_cli(provider, cli_path)
    if not exe:
        yield {"type": "error", "message": f"未检测到 {provider} 可执行文件"}
        return
    workdir = cwd or str(ROOT)

    if provider == "claude_cli":
        cmd = [exe, "-p", "--output-format", "stream-json", "--verbose", "--permission-mode", "plan" if permission_mode == "safe_readonly" else "acceptEdits"]
        if cli_session_id:
            cmd += ["--resume", cli_session_id]
        if model:
            cmd += ["--model", model]
        if system:
            cmd += ["--append-system-prompt", system]
        stdin_text = prompt
    elif provider == "codex_cli":
        sb = "read-only" if permission_mode == "safe_readonly" else "workspace-write"
        cmd = [exe, "exec", "--skip-git-repo-check", "--json", "--sandbox", sb, "-C", workdir]
        if model:
            cmd += ["-m", model]
        cmd.append("-")
        stdin_text = f"[System]\n{system}\n\n[Task]\n{prompt}" if system else prompt
    else:
        yield {"type": "status", "message": f"正在启动 {provider}..."}
        try:
            res = run_cli_prompt(provider, prompt, system=system, model=model, cwd=workdir, cli_path=cli_path)
            yield {"type": "text", "delta": res}
            yield {"type": "done"}
        except Exception as e:
            yield {"type": "error", "message": str(e)}
        return

    yield {"type": "status", "message": f"正在调用 {provider} ({Path(exe).name})..."}
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=workdir,
        env=_clean_env(),
    )
    with _LOCK:
        ACTIVE_PROCS[session_key] = proc

    try:
        if proc.stdin:
            proc.stdin.write(stdin_text)
            proc.stdin.close()

        got_text = False
        if proc.stdout:
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    yield {"type": "thinking", "text": line[:300]}
                    continue

                if provider == "claude_cli":
                    for mapped in _map_claude_event(ev):
                        if mapped["type"] == "text":
                            got_text = True
                        yield mapped
                elif provider == "codex_cli":
                    for mapped in _map_codex_event(ev):
                        if mapped["type"] == "text":
                            got_text = True
                        yield mapped

        rc = proc.wait()
        err_txt = (proc.stderr.read() if proc.stderr else "").strip()
        if rc != 0 and not got_text:
            yield {"type": "error", "message": redact(err_txt or f"CLI 退出码 {rc}")[:500]}
        else:
            yield {"type": "done"}
    finally:
        with _LOCK:
            ACTIVE_PROCS.pop(session_key, None)


def _map_claude_event(ev: dict) -> list[dict]:
    out = []
    t = ev.get("type")
    if ev.get("session_id"):
        out.append({"type": "session", "cli_session_id": ev["session_id"]})
    if t == "assistant":
        msg = ev.get("message") or {}
        for blk in msg.get("content") or []:
            bt = blk.get("type")
            if bt == "thinking":
                out.append({"type": "thinking", "text": (blk.get("thinking") or "")[:400]})
            elif bt == "tool_use":
                out.append({"type": "tool_call", "name": blk.get("name", "tool"), "input": str(blk.get("input", ""))[:260]})
            elif bt == "text" and blk.get("text"):
                out.append({"type": "text", "delta": blk["text"]})
    elif t == "user":
        msg = ev.get("message") or {}
        for blk in msg.get("content") or []:
            if blk.get("type") == "tool_result":
                out.append({"type": "tool_result", "name": "tool", "output": str(blk.get("content", ""))[:260]})
    elif t == "result":
        if ev.get("is_error"):
            out.append({"type": "error", "message": str(ev.get("result") or "Claude CLI 错误")[:400]})
        elif ev.get("result"):
            out.append({"type": "text", "delta": str(ev["result"]), "final": True})
    return out


def _map_codex_event(ev: dict) -> list[dict]:
    out = []
    t = ev.get("type")
    if t == "thread.started" and ev.get("thread_id"):
        out.append({"type": "session", "cli_session_id": ev["thread_id"]})
    elif t in ("item.started", "item.completed"):
        item = ev.get("item") or {}
        it = item.get("type")
        if it == "reasoning":
            out.append({"type": "thinking", "text": (item.get("text") or "")[:400]})
        elif it == "command_execution":
            if t == "item.started":
                out.append({"type": "tool_call", "name": "shell", "input": str(item.get("command", ""))[:260]})
            else:
                out.append({"type": "tool_result", "name": "shell", "output": str(item.get("aggregated_output", ""))[:260]})
        elif it == "agent_message" and t == "item.completed" and item.get("text"):
            out.append({"type": "text", "delta": item["text"]})
    elif t == "error":
        out.append({"type": "error", "message": str(ev.get("message") or "Codex CLI 错误")[:400]})
    return out


def test_cli_engine(provider: str, cli_path: str = "", model: str = "") -> tuple[bool, str]:
    exe = find_cli(provider, cli_path)
    if not exe:
        return False, f"未在系统中找到 {provider} 可执行文件"
    ver = _cli_version(exe)
    try:
        out = run_cli_prompt(provider, "Reply with OK only.", model=model, cli_path=cli_path, timeout=45)
        return True, f"CLI 就绪（{ver or Path(exe).name}），响应：{out[:40]}"
    except Exception as e:
        return False, f"已检测到 {ver or exe}，但调用失败：{redact(str(e))[:160]}"
