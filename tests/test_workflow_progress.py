from __future__ import annotations
import sys
from pathlib import Path
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.database.session import session_scope  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models.tables import Workflow, WorkflowLog  # noqa: E402
from backend.workflows import runner  # noqa: E402


def test_workflow_step_progress_success_and_failure():
    created_run_ids: list[str] = []
    with session_scope() as db:
        wf = db.query(Workflow).filter_by(key="daily_intelligence").first()
        orig_last_status = wf.last_status if wf else "idle"

    try:
        with TestClient(app) as client:
            # 1. Success path across all 6 nodes
            def ok_job(rl):
                for idx in range(6):
                    rl.step_start(idx, f"开始节点 {idx + 1}")
                    if idx == 0:
                        rl.step_update(0, "已完成 11/11 个信源")
                    rl.step_done(idx, f"完成节点 {idx + 1}")
                return {"new": 5}

            rl_ok = runner.run_tracked("daily_intelligence", ok_job, trigger="manual")
            created_run_ids.append(rl_ok.run_id)

            with session_scope() as db:
                row = db.query(WorkflowLog).filter_by(run_id=rl_ok.run_id).first()
                assert row is not None
                steps = (row.result or {}).get("_steps") or []
                assert len(steps) == 6
                for s in steps:
                    assert s["status"] == "done"
                    assert s["detail"]
                    assert isinstance(s["duration_ms"], int) and s["duration_ms"] >= 0

            r_wfs = client.get("/api/workflows")
            assert r_wfs.status_code == 200
            di = next(w for w in r_wfs.json() if w["key"] == "daily_intelligence")
            assert di["latest_run"]["run_id"] == rl_ok.run_id
            assert di["latest_run"]["progress_pct"] == 100
            assert len(di["latest_run"]["steps"]) == 6

            r_detail = client.get(f"/api/workflows/runs/{rl_ok.run_id}")
            assert r_detail.status_code == 200
            detail = r_detail.json()
            assert detail["progress_pct"] == 100
            assert len(detail["steps"]) == 6
            assert "_steps" not in (detail.get("result") or {})
            assert detail["result"].get("new") == 5

            # 2. Failure path at step 2
            def fail_job(rl):
                rl.step_start(0, "拉取完成")
                rl.step_done(0, "11/11 成功")
                rl.step_start(1, "去重完成")
                rl.step_done(1, "保留 10 条")
                rl.step_start(2, "时间校验中...")
                raise RuntimeError("模拟时间校验异常")

            rl_fail = runner.run_tracked("daily_intelligence", fail_job, trigger="manual")
            created_run_ids.append(rl_fail.run_id)

            r_fail = client.get(f"/api/workflows/runs/{rl_fail.run_id}")
            assert r_fail.status_code == 200
            fd = r_fail.json()
            assert fd["status"] == "failed"
            fsteps = fd["steps"]
            assert fsteps[0]["status"] == "done"
            assert fsteps[1]["status"] == "done"
            assert fsteps[2]["status"] == "failed"
            assert "RuntimeError" in fsteps[2]["detail"] or "模拟时间校验异常" in fsteps[2]["detail"]
            for idx in (3, 4, 5):
                assert fsteps[idx]["status"] == "pending"
    finally:
        with session_scope() as db:
            for rid in created_run_ids:
                row = db.query(WorkflowLog).filter_by(run_id=rid).first()
                if row:
                    db.delete(row)
            wf = db.query(Workflow).filter_by(key="daily_intelligence").first()
            if wf:
                wf.last_status = orig_last_status
