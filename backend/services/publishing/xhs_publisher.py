"""Assisted-browser publishing for Xiaohongshu (NOT the official API).

Design rules (see README / PROJECT_PLAN §Xiaohongshu audit):
- visible local browser, persistent profile stored only on this machine
- user logs in manually (QR / SMS); we never see or store credentials
- never solve/bypass captcha or risk control: any challenge → pause for the human
- never publish without an explicit confirmation call
- no stealth / fingerprint spoofing, no private API reverse engineering, no likes/follows/scraping
"""
from __future__ import annotations
import logging
import os
import queue
import shutil
import threading
from concurrent.futures import Future
from pathlib import Path

from backend.core.config import BROWSER_PROFILE_DIR, PROJECTS_DIR, now_utc, redact
from backend.database.session import session_scope
from backend.models.tables import Article, ImageAsset, PublishAccount, PublishTask, PublishRecord, AppSetting

log = logging.getLogger("xhs")
LOGIN_URL = "https://creator.xiaohongshu.com/login"
HOME_URL = "https://creator.xiaohongshu.com/new/home"
PUBLISH_URL = "https://creator.xiaohongshu.com/publish/publish?source=official"


class SecurityPause(Exception):
    """Platform showed a captcha / verification — hand control to the human."""


class PublishError(Exception):
    pass


class BrowserWorker:
    """Playwright sync objects are thread-bound → one dedicated thread owns the browser."""

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.thread: threading.Thread | None = None
        self.pw = None
        self.ctx = None
        self.engine = ""

    def _loop(self):
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        while True:
            fn, fut = self.q.get()
            if fn is None:
                break
            try:
                fut.set_result(fn(self))
            except BaseException as e:  # noqa: BLE001
                fut.set_exception(e)
        try:
            if self.ctx:
                self.ctx.close()
            self.pw.stop()
        except Exception:
            pass

    def run(self, fn, timeout: float = 120):
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._loop, daemon=True, name="xhs-browser")
            self.thread.start()
        fut: Future = Future()
        self.q.put((fn, fut))
        return fut.result(timeout=timeout)

    def run_with_retry(self, fn, timeout: float = 120):
        """Run fn; if the user closed the browser mid-way, reset the context and retry once."""
        try:
            return self.run(fn, timeout)
        except Exception as e:  # noqa: BLE001
            if _is_closed_error(e):
                log.warning("browser was closed, relaunching: %s", str(e)[:120])
                self.run(lambda w: w.reset_context(), 30)
                return self.run(fn, timeout)
            raise

    # --- executed inside worker thread ---
    def reset_context(self):
        ctx, self.ctx = self.ctx, None
        if ctx is not None:
            try:
                ctx.close()
            except Exception:
                pass
        return True

    def _alive(self) -> bool:
        if self.ctx is None:
            return False
        try:
            return any(not p.is_closed() for p in self.ctx.pages)
        except Exception:
            return False

    def context(self):
        if self._alive():
            return self.ctx
        self.reset_context()  # stale / closed by the user → drop it, keep the on-disk profile (login cookies)
        errs = []
        for kw in ({"channel": "chrome"}, {"channel": "msedge"}, {}):
            try:
                ctx = self.pw.chromium.launch_persistent_context(str(BROWSER_PROFILE_DIR), headless=False, viewport={"width": 1360, "height": 860}, **kw)
                ctx.on("close", lambda *_: setattr(self, "ctx", None))
                self.ctx = ctx
                self.engine = kw.get("channel", "chromium")
                return ctx
            except Exception as e:
                errs.append(f"{kw or 'bundled'}: {str(e)[:100]}")
        raise PublishError("无法启动本地可见浏览器（若浏览器窗口已被占用，请先关闭所有由本工具打开的窗口再试）：" + " | ".join(errs))

    def page(self):
        ctx = self.context()
        pg = next((p for p in ctx.pages if not p.is_closed()), None) or ctx.new_page()
        try:
            pg.bring_to_front()
        except Exception:
            pass
        return pg


WORKER = BrowserWorker()


def _is_closed_error(e: BaseException) -> bool:
    s = str(e).lower()
    return "has been closed" in s or "targetclosed" in type(e).__name__.lower() or "target closed" in s or "browser has been closed" in s


def reset_browser() -> None:
    try:
        WORKER.run(lambda w: w.reset_context(), 30)
    except Exception:
        pass
    _set_account(browser_status="closed", note="浏览器会话已重置，请重新点击『打开浏览器登录』")


def _detect_challenge(page) -> bool:
    url = page.url.lower()
    if any(k in url for k in ("captcha", "verify", "security", "risk")):
        return True
    try:
        txt = page.inner_text("body", timeout=2000)
    except Exception:
        return False
    return any(k in txt for k in ("滑块验证", "安全验证", "请完成验证", "验证码", "异常访问", "账号存在风险"))


def _account(db) -> PublishAccount:
    acc = db.query(PublishAccount).filter_by(platform="xiaohongshu").first()
    if not acc:
        acc = PublishAccount(platform="xiaohongshu")
        db.add(acc)
        db.flush()
    return acc


def _set_account(**kw):
    with session_scope() as db:
        acc = _account(db)
        for k, v in kw.items():
            setattr(acc, k, v)


def open_login_browser() -> dict:
    def job(w: BrowserWorker):
        pg = w.page()
        pg.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=45000)
        return {"url": pg.url}
    try:
        WORKER.run_with_retry(job, 90)
    except Exception as e:
        _set_account(browser_status="error", note=redact(str(e))[:300])
        raise PublishError(redact(str(e)))
    _set_account(browser_status="open", note="已打开可见浏览器，请在其中完成扫码/短信登录；登录后点击『检测登录状态』。")
    return {"message": "已打开本地可见浏览器，请在窗口中手动登录小红书创作服务平台"}


def check_login_status() -> dict:
    def job(w: BrowserWorker):
        pg = w.page()
        if "creator.xiaohongshu.com" not in pg.url or "login" in pg.url:
            pg.goto(HOME_URL, wait_until="domcontentloaded", timeout=45000)
        pg.wait_for_timeout(2500)
        if _detect_challenge(pg):
            return {"status": "paused_security", "nickname": ""}
        if "login" in pg.url.lower():
            return {"status": "logged_out", "nickname": ""}
        nick = ""
        for sel in (".account-name", ".user-name", "[class*=account] [class*=name]", "[class*=nickname]", "[class*=user-name]"):
            try:
                el = pg.query_selector(sel)
                if el:
                    nick = (el.inner_text() or "").strip()
                    if nick:
                        break
            except Exception:
                pass
        avatar = ""
        try:
            img = pg.query_selector("[class*=avatar] img, img[class*=avatar]")
            avatar = img.get_attribute("src") if img else ""
        except Exception:
            pass
        return {"status": "logged_in", "nickname": nick[:40], "avatar": avatar or ""}
    try:
        r = WORKER.run_with_retry(job, 90)
    except Exception as e:
        _set_account(login_status="unknown", browser_status="error", note=redact(str(e))[:300])
        raise PublishError(redact(str(e)))
    upd = dict(login_status=r["status"], last_check_at=now_utc(), browser_status="open")
    if r["status"] == "logged_in":
        upd.update(last_login_at=now_utc(), avatar_url=r.get("avatar", ""), note="登录有效")
        if r.get("nickname"):
            upd["nickname"] = r["nickname"]
        else:
            with session_scope() as db:
                if not _account(db).nickname:
                    upd["nickname"] = "（已登录，昵称未读取）"
    elif r["status"] == "paused_security":
        upd["note"] = "平台出现安全验证，已暂停。请在浏览器窗口中手动完成，系统不会尝试绕过。"
    else:
        upd["note"] = "未登录"
    _set_account(**upd)
    return r


def readiness(article_id: int) -> dict:
    """Completeness checks before a publish task can be prepared."""
    with session_scope() as db:
        a = db.get(Article, article_id)
        if not a:
            raise KeyError(article_id)
        imgs = db.query(ImageAsset).filter_by(article_id=article_id).order_by(ImageAsset.position).all()
        pub = db.get(AppSetting, "publishing")
        limits = dict(pub.value) if pub else {}
        title, body, tags, q = a.title, a.body, list(a.hashtags or []), dict(a.quality or {})
        paths = [i.file_path for i in imgs if i.status == "done" and i.file_path]
        n_img = len(imgs)
        bad = [i.position + 1 for i in imgs if i.status != "done" or not i.file_path or not Path(i.file_path).exists()]
        sizes_ok = all((i.width, i.height) == (limits.get("image_width", 1080), limits.get("image_height", 1440)) for i in imgs) if imgs else False
    tmax, bmax, imax = limits.get("title_max", 20), limits.get("body_max", 1000), limits.get("max_images", 9)
    checks = [
        {"key": "title", "ok": bool(title) and len(title) <= tmax, "msg": f"标题 {len(title)}/{tmax} 字"},
        {"key": "body", "ok": bool(body.strip()) and len(body) <= bmax, "msg": f"正文 {len(body)}/{bmax} 字"},
        {"key": "images", "ok": n_img >= 1 and not bad and n_img <= imax, "msg": f"图片 {n_img} 张" + (f"，第 {bad} 页未生成成功" if bad else "")},
        {"key": "size", "ok": sizes_ok, "msg": f"图片尺寸 {limits.get('image_width', 1080)}×{limits.get('image_height', 1440)}"},
        {"key": "tags", "ok": len(tags) >= 1, "msg": f"话题 {len(tags)} 个"},
        {"key": "risk", "ok": not any(r.get("level") == "high" for r in q.get("risks", [])), "msg": "无高风险提示（禁用词/无来源数字）" if not any(r.get("level") == "high" for r in q.get("risks", [])) else "存在高风险提示，请先在创作中心处理"},
    ]
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "image_paths": paths}


def create_task(article_id: int) -> int:
    rd = readiness(article_id)
    with session_scope() as db:
        a = db.get(Article, article_id)
        acc = _account(db)
        t = PublishTask(article_id=article_id, account_id=acc.id, title=a.title, body=a.body, hashtags=list(a.hashtags or []), image_paths=rd["image_paths"],
                        status="pending_upload" if rd["ok"] else "not_ready", error="" if rd["ok"] else "；".join(c["msg"] for c in rd["checks"] if not c["ok"]))
        db.add(t)
        db.flush()
        return t.id


def _task_set(task_id: int, **kw):
    with session_scope() as db:
        t = db.get(PublishTask, task_id)
        for k, v in kw.items():
            setattr(t, k, v)


def prepare_task(task_id: int, rl=None, dry_run: bool = False) -> dict:
    """Fill the creator page (title/body/images/topics) and screenshot. Does NOT publish."""
    log_ = rl.info if rl else (lambda *_: None)
    with session_scope() as db:
        t = db.get(PublishTask, task_id)
        # refresh content from the article (user may have edited since the task was created)
        a = db.get(Article, t.article_id)
        t.title, t.body, t.hashtags = a.title, a.body, list(a.hashtags or [])
        rd = readiness(t.article_id) if False else None
        art_id = t.article_id
    rd = readiness(art_id)
    if rl and hasattr(rl, "step_start"):
        rl.step_start(0, "校验标题/正文/图片完整性...")
    if not rd["ok"]:
        _task_set(task_id, status="not_ready", error="；".join(c["msg"] for c in rd["checks"] if not c["ok"]))
        raise PublishError("作品未通过完整性检查：" + "；".join(c["msg"] for c in rd["checks"] if not c["ok"]))
    if rl and hasattr(rl, "step_done"):
        rl.step_done(0, f"校验通过（{len(rd['image_paths'])} 张图）")
    with session_scope() as db:
        t = db.get(PublishTask, task_id)
        t.image_paths = rd["image_paths"]
        title, body, tags, paths = t.title, t.body, list(t.hashtags), list(t.image_paths)
    preview = PROJECTS_DIR / f"article_{art_id}" / f"publish_{task_id}_preview.png"
    _task_set(task_id, status="uploading", error="")
    log_("完整性检查通过，开始填写")
    if dry_run:
        if rl and hasattr(rl, "step_start"):
            rl.step_start(3, "生成本地演练预览图...")
        _dry_preview(title, body, tags, paths, preview)
        _task_set(task_id, status="awaiting_confirmation", preview_path=str(preview), error="")
        if rl and hasattr(rl, "step_done"):
            rl.step_done(3, "本地演练预览已生成")
        if rl and hasattr(rl, "step_start"):
            rl.step_start(4, "等待用户确认...")
        log_("【本地演练】已生成发布预览，未连接小红书")
        return {"mode": "dry_run", "preview": str(preview)}
    tag_line = " ".join("#" + t_ for t_ in tags)

    full_body = body + ("\n\n" + tag_line if tag_line else "")

    def job(w: BrowserWorker):
        if rl and hasattr(rl, "step_start"):
            rl.step_start(1, "打开创作者中心并检查登录态...")
        pg = w.page()
        pg.goto(PUBLISH_URL, wait_until="domcontentloaded", timeout=45000)
        try:
            pg.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        pg.wait_for_timeout(2000)
        if _detect_challenge(pg):
            raise SecurityPause()
        if "login" in pg.url.lower():
            _set_account(login_status="logged_out", note="登录已失效，请重新扫码登录")
            raise PublishError("小红书登录已失效，请点击上方『打开浏览器登录』重新扫码后重试")
        _set_account(login_status="logged_in", browser_status="open", note="登录有效", last_check_at=now_utc())
        if rl and hasattr(rl, "step_done"):
            rl.step_done(1, "登录态有效")
        if rl and hasattr(rl, "step_start"):
            rl.step_start(2, f"上传 {len(paths)} 张图片并填充标题正文...")
        # switch to the image-text tab (the default tab is video upload)
        for sel in ('.creator-tab:has-text("上传图文")', '[class*=tab]:has-text("上传图文")', 'text=上传图文'):
            try:
                pg.locator(sel).first.click(timeout=4000)
                break
            except Exception:
                continue
        pg.wait_for_timeout(1200)
        fi = None
        for sel in ('input[type="file"][accept*="image"]', 'input.upload-input', 'input[type="file"]'):
            loc = pg.locator(sel)
            if loc.count() > 0:
                fi = loc.first
                break
        if fi is None:
            raise PublishError("未找到图片上传入口（页面结构可能已变化）")
        fi.set_input_files(paths, timeout=30000)
        title_loc = pg.locator('input[placeholder*="填写标题"], input[placeholder*="标题"], input[class*="title"], .d-text input').first
        title_loc.wait_for(state="visible", timeout=60000)
        pg.wait_for_timeout(1500)
        if _detect_challenge(pg):
            raise SecurityPause()
        title_loc.click(timeout=10000)
        title_loc.fill(title)
        ed = pg.locator('div.tiptap.ProseMirror, div.ql-editor, #post-textarea, div[contenteditable="true"]').first
        ed.wait_for(state="visible", timeout=20000)
        ed.click(timeout=10000)
        try:
            ed.fill(full_body)
            filled = (ed.inner_text() or "").strip()
        except Exception:
            filled = ""
        if not filled:
            pg.keyboard.press("Control+A")
            pg.keyboard.press("Backspace")
            pg.keyboard.insert_text(full_body)
        pg.wait_for_timeout(1500)
        if rl and hasattr(rl, "step_done"):
            rl.step_done(2, "图文填充完成")
        if rl and hasattr(rl, "step_start"):
            rl.step_start(3, "保存页面预览截图...")
        preview.parent.mkdir(parents=True, exist_ok=True)
        pg.screenshot(path=str(preview), full_page=False)
        if rl and hasattr(rl, "step_done"):
            rl.step_done(3, "预览截图已保存")
        return {"url": pg.url}
    try:
        WORKER.run_with_retry(job, 300)
    except SecurityPause:
        _task_set(task_id, status="paused_security", error="平台出现安全验证，已暂停；请在浏览器窗口手动完成验证后重试。系统不会绕过验证。")
        raise PublishError("平台出现安全验证，已暂停。请在浏览器窗口中手动完成。")
    except Exception as e:
        msg = redact(str(e))[:400]
        _task_set(task_id, status="failed", error=f"自动填写失败（页面结构可能已变化）：{msg}")
        raise PublishError(f"自动填写失败：{msg}")
    _task_set(task_id, status="awaiting_confirmation", preview_path=str(preview), error="")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(4, "等待用户在页面确认发布")
    log_("已自动填写并截图，等待用户在浏览器/本页确认")
    return {"mode": "browser", "preview": str(preview)}


def confirm_publish(task_id: int, confirmed: bool, dry_run: bool = False) -> dict:
    if confirmed is not True:
        raise PublishError("必须由用户明确确认（confirmed=true）才能发布")
    with session_scope() as db:
        t = db.get(PublishTask, task_id)
        if t.status != "awaiting_confirmation":
            raise PublishError(f"任务状态为 {t.status}，必须先完成『自动填充并预览』再确认发布")
        art_id = t.article_id
    if dry_run:
        with session_scope() as db:
            db.add(PublishRecord(task_id=task_id, article_id=art_id, mode="dry_run", result="manual", detail="本地演练：未向小红书发布任何内容"))
            db.get(PublishTask, task_id).status = "pending_upload"
        return {"result": "dry_run", "message": "本地演练完成：未实际发布，作品状态不变"}
    _task_set(task_id, status="publishing")

    def job(w: BrowserWorker):
        pg = w.page()
        if _detect_challenge(pg):
            raise SecurityPause()
        pg.bring_to_front()
        btn = None
        for loc in (pg.get_by_role("button", name="发布", exact=True), pg.locator("button.publishBtn"), pg.locator('button:has-text("发布")')):
            if loc.count() > 0:
                btn = loc.first
                break
        if btn is None:
            raise PublishError("未找到『发布』按钮，请在浏览器窗口中手动点击发布后选择『已手动发布』")
        btn.click(timeout=15000)
        pg.wait_for_timeout(4000)
        if _detect_challenge(pg):
            raise SecurityPause()
        txt = pg.inner_text("body", timeout=5000)
        ok = ("发布成功" in txt) or ("success" in pg.url.lower())
        return {"ok": ok, "url": pg.url}
    try:
        r = WORKER.run_with_retry(job, 90)
    except SecurityPause:
        _task_set(task_id, status="paused_security", error="发布时出现安全验证，已暂停，请手动处理。")
        raise PublishError("发布时出现安全验证，已暂停。")
    except Exception as e:
        msg = redact(str(e))[:300]
        _task_set(task_id, status="failed", error=msg)
        with session_scope() as db:
            db.add(PublishRecord(task_id=task_id, article_id=art_id, mode="assisted_browser", result="failed", detail=msg))
        raise PublishError(f"发布失败：{msg}")
    with session_scope() as db:
        if r["ok"]:
            db.add(PublishRecord(task_id=task_id, article_id=art_id, mode="assisted_browser", result="success", note_url=r["url"], detail="辅助浏览器自动化发布（非官方 API），用户已确认"))
            db.get(PublishTask, task_id).status = "published"
            art = db.get(Article, art_id)
            art.status = "published"
            if art.topic:
                art.topic.status = "published"
        else:
            db.add(PublishRecord(task_id=task_id, article_id=art_id, mode="assisted_browser", result="failed", detail="点击发布后未检测到成功提示，请到小红书核实"))
            db.get(PublishTask, task_id).status = "failed"
            db.get(PublishTask, task_id).error = "点击发布后未检测到『发布成功』提示，请到浏览器/小红书核实后选择『手动标记』"
    return {"result": "success" if r["ok"] else "unverified", "url": r["url"]}


def mark_manual_published(task_id: int, note_url: str = "") -> None:
    """User published by hand (e.g. automation failed) — record it honestly as manual."""
    with session_scope() as db:
        t = db.get(PublishTask, task_id)
        db.add(PublishRecord(task_id=task_id, article_id=t.article_id, mode="manual", result="manual", note_url=note_url, detail="用户手动发布并标记"))
        t.status = "published"
        art = db.get(Article, t.article_id)
        art.status = "published"
        if art.topic:
            art.topic.status = "published"


def export_publish_pack(article_id: int) -> dict:
    """Export ordered 01.png..NN.png + 发布文案.txt for 0-risk manual drag-and-drop publishing."""
    with session_scope() as db:
        a = db.get(Article, article_id)
        if not a:
            raise KeyError(article_id)
        imgs = db.query(ImageAsset).filter_by(article_id=article_id, status="done").order_by(ImageAsset.position).all()
        title = a.title or ""
        body = a.body or ""
        hashtags = list(a.hashtags or [])
        src_paths = [Path(i.file_path) for i in imgs if i.file_path and Path(i.file_path).exists()]

    pack_dir = PROJECTS_DIR / f"article_{article_id}" / "publish_pack"
    pack_dir.mkdir(parents=True, exist_ok=True)
    for old in pack_dir.glob("*.png"):
        old.unlink(missing_ok=True)

    copied: list[str] = []
    for idx, src in enumerate(src_paths, 1):
        dst = pack_dir / f"{idx:02d}.png"
        shutil.copy2(src, dst)
        copied.append(str(dst))

    tag_line = " ".join(f"#{t}" for t in hashtags if t)
    full_text = f"{title}\n\n{body}" + (f"\n\n{tag_line}" if tag_line else "")
    txt_path = pack_dir / "发布文案.txt"
    txt_path.write_text(full_text, encoding="utf-8")
    return {
        "pack_dir": str(pack_dir),
        "image_count": len(copied),
        "text_file": str(txt_path),
        "title": title,
        "body": body,
        "hashtags": hashtags,
        "full_text": full_text,
    }


def open_publish_pack_folder(article_id: int) -> dict:
    """Refresh publish_pack and open it in the OS file explorer for drag-and-drop upload."""
    info = export_publish_pack(article_id)
    try:
        if hasattr(os, "startfile"):
            os.startfile(info["pack_dir"])  # type: ignore[attr-defined]
    except Exception as e:
        log.warning("open folder failed: %s", redact(str(e)))
    return info


def _dry_preview(title: str, body: str, tags: list[str], paths: list[str], out: Path):
    import base64
    from html import escape
    from playwright.sync_api import sync_playwright
    imgs = "".join(f'<img src="data:image/png;base64,{base64.b64encode(Path(p).read_bytes()).decode()}" style="width:150px;margin:4px;border-radius:8px">' for p in paths[:9])
    html = (f"<body style='font-family:Microsoft YaHei;padding:24px;width:800px'><h3>【本地演练预览 · 未连接小红书】</h3><div>{imgs}</div>"
            f"<h2>{escape(title)}</h2><p style='white-space:pre-wrap'>{escape(body)}</p><p style='color:#ff2442'>{escape(' '.join('#' + t for t in tags))}</p></body>")
    out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        br = None
        for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
            try:
                br = pw.chromium.launch(**kw)
                break
            except Exception:
                continue
        if not br:
            raise PublishError("无法启动浏览器生成预览")
        pg = br.new_page(viewport={"width": 860, "height": 900})
        pg.set_content(html)
        pg.screenshot(path=str(out), full_page=True)
        br.close()


def close_browser():
    try:
        WORKER.q.put((None, Future()))
    except Exception:
        pass
