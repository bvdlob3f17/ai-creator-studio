"""Workflow run tracking: every run has status, start/end time, logs, failure reason."""
from __future__ import annotations
import threading
import time
import uuid
import traceback
from typing import Callable

from backend.core.config import now_utc, redact, to_bj_iso
from backend.database.session import session_scope
from backend.models.tables import WorkflowLog, Workflow

_lock = threading.Lock()
RUNNING: dict[str, str] = {}  # workflow_key -> run_id
LIVE_PROGRESS: dict[str, dict] = {}  # run_id -> {"steps": [...], "started_ts": float, "status": str}


class RunLogger:
    def __init__(self, key: str, trigger: str = "manual"):
        self.key = key
        self.run_id = uuid.uuid4().hex[:16]
        self.lines: list[dict] = []
        self.started_ts = time.monotonic()
        step_names: list[str] = []
        with session_scope() as db:
            wf = db.query(Workflow).filter_by(key=key).first()
            if wf:
                step_names = [str(s) for s in (wf.steps or [])]
                wf.last_status = "running"
                wf.last_run_at = now_utc()
            self.steps_state: list[dict] = [
                {
                    "index": idx,
                    "name": name,
                    "status": "pending",
                    "detail": "",
                    "started_at": None,
                    "finished_at": None,
                    "duration_ms": None,
                    "_start_mono": None,
                }
                for idx, name in enumerate(step_names)
            ]
            db.add(
                WorkflowLog(
                    workflow_key=key,
                    run_id=self.run_id,
                    trigger=trigger,
                    status="running",
                    log=[],
                    result={"_steps": self._public_steps()},
                )
            )
        with _lock:
            RUNNING[key] = self.run_id
            LIVE_PROGRESS[self.run_id] = {
                "steps": self._public_steps(),
                "started_ts": self.started_ts,
                "status": "running",
            }

    def _public_steps(self) -> list[dict]:
        return [{k: v for k, v in s.items() if k != "_start_mono"} for s in self.steps_state]

    def _sync_live(self, status: str = "running") -> None:
        with _lock:
            if self.run_id in LIVE_PROGRESS:
                LIVE_PROGRESS[self.run_id]["steps"] = self._public_steps()
                LIVE_PROGRESS[self.run_id]["status"] = status

    def _persist_steps(self) -> None:
        pub = self._public_steps()
        self._sync_live("running")
        with session_scope() as db:
            row = db.query(WorkflowLog).filter_by(run_id=self.run_id).first()
            if row:
                res = dict(row.result or {})
                res["_steps"] = pub
                row.result = res

    def _finish_step_obj(self, st: dict, status: str, detail: str | None = None) -> None:
        st["status"] = status
        st["finished_at"] = to_bj_iso(now_utc())
        if st.get("_start_mono") is not None:
            st["duration_ms"] = max(0, int((time.monotonic() - st["_start_mono"]) * 1000))
        elif st.get("duration_ms") is None:
            st["duration_ms"] = 0
        if detail:
            st["detail"] = redact(detail)[:160]

    def step_start(self, idx: int, detail: str = "") -> None:
        if not (0 <= idx < len(self.steps_state)):
            return
        for j in range(idx):
            if self.steps_state[j]["status"] == "running":
                self._finish_step_obj(self.steps_state[j], "done")
        st = self.steps_state[idx]
        st["status"] = "running"
        st["started_at"] = to_bj_iso(now_utc())
        st["_start_mono"] = time.monotonic()
        if detail:
            st["detail"] = redact(detail)[:160]
        self._persist_steps()

    def step_update(self, idx: int, detail: str) -> None:
        if not (0 <= idx < len(self.steps_state)):
            return
        st = self.steps_state[idx]
        if st["status"] == "pending":
            st["status"] = "running"
            st["started_at"] = to_bj_iso(now_utc())
            st["_start_mono"] = time.monotonic()
        st["detail"] = redact(detail)[:160]
        self._persist_steps()

    def step_done(self, idx: int, detail: str = "") -> None:
        if not (0 <= idx < len(self.steps_state)):
            return
        self._finish_step_obj(self.steps_state[idx], "done", detail or None)
        self._persist_steps()

    def step_fail(self, idx: int, detail: str = "") -> None:
        if not (0 <= idx < len(self.steps_state)):
            return
        self._finish_step_obj(self.steps_state[idx], "failed", detail or None)
        self._persist_steps()

    def _write(self, **fields):
        with session_scope() as db:
            row = db.query(WorkflowLog).filter_by(run_id=self.run_id).first()
            if row:
                row.log = list(self.lines)
                for k, v in fields.items():
                    setattr(row, k, v)

    def log(self, msg: str, level: str = "info"):
        self.lines.append({"t": to_bj_iso(now_utc()), "level": level, "msg": redact(msg)[:600]})
        self._write()

    info = log

    def warn(self, msg: str):
        self.log(msg, "warn")

    def error(self, msg: str):
        self.log(msg, "error")

    def finish(self, status: str, result: dict | None = None, error: str = ""):
        if status in ("success", "partial"):
            for st in self.steps_state:
                if st["status"] in ("running", "pending"):
                    self._finish_step_obj(st, "done")
        elif status == "failed":
            running_idx = next((i for i, s in enumerate(self.steps_state) if s["status"] == "running"), None)
            if running_idx is None:
                running_idx = next((i for i, s in enumerate(self.steps_state) if s["status"] == "pending"), None)
            if running_idx is not None:
                self._finish_step_obj(self.steps_state[running_idx], "failed", redact(error)[:120] if error else "执行失败")
        final_result = {**(result or {}), "_steps": self._public_steps()}
        self._write(status=status, finished_at=now_utc(), result=final_result, error=redact(error)[:1000])
        with session_scope() as db:
            wf = db.query(Workflow).filter_by(key=self.key).first()
            if wf:
                wf.last_status = status
        with _lock:
            RUNNING.pop(self.key, None)
            LIVE_PROGRESS.pop(self.run_id, None)


def get_run_progress(run_id: str, db_steps: list | None, status: str, started_at, finished_at) -> dict:
    with _lock:
        live = LIVE_PROGRESS.get(run_id)
        steps = [dict(s) for s in live["steps"]] if live else [dict(s) for s in (db_steps or [])]
    total = len(steps)
    if total == 0:
        pct = 100 if status == "success" else 0
        cur_idx = -1
    else:
        if status == "success":
            pct = 100
        else:
            done_score = sum(1.0 if s.get("status") == "done" else (0.5 if s.get("status") == "running" else 0.0) for s in steps)
            pct = min(99 if status == "running" else 100, int(round((done_score / total) * 100)))
        cur_idx = next((s.get("index", i) for i, s in enumerate(steps) if s.get("status") == "running"), -1)
        if cur_idx == -1:
            cur_idx = next((s.get("index", i) for i, s in enumerate(steps) if s.get("status") == "failed"), -1)
        if cur_idx == -1:
            done_indices = [s.get("index", i) for i, s in enumerate(steps) if s.get("status") == "done"]
            cur_idx = done_indices[-1] if done_indices else -1
    elapsed_sec = 0.0
    if started_at:
        end_dt = finished_at or now_utc()
        try:
            elapsed_sec = max(0.0, round((end_dt - started_at).total_seconds(), 1))
        except Exception:
            elapsed_sec = 0.0
    return {
        "steps": steps,
        "progress_pct": pct,
        "current_step_index": cur_idx,
        "elapsed_sec": elapsed_sec,
    }


def run_tracked(key: str, fn: Callable[[RunLogger], dict | None], trigger: str = "manual") -> RunLogger:
    """Run fn synchronously with failure capture."""
    rl = RunLogger(key, trigger)
    try:
        res = fn(rl) or {}
        rl.finish(res.pop("_status", "success"), res)
    except Exception as e:
        rl.error(f"任务失败：{type(e).__name__}: {e}")
        rl.log(redact(traceback.format_exc())[-800:], "debug")
        rl.finish("failed", error=f"{type(e).__name__}: {e}")
    return rl


def start_background(key: str, fn: Callable[[RunLogger], dict | None], trigger: str = "manual") -> str | None:
    """Fire-and-track in a thread. Returns run_id (None if already running)."""
    with _lock:
        if key in RUNNING:
            return None
    # create logger synchronously so run_id is known to the caller
    rl = RunLogger(key, trigger)

    def target2():
        try:
            res = fn(rl) or {}
            rl.finish(res.pop("_status", "success"), res)
        except Exception as e:
            rl.error(f"任务失败：{type(e).__name__}: {e}")
            rl.finish("failed", error=f"{type(e).__name__}: {e}")

    threading.Thread(target=target2, daemon=True, name=f"wf-{key}").start()
    return rl.run_id
