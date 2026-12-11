"""HTML/CSS/SVG slide templates rendered to 1080x1440 PNG by headless Chromium (Pillow fallback).
All Chinese text is typeset here — never drawn by an image model."""
from __future__ import annotations
import base64
import random
from html import escape
from pathlib import Path

W, H = 1080, 1440

THEMES = {
    "memo_note": dict(name="备忘录手记风（去AI味推荐）", bg="#FAF8F4", fg="#1F1F1F", sub="#6B665E", accent="#D97706", accent2="#B45309", card="#FFFFFF", dark=False, serif=False, minimal=True),
    "editorial_paper": dict(name="极简白纸排版（杂志风）", bg="#F8F8F6", fg="#141414", sub="#666666", accent="#B91C1C", accent2="#334155", card="#FFFFFF", dark=False, serif=True, minimal=True),
    "case_breakdown": dict(name="爆款案例拆解（暖纸版）", bg="#FAF7F2", fg="#18181B", sub="#646473", accent="#BE123C", accent2="#D97706", card="#FFFFFF", dark=False, serif=False, minimal=True),
    "knowledge_card": dict(name="AI 技术知识卡片", bg="#F6F7FF", fg="#14162B", sub="#5A5E7A", accent="#6D5EF5", accent2="#FF4D5E", card="#FFFFFF", dark=False, serif=False, minimal=False),
    "news_flash": dict(name="AI 新闻快讯", bg="#FFF8F2", fg="#1A1412", sub="#6B5A52", accent="#FF3B4E", accent2="#FF9A3C", card="#FFFFFF", dark=False, serif=False, minimal=False),
    "github_project": dict(name="GitHub 开源项目推荐", bg="#0D1117", fg="#E6EDF3", sub="#8B949E", accent="#58A6FF", accent2="#3FB950", card="#161B22", dark=True, serif=False, minimal=False),
    "tool_tutorial": dict(name="AI 工具教程", bg="#F1F8F5", fg="#10231C", sub="#52695F", accent="#12B981", accent2="#6D5EF5", card="#FFFFFF", dark=False, serif=False, minimal=False),
    "model_benchmark": dict(name="大模型对比测评", bg="#EEF2FB", fg="#0F1B3D", sub="#55608A", accent="#2F6BFF", accent2="#00B8A9", card="#FFFFFF", dark=False, serif=False, minimal=False),
    "trend_analysis": dict(name="AI 行业趋势分析", bg="#0E1128", fg="#F4F1EA", sub="#A7A9C4", accent="#FF6B5E", accent2="#F4C95D", card="#181C3A", dark=True, serif=True, minimal=False),
}


def _bg_svg(seed: int, th: dict) -> str:
    if th.get("minimal"):
        # Clean matte paper / ultra-subtle ruled editorial background (no AI blobs or dot grids)
        return (
            f'<svg class="bgsvg" xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
            f'<rect width="{W}" height="{H}" fill="{th["bg"]}"/>'
            f'<rect x="52" y="52" width="{W - 104}" height="{H - 104}" rx="18" fill="none" stroke="rgba(20,20,20,0.06)" stroke-width="1.5"/>'
            f'</svg>'
        )
    rnd = random.Random(seed)
    blobs = []
    for i in range(3):
        cx, cy = rnd.randint(0, W), rnd.randint(0, H)
        r = rnd.randint(380, 640)
        col = th["accent"] if i % 2 == 0 else th["accent2"]
        op = 0.22 if th["dark"] else 0.16
        blobs.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{col}" opacity="{op}" filter="url(#bl)"/>')
    dot = "#FFFFFF" if th["dark"] else "#14162B"
    return (f'<svg class="bgsvg" xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><defs>'
            f'<filter id="bl" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="90"/></filter>'
            f'<pattern id="dots" width="36" height="36" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.6" fill="{dot}" opacity="{0.10 if th["dark"] else 0.07}"/></pattern></defs>'
            f'<rect width="{W}" height="{H}" fill="{th["bg"]}"/>{"".join(blobs)}<rect width="{W}" height="{H}" fill="url(#dots)"/></svg>')


def _photo_data_uri(path: str) -> str:
    p = Path(path)
    if not p.exists():
        return ""
    mime = "image/png" if p.suffix.lower() == ".png" else ("image/webp" if p.suffix.lower() == ".webp" else "image/jpeg")
    b64 = base64.b64encode(p.read_bytes()).decode()
    return f"data:{mime};base64,{b64}"


def _bg_img(path: str, th: dict, heavy: bool) -> str:
    uri = _photo_data_uri(path)
    if not uri:
        return ""
    scrim = th["bg"]
    a = 0.80 if heavy else 0.42
    return (f'<div class="bgimg" style="background-image:url({uri})"></div>'
            f'<div class="scrim" style="background:linear-gradient(180deg,{scrim}{int(a*255):02X} 0%,{scrim}{int((a-0.16)*255):02X} 45%,{scrim}{int(min(a+0.12,1)*255):02X} 100%)"></div>')


COMMON_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1080px;height:1440px;overflow:hidden}
body{position:relative;font-family:var(--font),'Noto Sans SC','Microsoft YaHei','SimHei',sans-serif;color:var(--fg);background:var(--bg);-webkit-font-smoothing:antialiased}
.bgsvg,.bgimg,.scrim{position:absolute;left:0;top:0;width:1080px;height:1440px}
.bgimg{background-size:cover;background-position:center}
.wrap{position:absolute;left:0;top:0;width:1080px;height:1440px;padding:88px 84px 64px;display:flex;flex-direction:column}
.top{display:flex;align-items:center;justify-content:space-between;height:64px;flex:none}
.chip{display:inline-flex;align-items:center;gap:10px;padding:12px 26px;border-radius:999px;font-size:30px;font-weight:700;color:#fff;background:var(--accent);letter-spacing:1px}
.pageno{font-size:30px;font-weight:700;color:var(--sub);letter-spacing:2px}
.main{flex:1;min-height:0;display:flex;flex-direction:column;justify-content:center;overflow:hidden}
.main.top-aligned{justify-content:flex-start;padding-top:36px}
.source{flex:none;font-size:26px;color:var(--sub);margin-bottom:18px}
.foot{flex:none;display:flex;align-items:center;justify-content:space-between;padding-top:22px;border-top:2px solid var(--line);font-size:26px;color:var(--sub)}
.logo{font-weight:900;font-size:30px;color:var(--fg);display:flex;align-items:center;gap:12px}
.logo i{display:block;width:34px;height:34px;border-radius:10px;background:linear-gradient(135deg,var(--brand),var(--accent2))}
.copy{font-size:22px;opacity:.85}
.title,.h2,.pt>div:last-child,.sub{overflow-wrap:anywhere;word-break:break-word}
.title{font-weight:900;line-height:1.22;letter-spacing:1px;text-wrap:balance}
.sub{color:var(--sub);line-height:1.6;margin-top:34px}
.h2{font-weight:900;line-height:1.25;margin-bottom:34px;text-wrap:balance}
.photo-frame{width:100%;height:540px;border-radius:24px;background-size:cover;background-position:center;border:1.5px solid rgba(20,20,20,.08);margin-bottom:34px;flex:none}
.pg-corner{position:absolute;right:84px;bottom:48px;font-size:24px;font-weight:600;color:var(--sub);opacity:.72;letter-spacing:2px}
.pt{background:var(--card);border-radius:34px;padding:28px 34px;margin-bottom:20px;display:flex;gap:24px;align-items:flex-start;line-height:1.5;font-weight:600;border:2px solid var(--line);box-shadow:0 10px 30px var(--shadow)}
.pt .n{flex:none;min-width:62px;height:62px;padding:0 16px;border-radius:50%;background:var(--accent);color:#fff;font-weight:900;display:flex;align-items:center;justify-content:center;font-size:30px;margin-top:2px;white-space:nowrap}
.pt-content{flex:1;min-width:0}
.pt-head{font-weight:900;color:var(--accent);margin-bottom:6px;line-height:1.3}
.pt-body{color:var(--fg);font-weight:600;line-height:1.5}
.metric{display:flex;align-items:baseline;gap:20px;margin-bottom:30px;flex-wrap:wrap}
.metric b{font-size:200px;line-height:1;font-weight:900;color:var(--accent);letter-spacing:-4px}
.metric span{font-size:40px;font-weight:700;color:var(--sub)}
.cover-metric{display:inline-flex;align-items:baseline;gap:18px;padding:18px 30px;border-radius:24px;background:var(--card);border:2px solid var(--line);box-shadow:0 12px 32px var(--shadow);margin-bottom:34px;align-self:flex-start}
.cover-metric b{font-size:74px;line-height:1;font-weight:900;color:var(--accent)}
.cover-metric span{font-size:30px;font-weight:700;color:var(--sub)}
.swipe-pill{display:inline-flex;align-items:center;gap:10px;margin-top:44px;padding:16px 32px;border-radius:999px;background:var(--fg);color:var(--bg);font-size:30px;font-weight:800;letter-spacing:1px;align-self:flex-start}
.callout{margin-top:16px;padding:24px 30px;border-radius:24px;background:rgba(245,158,11,.13);border:2px solid rgba(245,158,11,.42);color:var(--fg);font-size:30px;font-weight:700;line-height:1.45}
"""

THEME_CSS = {
    "memo_note": ".top{border-bottom:1.5px solid #E8E2D6;padding-bottom:18px;height:auto}.chip{background:transparent;color:#78716C;padding:0;font-size:26px;font-weight:600;letter-spacing:.5px}.pageno{font-size:24px;color:#A8A29E;font-weight:500}.title{font-weight:900;letter-spacing:0;background:linear-gradient(180deg,transparent 62%,#FEF08A 62%,#FEF08A 94%,transparent 94%);display:inline;padding:0 6px;box-decoration-break:clone;-webkit-box-decoration-break:clone}.h2{font-weight:900;border-bottom:4px solid #FEF08A;padding-bottom:10px;display:inline-block}.pt{background:transparent;border:0;border-bottom:1.5px solid #EBE5D9;border-radius:0;box-shadow:none;padding:24px 6px;margin-bottom:8px}.pt:last-of-type{border-bottom:0}.pt .n{background:transparent;color:var(--accent);min-width:52px;height:auto;padding:2px 6px 0 0;border-radius:0;font-size:28px;font-weight:800;justify-content:flex-start}.pt-head{color:#1F1F1F;font-weight:800}.pt-body{color:#3F3F46;font-weight:500}.cover-metric{box-shadow:none;border:1.5px solid #E8E2D6;background:#FFFFFF}.cover-metric b{color:#B45309;font-size:64px}.swipe-pill{background:transparent;color:#78716C;padding:0;margin-top:38px;font-size:26px;font-weight:600;letter-spacing:.5px}.callout{background:#FEF9E7;border:1.5px solid #F3E4B8;border-radius:16px;font-size:28px;font-weight:600;color:#57534E}.foot{border-top:1.5px solid #E8E2D6;font-size:22px;color:#A8A29E}",
    "editorial_paper": ".top{border-bottom:1px solid #D6D3CD;padding-bottom:18px;height:auto}.chip{background:transparent;color:var(--accent);padding:0;font-size:26px;font-weight:700;letter-spacing:2px}.pageno{font-size:24px;color:#78716C;font-family:Georgia,serif}.title{font-family:'Noto Serif SC','SimSun',serif;font-weight:900;letter-spacing:0}.h2{font-family:'Noto Serif SC','SimSun',serif;font-weight:900;border-left:5px solid var(--accent);padding-left:22px}.pt{background:#FFFFFF;border:1px solid #E5E5E0;border-left:4px solid var(--accent);border-radius:10px;box-shadow:none;padding:26px 30px;margin-bottom:18px}.pt .n{background:transparent;color:var(--accent);min-width:48px;height:auto;padding:2px 4px 0 0;border-radius:0;font-family:Georgia,serif;font-size:30px;font-weight:900;justify-content:flex-start}.pt-head{color:#141414}.pt-body{color:#333333;font-weight:500}.cover-metric{box-shadow:none;border:1px solid #E5E5E0;border-radius:12px}.swipe-pill{background:transparent;color:#525252;padding:0;margin-top:38px;font-size:26px;font-weight:600}.callout{background:#FFFDF7;border:1px solid #E5D5B5;border-radius:12px;font-size:28px;font-weight:600}.foot{border-top:1px solid #D6D3CD;font-size:22px;color:#888888}",
    "case_breakdown": ".top{border-bottom:1.5px solid #EAE2D6;padding-bottom:18px;height:auto}.chip{background:transparent;color:var(--accent);padding:0;font-size:28px;font-weight:800}.title{font-weight:900;letter-spacing:0}.pt{border-radius:18px;border:1.5px solid #EAE2D6;border-left:6px solid var(--accent);box-shadow:0 4px 14px rgba(24,24,27,.04)}.pt:nth-child(even){border-left-color:var(--accent2)}.pt .n{background:transparent;color:var(--accent);border-radius:0;min-width:52px;padding:2px 4px 0 0;justify-content:flex-start;font-size:26px}.pt:nth-child(even) .n{background:transparent;color:var(--accent2)}.metric b{color:var(--accent)}.cover-metric{box-shadow:none;border:1.5px solid #EAE2D6}.swipe-pill{background:transparent;color:var(--sub);padding:0;font-size:26px;font-weight:700}.callout{background:#FFFBEB;border:1.5px solid #FDE68A;border-radius:16px;font-size:28px;font-weight:600}",
    "knowledge_card": ".chip{background:var(--accent)}.pt{border-color:#E6E8FA}.title{color:var(--fg)}.title em{font-style:normal;color:var(--accent)}.deco{position:absolute;right:-120px;top:380px;width:520px;height:520px;border-radius:120px;border:3px solid var(--accent);opacity:.18;transform:rotate(18deg)}",
    "news_flash": ".top{border-bottom:8px solid var(--accent);padding-bottom:22px;height:auto}.chip{border-radius:10px;font-size:34px;padding:10px 24px}.title{border-left:18px solid var(--accent);padding-left:36px;font-weight:900}.pt{border-radius:6px;box-shadow:none;border:0;border-bottom:3px solid #E9D9CF;background:transparent;padding:26px 6px}.pt .n{border-radius:6px;background:var(--fg);width:54px;height:54px;font-size:30px}.sub{padding-left:54px}",
    "github_project": ".chip{background:transparent;border:2px solid var(--accent);color:var(--accent);border-radius:10px;font-family:Consolas,'Courier New',monospace}.pt{border-radius:14px;box-shadow:none;border-color:#30363D}.pt .n{border-radius:8px;background:#238636;font-family:Consolas,monospace}.title{font-weight:800}.title em{font-style:normal;color:var(--accent2)}.metric b{color:var(--accent2)}.deco{position:absolute;left:84px;right:84px;top:176px;height:54px;border-radius:14px 14px 0 0;background:#161B22;border:2px solid #30363D;border-bottom:0;display:none}",
    "tool_tutorial": ".pt{border-radius:44px;border:0;box-shadow:0 14px 34px rgba(18,185,129,.14)}.pt .n{border-radius:18px;width:auto;min-width:62px;padding:0 20px;font-size:28px;background:var(--accent)}.chip{background:var(--accent2)}.title em{font-style:normal;color:var(--accent)}",
    "model_benchmark": ".pt{border-radius:22px;border:0;border-left:14px solid var(--accent);box-shadow:0 8px 24px rgba(15,27,61,.08)}.pt:nth-child(even){border-left-color:var(--accent2)}.pt .n{background:var(--fg);border-radius:14px}.chip{background:var(--fg)}.title em{font-style:normal;color:var(--accent)}",
    "trend_analysis": ".title{font-family:'Noto Serif SC','SimSun',serif;font-weight:900}.h2{font-family:'Noto Serif SC','SimSun',serif}.pt{background:transparent;border:0;border-top:3px solid var(--accent);border-radius:0;box-shadow:none;padding:26px 4px;font-family:'Noto Serif SC','SimSun',serif;font-weight:700}.pt .n{background:transparent;color:var(--accent);font-size:54px;width:70px;font-weight:900;font-family:Georgia,serif}.chip{background:transparent;border:2px solid var(--accent);color:var(--accent)}.bigidx{position:absolute;right:50px;top:140px;font-size:560px;font-weight:900;color:var(--accent);opacity:.10;font-family:Georgia,serif;line-height:1}",
}


def _fs(n_chars: int, base: int, thresholds: list[tuple[int, int]]) -> int:
    for lim, size in thresholds:
        if n_chars <= lim:
            return size
    return base


def slide_html(tpl: str, spec: dict, role: str, idx: int, total: int, persona: dict, bg_path: str = "", seed: int = 1) -> str:
    th = THEMES.get(tpl, THEMES["knowledge_card"])
    brand = persona.get("brand_color") or th["accent"]
    accent = spec.get("accent") or th["accent"]
    scale = float(spec.get("font_scale") or 1.0)
    font = persona.get("font") or "Noto Sans SC"
    line = "rgba(255,255,255,.14)" if th["dark"] else "rgba(20,22,43,.10)"
    shadow = "rgba(0,0,0,.25)" if th["dark"] else "rgba(31,35,80,.07)"
    title = escape(spec.get("title", ""))
    subtitle = escape(spec.get("subtitle", ""))
    pts_raw = [str(p).strip() for p in spec.get("points", []) if str(p).strip()]
    metric = spec.get("metric") or {}
    callout = escape(str(spec.get("callout") or "").strip())
    swipe_hint = escape(str(spec.get("swipe_hint") or ("往左滑看笔记 →" if tpl in ("memo_note", "editorial_paper", "case_breakdown") and role == "cover" else "")).strip())
    kicker = escape(
        spec.get("kicker")
        or {
            "cover": "笔记复盘" if tpl in ("memo_note", "editorial_paper", "case_breakdown") else "AI 情报",
            "background": "背景",
            "data": "关键数据",
            "tech": "技术解读",
            "practice": "实际应用",
            "viral_logic": "为什么被收藏",
            "case_matrix": "几个真实案例",
            "key_args": "提炼出的经验",
            "playbook": "具体怎么试",
            "cta": "写在最后",
        }.get(role, "笔记")
    )
    if tpl == "news_flash" and role == "cover":
        kicker = "AI 快讯"
    if tpl == "github_project":
        kicker = "$ " + kicker
    layout_mode = str(spec.get("layout_mode") or "pure_note")
    is_photo_card = (role == "cover" and bool(bg_path) and layout_mode == "photo_card")
    bg = "" if is_photo_card else (_bg_img(bg_path, th, heavy=(role != "cover")) if bg_path else "")
    bg_html = (_bg_svg(seed, th) if not bg else _bg_svg(seed, th) + bg)
    css_vars = f":root{{--bg:{th['bg']};--fg:{th['fg']};--sub:{th['sub']};--accent:{accent};--accent2:{th['accent2']};--card:{th['card']};--brand:{brand};--line:{line};--shadow:{shadow};--font:'{font}'}}"
    pageno = f"{idx + 1:02d} / {total:02d}"
    raw_logo = (persona.get("logo_text") or "").strip()
    logo = "" if raw_logo in ("", "AI Creator", "AI创作者") else escape(raw_logo)
    raw_mark = (persona.get("watermark") or "").strip()
    mark = "" if raw_mark in ("", "@AI创作者", "AI创作者") else escape(raw_mark)
    raw_copy = (persona.get("copyright") or "").strip()
    copy = "" if raw_copy in ("", "原创内容，转载请注明出处") else escape(raw_copy)
    source = escape(spec.get("source") or "")

    def hl(t: str) -> str:
        return t  # title kept plain: accuracy over decoration

    def _badge_label(i: int) -> str:
        if role == "playbook" or tpl == "tool_tutorial":
            return f"STEP {i + 1}"
        if role == "case_matrix":
            return f"案例 {i + 1}"
        if role == "viral_logic":
            return f"0{i + 1}"
        if role == "key_args":
            return f"★ {i + 1}"
        return str(i + 1)

    def _render_pt(raw_p: str, i: int, psize: int) -> str:
        head, body_txt = "", raw_p
        if "｜" in raw_p:
            h0, b0 = raw_p.split("｜", 1)
            if 1 <= len(h0.strip()) <= 16 and b0.strip():
                head, body_txt = h0.strip(), b0.strip()
        elif "|" in raw_p:
            h0, b0 = raw_p.split("|", 1)
            if 1 <= len(h0.strip()) <= 16 and b0.strip():
                head, body_txt = h0.strip(), b0.strip()
        elif "：" in raw_p:
            h0, b0 = raw_p.split("：", 1)
            if 2 <= len(h0.strip()) <= 12 and b0.strip():
                head, body_txt = h0.strip(), b0.strip()
        inner = (
            f'<div class="pt-content"><div class="pt-head" style="font-size:{int(psize * 1.02)}px">{escape(head)}</div>'
            f'<div class="pt-body" style="font-size:{int(psize * 0.92)}px">{escape(body_txt)}</div></div>'
            if head
            else f'<div class="pt-content"><div class="pt-body" style="font-size:{psize}px">{escape(body_txt)}</div></div>'
        )
        return f'<div class="pt" style="font-size:{psize}px"><div class="n">{_badge_label(i)}</div>{inner}</div>'

    if role == "cover":
        photo_uri = _photo_data_uri(bg_path) if is_photo_card else ""
        photo_html = f'<div class="photo-frame" style="background-image:url({photo_uri})"></div>' if photo_uri else ""
        max_tsize = [(8, 108), (12, 96), (16, 86), (22, 74), (30, 66)] if photo_uri else [(8, 144), (12, 124), (16, 108), (22, 92), (30, 82)]
        tsize = int(_fs(len(spec.get("title", "")), 62 if photo_uri else 76, max_tsize) * scale)
        ssize = int((36 if photo_uri else 42) * scale)
        cmet = ""
        if metric.get("value"):
            cmet = f'<div class="cover-metric"><b>{escape(str(metric["value"]))}</b><span>{escape(str(metric.get("label", "")))}</span></div>'
        swipe_html = f'<div class="swipe-pill">{swipe_hint}</div>' if swipe_hint else ""
        main_cls = "main top-aligned" if photo_uri else "main"
        body = (
            f'<div class="{main_cls}">{photo_html}{cmet}<div class="title" style="font-size:{tsize}px">{hl(title)}</div>'
            f'{f"<div class=\"sub\" style=\"font-size:{ssize}px\">{subtitle}</div>" if subtitle else ""}'
            f'{swipe_html}</div>'
        )
    else:
        hsize = int(_fs(len(spec.get("title", "")), 56, [(10, 74), (16, 66), (24, 58)]) * scale)
        psize = int(_fs(sum(len(p) for p in pts_raw), 30, [(70, 44), (110, 40), (160, 36), (220, 33), (300, 30)]) * scale)
        met = ""
        if metric.get("value"):
            ms = int(min(180, max(100, 1300 / max(1, len(str(metric["value"]))))) * scale)
            met = f'<div class="metric"><b style="font-size:{ms}px">{escape(str(metric["value"]))}</b><span>{escape(str(metric.get("label", "")))}</span></div>'
        lis = "".join(_render_pt(p, i, psize) for i, p in enumerate(pts_raw))
        sub_html = f'<div class="sub" style="font-size:{int(psize * 0.86)}px;margin:-10px 0 26px">{subtitle}</div>' if subtitle else ""
        callout_html = f'<div class="callout">{callout}</div>' if callout else ""
        body = f'<div class="main top-aligned"><div class="h2" style="font-size:{hsize}px">{title}</div>{sub_html}{met}{lis}{callout_html}</div>'
    deco = '<div class="deco"></div>' if tpl == "knowledge_card" else ""
    bigidx = f'<div class="bigidx">{idx + 1}</div>' if tpl == "trend_analysis" and role != "cover" else ""
    has_footer = bool(logo or mark or copy)
    foot_left = f'<span class="logo"><i></i>{logo}</span>' if logo else '<span></span>'
    foot_mid = f'<span>{mark}</span>' if mark else ''
    foot_right = f'<span class="copy">{copy}</span>' if copy else f'<span class="pageno">{pageno}</span>'
    footer_html = f'<div class="foot">{foot_left}{foot_mid}{foot_right}</div>' if has_footer else f'<div class="pg-corner">{pageno}</div>'
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{css_vars}{COMMON_CSS}{THEME_CSS.get(tpl, "")}</style></head><body>'
            f'{bg_html}{deco}{bigidx}<div class="wrap"><div class="top"><span class="chip">{kicker}</span></div>'
            f'{body}{f"<div class=\"source\">来源：{source}</div>" if source else ""}'
            f'{footer_html}</div></body></html>')
