"""Generate official 2.35:1 (900x383) WeChat Official Account cover images."""
from __future__ import annotations
import textwrap
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from backend.core.config import PROJECTS_DIR
from backend.database.session import session_scope
from backend.models.tables import WechatArticle
from backend.providers import image_provider as imgp
from backend.services.wechat.formatter import WECHAT_THEMES

COVER_W = 900
COVER_H = 383

_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
]


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in _FONT_CANDIDATES:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _hex_rgb(hx: str, default=(37, 99, 235)) -> tuple[int, int, int]:
    h = (hx or "").lstrip("#")
    if len(h) == 6:
        try:
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        except Exception:
            pass
    return default


def _draw_procedural_bg(theme_key: str, accent_color: str = "") -> Image.Image:
    t = WECHAT_THEMES.get(theme_key) or WECHAT_THEMES["tech_blue"]
    pr, pg, pb = _hex_rgb(accent_color or t["primary"])
    img = Image.new("RGB", (COVER_W, COVER_H), (17, 24, 39))
    px = img.load()
    # Subtle diagonal gradient blending deep slate with theme accent
    for y in range(COVER_H):
        ty = y / COVER_H
        for x in range(COVER_W):
            tx = x / COVER_W
            mix = 0.25 + 0.45 * (tx * 0.7 + ty * 0.3)
            r = int(15 * (1 - mix) + pr * mix * 0.82)
            g = int(23 * (1 - mix) + pg * mix * 0.82)
            b = int(42 * (1 - mix) + pb * mix * 0.88)
            px[x, y] = (min(255, r), min(255, g), min(255, b))

    draw = ImageDraw.Draw(img, "RGBA")
    # Subtle architectural grid lines
    for gx in range(0, COVER_W, 60):
        draw.line([(gx, 0), (gx, COVER_H)], fill=(255, 255, 255, 14), width=1)
    for gy in range(0, COVER_H, 60):
        draw.line([(0, gy), (COVER_W, gy)], fill=(255, 255, 255, 14), width=1)
    # Soft glow orb on right
    draw.ellipse([(COVER_W - 280, -80), (COVER_W + 80, 280)], fill=(pr, pg, pb, 55))
    return img


def _crop_to_cover(src_path: str) -> Image.Image:
    with Image.open(src_path) as im:
        im = im.convert("RGB")
        sw, sh = im.size
        target_ratio = COVER_W / COVER_H
        src_ratio = sw / max(1, sh)
        if src_ratio > target_ratio:
            nw = int(sh * target_ratio)
            left = (sw - nw) // 2
            im = im.crop((left, 0, left + nw, sh))
        else:
            nh = int(sw / target_ratio)
            top = (sh - nh) // 2
            im = im.crop((0, top, sw, top + nh))
        im = im.resize((COVER_W, COVER_H), Image.LANCZOS)
    # Apply dark readability scrim
    overlay = Image.new("RGBA", (COVER_W, COVER_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for y in range(COVER_H):
        alpha = int(110 + 95 * (y / COVER_H))
        d.line([(0, y), (COVER_W, y)], fill=(12, 18, 30, alpha))
    return Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")


def _wrap_chinese(text: str, width_chars: int = 18, max_lines: int = 2) -> list[str]:
    clean = " ".join((text or "公众号深度专栏").split())
    lines = textwrap.wrap(clean, width=width_chars)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:-1] + "…"
    return lines or ["AI 深度观察"]


def generate_wechat_cover(wid: int, mode: str = "procedural", custom_prompt: str = "") -> str:
    """Generate a 900x383 WeChat cover image and persist cover_path on WechatArticle."""
    with session_scope() as db:
        wa = db.get(WechatArticle, wid)
        if not wa:
            raise ValueError("公众号文章不存在")
        title = wa.title or "AI 深度观察"
        digest = wa.digest or ""
        theme_key = wa.theme or "tech_blue"
        accent = wa.accent_color or ""
        author = wa.author or "深度观察"

    used_prompt = ""
    if mode == "ai_bg":
        used_prompt = (custom_prompt or "").strip() or (
            f"Editorial documentary photograph representing: {title}, minimal modern workspace or subtle technology atmosphere, "
            "35mm lens, soft natural daylight, shallow depth of field, clean composition, no text, no watermark, no letters"
        )
        bg_path, _ = imgp.generate_background(used_prompt)
        canvas = _crop_to_cover(bg_path)
    else:
        canvas = _draw_procedural_bg(theme_key, accent)

    draw = ImageDraw.Draw(canvas, "RGBA")
    t_cfg = WECHAT_THEMES.get(theme_key) or WECHAT_THEMES["tech_blue"]
    pr, pg, pb = _hex_rgb(accent or t_cfg["primary"])

    # Accent bar + category pill
    draw.rounded_rectangle([(56, 48), (190, 82)], radius=17, fill=(pr, pg, pb, 220))
    f_badge = _load_font(18)
    draw.text((74, 54), f"{t_cfg['name']} · 专栏", font=f_badge, fill=(255, 255, 255, 245))

    # Title typography
    f_title = _load_font(42)
    title_lines = _wrap_chinese(title, width_chars=17, max_lines=2)
    y_cur = 116
    for ln in title_lines:
        draw.text((56, y_cur), ln, font=f_title, fill=(255, 255, 255, 255))
        y_cur += 58

    # Subtitle / digest
    sub = (digest or f"作者：{author}").strip()[:42]
    f_sub = _load_font(20)
    draw.text((56, min(312, y_cur + 22)), sub, font=f_sub, fill=(226, 232, 240, 215))

    out_dir = PROJECTS_DIR / f"wechat_{wid}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"cover_{uuid.uuid4().hex[:8]}.png"
    canvas.save(out_path, format="PNG")

    with session_scope() as db:
        wa = db.get(WechatArticle, wid)
        if wa:
            wa.cover_path = str(out_path)
            if used_prompt:
                wa.cover_prompt = used_prompt

    return str(out_path)
