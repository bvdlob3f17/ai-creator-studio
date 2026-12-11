"""Visual studio engine: outline → backgrounds → Chinese typesetting → PNG → QC."""
from __future__ import annotations
import re
import shutil
import zipfile
from pathlib import Path

from backend.core.config import PROJECTS_DIR, redact, now_utc
from backend.database.session import session_scope
from backend.models.tables import Article, ImageAsset, IntelligenceItem, AppSetting
from backend.providers import llm_provider as llm
from backend.providers import image_provider as imgp
from backend.services.image_generation.templates import slide_html, THEMES, W, H

ROLES6 = ["cover", "background", "data", "tech", "practice", "cta"]
VIRAL_ROLES6 = ["cover", "viral_logic", "case_matrix", "key_args", "playbook", "cta"]
ROLE_NAMES = {
    "cover": "封面",
    "background": "背景介绍",
    "data": "核心数据",
    "tech": "技术解释",
    "practice": "实际应用",
    "summary": "价值总结",
    "cta": "总结互动",
    "viral_logic": "流量密码",
    "case_matrix": "案例精华",
    "key_args": "核心论点",
    "playbook": "实操SOP",
}


def persona() -> dict:
    with session_scope() as db:
        r = db.get(AppSetting, "persona")
        return dict(r.value) if r else {}


def _sents(text: str, maxlen: int = 40) -> list[str]:
    parts = [s.strip(" 　•-·") for s in re.split(r"[。！？!?\n；;]+", text or "") if len(s.strip()) > 5]
    out = []
    for s in parts:
        s = re.sub(r"^[#>*\d\.\s、）)]+", "", s)
        s = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", "", s).strip()
        if len(s) > maxlen:
            cut = max(s.rfind("，", 0, maxlen), s.rfind(",", 0, maxlen))
            s = s[:cut] if cut > 12 else s[:maxlen]
        if s:
            out.append(s)
    return out


def _metric_from(key_data: list[str]) -> dict:
    for k in key_data or []:
        m = re.search(r"(\d[\d,\.]*\s*[kKmMwW万亿%]?)", k)
        if m:
            val = m.group(1).replace(" ", "")
            label = re.sub(r"[\d,\.]+\s*[kKmMwW万亿%]?", "", k).strip(" ：:·★") or k
            return {"value": val, "label": label[:18]}
    return {}


def _viral_roles_for(n: int) -> list[str]:
    if n <= 2:
        return ["cover", "cta"]
    if n == 6:
        return VIRAL_ROLES6[:]
    if n < 6:
        return ["cover"] + ["viral_logic", "case_matrix", "playbook", "key_args"][: n - 2] + ["cta"]
    return ["cover", "viral_logic", "case_matrix", "key_args", "playbook", "key_args", "playbook"][: n - 1] + ["cta"]


def _build_viral_fallback_outline(title: str, body: str, sec: dict, roles: list[str], src: str) -> list[dict]:
    preset = sec.get("_slide_plan")
    if isinstance(preset, list) and len(preset) >= 2:
        by_role = {}
        for item in preset:
            if isinstance(item, dict) and item.get("role"):
                by_role.setdefault(item["role"], []).append(item)
        used_idx: dict[str, int] = {}
        specs: list[dict] = []
        for idx, r in enumerate(roles):
            bucket = by_role.get(r) or []
            pos = used_idx.get(r, 0)
            chosen = bucket[pos] if pos < len(bucket) else (preset[idx] if idx < len(preset) and isinstance(preset[idx], dict) else {})
            used_idx[r] = pos + 1
            spec = {
                "role": r,
                "kicker": str(chosen.get("kicker") or ""),
                "title": (title[:20] if r == "cover" and title else str(chosen.get("title") or ROLE_NAMES.get(r, "要点")))[:28],
                "subtitle": str(chosen.get("subtitle") or "")[:58],
                "points": [str(p)[:48] for p in (chosen.get("points") or []) if str(p).strip()][:4],
                "metric": chosen.get("metric") if isinstance(chosen.get("metric"), dict) and chosen["metric"].get("value") else {},
                "callout": str(chosen.get("callout") or "")[:58],
                "swipe_hint": str(chosen.get("swipe_hint") or ("左滑看共性规律 + 实操SOP →" if r == "cover" else ""))[:26],
                "source": src if r in ("cover", "case_matrix") else "",
            }
            specs.append(spec)
        return specs

    hook = _sents(sec.get("hook", ""), 46)
    vcommon = _sents(sec.get("viral_common", ""), 44)
    core = _sents(sec.get("core", ""), 44)
    tech = _sents(sec.get("tech", ""), 44)
    prac = _sents(sec.get("practice", ""), 44)
    cta_s = _sents(sec.get("cta", ""), 50)
    allp = _sents(body, 44)
    pools = {
        "viral_logic": vcommon[:3] or allp[:3],
        "case_matrix": core[:4] or allp[1:5],
        "key_args": tech[:4] or core[:4] or allp[2:6],
        "playbook": prac[:3] or allp[3:6],
    }
    titles_map = {
        "viral_logic": "为什么这几篇容易被收藏？",
        "case_matrix": "几个真实案例的做法与变现",
        "key_args": "提炼出的几条核心经验",
        "playbook": "普通人可以先试的 3 步",
    }
    specs = []
    for r in roles:
        if r == "cover":
            specs.append({
                "role": r,
                "kicker": "笔记复盘",
                "title": title[:20],
                "subtitle": (hook[0] if hook else (allp[0] if allp else ""))[:46],
                "points": [],
                "metric": {},
                "callout": "",
                "swipe_hint": "往左滑看笔记 →",
                "source": src,
            })
        elif r == "cta":
            specs.append({
                "role": r,
                "kicker": "写在最后",
                "title": "先跑通小事，再慢慢放大",
                "subtitle": (cta_s[0] if cta_s else "这几个方向你最想先试哪一个？评论区聊聊"),
                "points": (prac[:2] + tech[:1])[:3] or allp[:3],
                "metric": {},
                "callout": "挑一个最小切口先动手试一遍，比光看合集有用",
                "swipe_hint": "",
                "source": "",
            })
        else:
            specs.append({
                "role": r,
                "kicker": ROLE_NAMES.get(r, "核心经验"),
                "title": titles_map.get(r, "要点"),
                "subtitle": "",
                "points": pools.get(r, allp[:3])[:4],
                "metric": {},
                "callout": "避坑提醒：先做最小版本给真人用起来，别一上来憋大系统" if r == "playbook" else "",
                "swipe_hint": "",
                "source": src if r == "case_matrix" else "",
            })
    return specs


def build_outline(article_id: int, n: int = 6) -> list[dict]:
    """Return slide specs. LLM-planned when available, deterministic otherwise."""
    with session_scope() as db:
        a = db.get(Article, article_id)
        it = db.get(IntelligenceItem, a.topic.intelligence_id) if a.topic and a.topic.intelligence_id else None
        sec = dict(a.sections or {})
        title, body, tags, cat, vtpl = a.title, a.body, list(a.hashtags or []), a.category, a.visual_template
        refs = list(a.references_json or [])
        kd = list(it.key_data) if it else []
    n = max(2, min(8, n))
    src = refs[0]["name"] if refs else ""
    is_viral = (vtpl in ("memo_note", "editorial_paper", "case_breakdown")) or (cat == "AI商业") or bool(sec.get("_slide_plan"))
    if is_viral:
        roles = _viral_roles_for(n)
    else:
        roles = ROLES6[:] if n == 6 else (["cover"] + ["background", "data", "tech", "practice", "tech", "practice"][: n - 2] + ["cta"] if n > 2 else ["cover", "cta"])
        if n < 6:
            roles = ["cover"] + ["background", "tech", "practice", "data"][: n - 2] + ["cta"]
    specs: list[dict] = []
    plan = None
    if llm.llm_available():
        try:
            if is_viral:
                plan = llm.chat_json(
                    "你是小红书真实分享型创作者的排版助手。把这篇复盘笔记拆成干净、克制、像手机备忘录/手记一样的竖版 3:4 轮播图大纲（去掉一切营销号口号与 AI 味）。\n"
                    "硬性要求：每页文字极简：标题≤14字，每页最多4条要点、每条≤34字，可用「短标签｜核心内容」；严禁出现“底层逻辑/SOP/流量密码/防走丢/建议先收藏”，严禁编造数字。\n"
                    f"输出 JSON {{\"slides\":[{{\"role\":..,\"kicker\":..,\"title\":..,\"subtitle\":..,\"points\":[..],\"metric\":{{\"value\":\"仅文案已有数字,否则空\",\"label\":..}},\"callout\":\"底部避坑/笔记提示或空\",\"swipe_hint\":\"仅cover填如'往左滑看笔记 →',否则空\"}}]}}，"
                    f"页面角色依次为 {roles}：\n"
                    "- cover=手记封面（自然标题+一句真实引子+克制引导语）\n"
                    "- viral_logic=为什么被收藏（大白话拆解这几篇做对了什么）\n"
                    "- case_matrix=几个真实案例（横向浓缩方向/做法/盈利）\n"
                    "- key_args=提炼出的经验（最值得记住的3-4条实操认知）\n"
                    "- playbook=具体怎么试（3步普通人能动手的小步骤+底部避坑callout）\n"
                    "- cta=写在最后（3条复盘小结+subtitle放自然提问）。",
                    f"标题：{title}\n正文：{body}", max_tokens=2600,
                )
            else:
                plan = llm.chat_json(
                    "你是小红书图文设计师。把文案拆成图片文字。每页文字必须极简：标题≤14字，每个要点≤28字，每页最多4个要点，只使用文案已有事实与数字，不得新增。"
                    f"输出 JSON {{\"slides\":[{{\"role\":..,\"title\":..,\"subtitle\":..,\"points\":[..],\"metric\":{{\"value\":\"仅文案中已有数字,否则空\",\"label\":..}}}}]}}，页面角色依次为 {roles}（cover=封面：title是吸睛标题≤16字、subtitle一句钩子；"
                    "background=发生了什么；data=核心数据；tech=技术解释；practice=实际应用/怎么用；cta=结尾互动页：points放3个要点总结，subtitle放一个互动提问）。",
                    f"标题：{title}\n正文：{body}\n关键数据：{kd}", max_tokens=2200)
        except Exception:
            plan = None
    if isinstance(plan, list):
        plan = {"slides": plan}
    if isinstance(plan, dict) and isinstance(plan.get("slides"), list) and len(plan["slides"]) >= n:
        for i, s in enumerate(plan["slides"][:n]):
            specs.append({
                "role": roles[i],
                "kicker": str(s.get("kicker", ""))[:18],
                "title": str(s.get("title", ""))[:30],
                "subtitle": str(s.get("subtitle", ""))[:60],
                "points": [str(p)[:48] for p in (s.get("points") or []) if str(p).strip()][:4],
                "metric": s.get("metric") if isinstance(s.get("metric"), dict) and s["metric"].get("value") else {},
                "callout": str(s.get("callout", ""))[:58],
                "swipe_hint": str(s.get("swipe_hint", ""))[:26],
                "source": src if roles[i] in ("cover", "data", "background", "case_matrix") else "",
            })
    elif is_viral:
        specs = _build_viral_fallback_outline(title, body, sec, roles, src)
    else:
        core, tech, prac, hook, cta = (_sents(sec.get(k, "")) for k in ("core", "tech", "practice", "hook", "cta"))
        allp = _sents(body)
        pools = {"background": core[:4] or allp[:4], "data": core[1:4] or allp[1:4], "tech": tech[:4] or allp[2:6], "practice": prac[:4] or allp[3:7]}
        for r in roles:
            if r == "cover":
                specs.append({"role": r, "title": title[:24], "subtitle": (hook[0] if hook else (allp[0] if allp else ""))[:44], "points": [], "metric": {}, "source": src})
            elif r == "cta":
                specs.append({"role": r, "title": "一句话总结", "subtitle": (_sents(sec.get("cta", ""), 50) or ["你怎么看？评论区聊聊～"])[0], "points": (allp[:3] if allp else []), "metric": {}, "source": ""})
            else:
                m = _metric_from(kd) if r == "data" else {}
                pts = pools.get(r, allp[:3])
                if r == "data" and kd:
                    pts = [k for k in kd if k and (not m or m["value"] not in k)][:4] or pts
                specs.append({"role": r, "title": {"background": "发生了什么", "data": "数据一览", "tech": "技术解读", "practice": "怎么用"}.get(r, "要点"), "subtitle": "", "points": pts, "metric": m, "source": src if r in ("background", "data") else ""})
    for s in specs:
        if not s["points"] and s["role"] != "cover":
            s["points"] = ["（该页内容待补充，可在右侧面板编辑）"]
    return specs


def build_image_prompt(
    title: str,
    body: str = "",
    cat: str = "",
    tpl: str = "memo_note",
    render_mode: str = "photo_card",
) -> str:
    """Build a candid 35mm everyday-photography prompt (never neon/abstract AI slop)."""
    text = f"{title} {cat} {body[:300]}".lower()
    if re.search(r"代码|开发|app|小程序|github|cursor|编程|工具|python|react|部署", text):
        scene = (
            "Candid natural daylight overhead photo of a tidy warm oak desk, silver laptop edge, "
            "ceramic mug of iced americano, open cream paper notebook with a black gel pen, "
            "soft morning window blinds shadow, Fujifilm Classic Chrome 35mm film grain, shallow depth of field"
        )
    elif re.search(r"变现|副业|赚钱|接单|营收|商业|案例|收入|自由职业", text):
        scene = (
            "Warm sunlit corner cafe table photography, open linen-bound journal, fountain pen, "
            "matte stoneware latte cup, gentle afternoon window light and plant leaf shadows, "
            "candid lifestyle shot on 35mm lens, natural muted tones"
        )
    elif re.search(r"提示词|教程|效率|笔记|写作|指南|框架|复盘|学习", text):
        scene = (
            "Minimalist sunlit study desk flatlay, open cream dotted notebook, pastel yellow highlighter, "
            "minimalist desk lamp, soft linen desk mat, calm morning daylight, "
            "authentic Japanese magazine photography aesthetic"
        )
    else:
        scene = (
            "Minimalist warm sunlit home workspace desk by a window, ceramic cup, folded paper notes, "
            "subtle plant shadow on matte cream wall, candid everyday photography, "
            "natural soft lighting, 35mm film texture"
        )

    if llm.llm_available() and (title or body):
        try:
            custom = llm.chat(
                [
                    {
                        "role": "system",
                        "content": (
                            "Convert the Chinese article topic into a short English candid-photography scene description "
                            "(25-45 words) suitable for a Xiaohongshu lifestyle/productivity cover photo. "
                            "Rules: real everyday desk/cafe/notebook objects in natural daylight, 35mm film aesthetic; "
                            "strictly NO neon, NO glowing brain, NO hologram, NO 3D render, NO futuristic sci-fi, NO text/letters."
                        ),
                    },
                    {"role": "user", "content": f"Title: {title}\nSummary: {body[:240]}"},
                ],
                temperature=0.5,
                max_tokens=140,
                timeout=20,
            ).strip().strip('"').replace("\n", " ")
            bad = ("neon", "hologram", "cyberpunk", "futuristic", "3d", "glowing brain", "abstract tech")
            if 15 <= len(custom) <= 320 and not any(b in custom.lower() for b in bad):
                scene = custom.rstrip(".")
        except Exception:
            pass

    if render_mode == "full_bg":
        tail = (
            ", generous uncluttered calm negative space in the middle for typography, "
            "soft out-of-focus background, realistic candid photography, "
            "no text, no letters, no numbers, no logos, no watermarks, no neon glow, vertical 3:4"
        )
    else:
        tail = (
            ", realistic candid photography, natural material imperfections, clean composition, "
            "no text, no letters, no numbers, no logos, no watermarks, no neon glow, no sci-fi hologram, aspect ratio 4:3"
        )
    return scene + tail


def _bg_prompt(title: str, cat: str, tpl: str) -> str:
    return build_image_prompt(title, "", cat, tpl, render_mode="photo_card")


_browser_ctx = {}


def _launch(pw):
    errs = []
    for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
        try:
            return pw.chromium.launch(**kw)
        except Exception as e:
            errs.append(f"{kw or 'bundled'}: {str(e)[:100]}")
    raise RuntimeError("无法启动浏览器渲染：" + " | ".join(errs))


FIT_JS = """() => { const m=document.querySelector('.main'); if(!m) return 0; let n=0;
 const over=()=>m.scrollHeight>m.clientHeight+2;
 while(over() && n<8){ n++; const pf=m.querySelector('.photo-frame'); if(pf && pf.clientHeight>360){ pf.style.height=(pf.clientHeight-36)+'px'; } m.querySelectorAll('.pt,.pt-head,.pt-body,.h2,.title,.sub,.metric b,.callout,.swipe-pill').forEach(e=>{const fs=parseFloat(getComputedStyle(e).fontSize); e.style.fontSize=(fs*0.92)+'px'}); }
 return n; }"""


def render_html_batch(jobs: list[tuple[str, str]]) -> list[dict]:
    """jobs: [(html, out_path)] → [{ok, shrink, error}]"""
    results = []
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = _launch(pw)
            ctx = br.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
            for html, out in jobs:
                try:
                    pg = ctx.new_page()
                    pg.set_content(html, wait_until="load")
                    pg.evaluate("document.fonts.ready")
                    shrink = pg.evaluate(FIT_JS)
                    Path(out).parent.mkdir(parents=True, exist_ok=True)
                    pg.screenshot(path=out, clip={"x": 0, "y": 0, "width": W, "height": H})
                    pg.close()
                    results.append({"ok": True, "shrink": shrink, "engine": "chromium"})
                except Exception as e:
                    results.append({"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"})
            br.close()
        return results
    except Exception as e:
        err = str(e)[:200]
    # Pillow fallback
    out_res = []
    for html, out in jobs:
        try:
            _pillow_fallback(html, out)
            out_res.append({"ok": True, "shrink": 0, "engine": "pillow_fallback", "note": f"Chromium 不可用，使用 Pillow 简化排版：{err}"})
        except Exception as e:
            out_res.append({"ok": False, "error": f"渲染失败：{err}; Pillow: {e}"})
    return out_res


def _pillow_fallback(html: str, out: str):
    from PIL import Image, ImageDraw, ImageFont
    import html as H_
    texts = [H_.unescape(t.strip()) for t in re.findall(r">([^<>]{2,})<", html.split("</style>")[-1])]
    img = Image.new("RGB", (W, H), "#F6F7FF")
    d = ImageDraw.Draw(img)
    f = None
    for fp in (
        "C:/Windows/Fonts/msyhbd.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    ):
        if Path(fp).exists():
            try:
                f = ImageFont.truetype(fp, 52)
                break
            except Exception:
                pass
    if f is None:
        f = ImageFont.load_default()
    y = 120
    for t in texts[:14]:
        for i in range(0, len(t), 16):
            d.text((84, y), t[i:i + 16], fill="#14162B", font=f)
            y += 78
        y += 20
        if y > H - 150:
            break
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out)


def _out_path(article_id: int, position: int, version: int) -> Path:
    return PROJECTS_DIR / f"article_{article_id}" / f"slide_{position + 1:02d}_v{version}.png"


def _check_png(path: str) -> tuple[int, int]:
    from PIL import Image
    with Image.open(path) as im:
        return im.size


def render_images(image_ids: list[int], rl=None) -> list[dict]:
    pers = persona()
    jobs, meta = [], []
    with session_scope() as db:
        rows = [db.get(ImageAsset, i) for i in image_ids]
        total = db.query(ImageAsset).filter_by(article_id=rows[0].article_id).count() if rows else 0
        for r in rows:
            r.version += 1
            out = _out_path(r.article_id, r.position, r.version)
            html = slide_html(r.template, r.spec, r.role, r.position, total, pers, r.bg_path, seed=r.article_id * 100 + r.position)
            jobs.append((html, str(out)))
            meta.append((r.id, str(out)))
    res = render_html_batch(jobs)
    out_list = []
    log_msgs = []
    with session_scope() as db:
        for (iid, out), rr in zip(meta, res):
            r = db.get(ImageAsset, iid)
            if rr.get("ok"):
                try:
                    w, h = _check_png(out)
                    r.width, r.height = w, h
                    r.file_path, r.status = out, "done"
                    r.error = ""
                    note = []
                    if rr.get("shrink"):
                        note.append(f"文字较多，已自动缩小字号 {rr['shrink']} 次以适配版面")
                    if rr.get("note"):
                        note.append(rr["note"])
                    if (w, h) != (W, H):
                        note.append(f"尺寸异常 {w}x{h}")
                    r.error = "；".join(note)
                except Exception as e:
                    r.status, r.error = "failed", f"输出文件校验失败：{e}"
            else:
                r.status, r.error = "failed", rr.get("error", "未知错误")
            log_msgs.append((r.status == "done", f"第 {r.position + 1} 页：{r.status} {r.error}"))
            out_list.append({"id": iid, "status": r.status, "error": r.error})
    if rl:
        for ok_flag, msg in log_msgs:
            (rl.info if ok_flag else rl.error)(msg)
    return out_list


def generate_set(
    article_id: int,
    template: str | None = None,
    n: int = 6,
    use_ai_bg: bool = False,
    render_mode: str = "pure_note",
    bg_prompt: str = "",
    cover_only_bg: bool = True,
    image_cfg_id: int | None = None,
    rl=None,
) -> dict:
    """(Re)build the whole slide set for an article. Old rows are replaced; old PNGs stay on disk."""
    log = rl.info if rl else (lambda *_: None)
    warn = rl.warn if rl else (lambda *_: None)
    if render_mode not in ("pure_note", "photo_card", "full_bg"):
        render_mode = "pure_note"
    if use_ai_bg and render_mode == "pure_note":
        render_mode = "photo_card"
    need_bg = render_mode in ("photo_card", "full_bg")

    with session_scope() as db:
        a = db.get(Article, article_id)
        if not a:
            raise KeyError(article_id)
        tpl = template or a.visual_template or "memo_note"
        a.visual_template = tpl
        title, body, cat = a.title, a.body or "", a.category
    log(f"图片大纲：模板 {THEMES[tpl]['name']}，模式 {render_mode}，{n} 张")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(0, f"规划 {n} 页图片大纲...")
    specs = build_outline(article_id, n)
    if rl and hasattr(rl, "step_done"):
        rl.step_done(0, f"已生成 {len(specs)} 页大纲")
    bg_cover = bg_content = ""
    bg_mode, bg_note = "procedural", ""
    final_prompt = ""
    if rl and hasattr(rl, "step_start"):
        rl.step_start(1, "准备视觉背景素材..." if need_bg else "纯手记排版（跳过 AI 底图）")
    cfg = imgp.get_image_config(image_cfg_id) if need_bg else None
    if need_bg and cfg and cfg["provider"] != "none":
        try:
            final_prompt = bg_prompt.strip() or build_image_prompt(title, body, cat, tpl, render_mode=render_mode)
            log(f"调用图像服务「{cfg['name']}」生成自然实拍风封面图…")
            bg_cover, _ = imgp.generate_background(final_prompt, cfg)
            bg_mode = "ai_generated"
            if render_mode == "full_bg" and not cover_only_bg:
                try:
                    content_prompt = build_image_prompt(title, body, cat, tpl, render_mode="full_bg")
                    bg_content, _ = imgp.generate_background(content_prompt, cfg)
                except imgp.ImageProviderError as e:
                    bg_content = ""
                    warn(f"内容页背景生成失败，内页保持纯净排版：{redact(str(e))[:120]}")
        except imgp.ImageProviderError as e:
            bg_note = f"封面图生成失败，已自动切换为纯手记排版：{redact(str(e))[:180]}"
            warn(bg_note)
    elif need_bg:
        warn("未配置图像生成服务，使用纯手记排版（procedural）")
    if rl and hasattr(rl, "step_done"):
        rl.step_done(1, "AI 实拍封面已就绪" if bg_cover else "使用内置干净纸张底纹")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(2, f"生成 {len(specs)} 页中文 HTML 排版...")
    ids = []
    with session_scope() as db:
        for old in db.query(ImageAsset).filter_by(article_id=article_id).all():
            db.delete(old)
        db.flush()
        for i, s in enumerate(specs):
            spec_clean = {k: v for k, v in s.items() if k != "role"}
            if s["role"] == "cover" and bg_cover:
                spec_clean["layout_mode"] = render_mode
                if final_prompt:
                    spec_clean["bg_prompt"] = final_prompt
            elif s["role"] != "cover" and bg_content:
                spec_clean["layout_mode"] = "full_bg"
            else:
                spec_clean["layout_mode"] = "pure_note"
            slide_bg = bg_cover if s["role"] == "cover" else bg_content
            row = ImageAsset(
                article_id=article_id,
                position=i,
                role=s["role"],
                template=tpl,
                spec=spec_clean,
                bg_path=slide_bg or "",
                bg_mode=bg_mode if slide_bg else "procedural",
                status="pending",
            )
            db.add(row)
            db.flush()
            ids.append(row.id)
    if rl and hasattr(rl, "step_done"):
        rl.step_done(2, f"已写入 {len(ids)} 页排版")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(3, "无头浏览器渲染 1080×1440 PNG...")
    res = render_images(ids, rl)
    ok = sum(1 for r in res if r["status"] == "done")
    if rl and hasattr(rl, "step_done"):
        rl.step_done(3, f"渲染完成 {ok}/{len(res)} 张")
    if rl and hasattr(rl, "step_start"):
        rl.step_start(4, "校验输出尺寸与文件...")
    if rl and hasattr(rl, "step_done"):
        rl.step_done(4, f"通过 {ok}/{len(res)} 张 1080×1440")
    return {"ids": ids, "ok": ok, "failed": len(res) - ok, "bg_mode": bg_mode, "render_mode": render_mode, "note": bg_note, "_status": "success" if ok == len(res) else ("partial" if ok else "failed")}


def reorder(article_id: int, ordered_ids: list[int]) -> None:
    """Reorder slides, then re-render page numbers so each PNG shows the right index."""
    with session_scope() as db:
        rows = {r.id: r for r in db.query(ImageAsset).filter_by(article_id=article_id).all()}
        if set(ordered_ids) != set(rows):
            raise ValueError("顺序列表与现有图片不一致")
        for pos, iid in enumerate(ordered_ids):
            rows[iid].position = pos
    render_images(ordered_ids)


def export_zip(article_id: int) -> Path:
    with session_scope() as db:
        rows = db.query(ImageAsset).filter_by(article_id=article_id, status="done").order_by(ImageAsset.position).all()
        files = [(r.position, r.file_path) for r in rows if Path(r.file_path).exists()]
    if not files:
        raise ValueError("没有可导出的图片")
    out = PROJECTS_DIR / f"article_{article_id}" / f"export_{now_utc().strftime('%Y%m%d%H%M%S')}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for pos, f in files:
            z.write(f, f"{pos + 1:02d}.png")
    return out
