"""WeChat Official Account Markdown -> inline-CSS HTML formatter (inspired by doocs/md & wenyan-core)."""
from __future__ import annotations
import html as _html
import re

WECHAT_THEMES: dict[str, dict] = {
    "tech_blue": {
        "key": "tech_blue",
        "name": "科技蓝",
        "desc": "现代清爽，适合 AI 技术与深度解读",
        "primary": "#2563EB",
        "soft": "#EFF6FF",
        "border": "#BFDBFE",
        "text": "#1F2937",
        "muted": "#6B7280",
        "font": "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
    },
    "minimal_ink": {
        "key": "minimal_ink",
        "name": "极简黑白",
        "desc": "杂志留白，适合深度评论与观点",
        "primary": "#111827",
        "soft": "#F3F4F6",
        "border": "#D1D5DB",
        "text": "#1F2937",
        "muted": "#6B7280",
        "font": "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
    },
    "magazine_serif": {
        "key": "magazine_serif",
        "name": "杂志衬线",
        "desc": "学术叙事，适合长文深度报道",
        "primary": "#7C2D12",
        "soft": "#FFF7ED",
        "border": "#FED7AA",
        "text": "#292524",
        "muted": "#78716C",
        "font": "Georgia, 'Noto Serif SC', 'Source Han Serif SC', 'Songti SC', serif",
    },
    "warm_amber": {
        "key": "warm_amber",
        "name": "暖橙手记",
        "desc": "亲切干货，适合实战教程与案例拆解",
        "primary": "#D97706",
        "soft": "#FFFBEB",
        "border": "#FDE68A",
        "text": "#292524",
        "muted": "#78716C",
        "font": "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
    },
    "emerald_fresh": {
        "key": "emerald_fresh",
        "name": "清新青绿",
        "desc": "微信原生调性，适合科普与工具推荐",
        "primary": "#059669",
        "soft": "#ECFDF5",
        "border": "#A7F3D0",
        "text": "#1F2937",
        "muted": "#6B7280",
        "font": "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
    },
    "violet_studio": {
        "key": "violet_studio",
        "name": "优雅紫韵",
        "desc": "创意科技感，适合产品洞察与趋势",
        "primary": "#6D5EF5",
        "soft": "#F5F3FF",
        "border": "#DDD6FE",
        "text": "#1F2937",
        "muted": "#6B7280",
        "font": "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
    },
}

_SAFE_URL_RE = re.compile(r"^(?:https?://|/media/)", re.I)
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def list_themes() -> list[dict]:
    return [
        {
            "key": t["key"],
            "name": t["name"],
            "desc": t["desc"],
            "primary": t["primary"],
            "soft": t["soft"],
        }
        for t in WECHAT_THEMES.values()
    ]


def _safe_url(url: str) -> str:
    u = (url or "").strip()
    if _SAFE_URL_RE.match(u):
        return _html.escape(u, quote=True)
    return ""


def _hex_to_soft(hex_color: str, fallback: str) -> str:
    if not _HEX_COLOR_RE.match(hex_color):
        return fallback
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    return f"rgba({r},{g},{b},0.08)"


def _hex_to_border(hex_color: str, fallback: str) -> str:
    if not _HEX_COLOR_RE.match(hex_color):
        return fallback
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    return f"rgba({r},{g},{b},0.28)"


class _InlineRenderer:
    def __init__(self, primary: str, soft: str, text_color: str, show_footnotes: bool):
        self.primary = primary
        self.soft = soft
        self.text_color = text_color
        self.show_footnotes = show_footnotes
        self.footnotes: list[dict] = []
        self._url_index: dict[str, int] = {}

    def render(self, raw_text: str) -> str:
        placeholders: list[str] = []

        def _stash(html_frag: str) -> str:
            idx = len(placeholders)
            placeholders.append(html_frag)
            return f"\x00PH{idx}\x00"

        # 1. Protect inline code first
        def _code_repl(m: re.Match) -> str:
            code = _html.escape(m.group(1))
            return _stash(
                f'<code style="font-family:Consolas,Monaco,monospace;font-size:0.9em;'
                f'background:{self.soft};color:{self.primary};padding:2px 6px;border-radius:4px;">{code}</code>'
            )

        s = re.sub(r"`([^`\n]+)`", _code_repl, raw_text)

        # 2. Inline images ![alt](url)
        def _img_repl(m: re.Match) -> str:
            alt = _html.escape(m.group(1).strip())
            url = _safe_url(m.group(2))
            if not url:
                return alt
            return _stash(
                f'<img src="{url}" alt="{alt}" style="max-width:100%;height:auto;border-radius:8px;display:block;margin:12px auto;" />'
            )

        s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _img_repl, s)

        # 3. Links [text](url)
        def _link_repl(m: re.Match) -> str:
            label = _html.escape(m.group(1).strip())
            raw_url = m.group(2).strip()
            safe = _safe_url(raw_url)
            if not safe:
                return label
            if self.show_footnotes:
                if raw_url not in self._url_index:
                    self._url_index[raw_url] = len(self.footnotes) + 1
                    self.footnotes.append({"index": self._url_index[raw_url], "label": m.group(1).strip(), "url": raw_url})
                num = self._url_index[raw_url]
                return _stash(
                    f'<span style="color:{self.primary};font-weight:500;">{label}</span>'
                    f'<sup style="color:{self.primary};font-size:0.75em;margin-left:1px;">[{num}]</sup>'
                )
            return _stash(
                f'<a href="{safe}" style="color:{self.primary};text-decoration:none;border-bottom:1px solid {self.primary};">{label}</a>'
            )

        s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _link_repl, s)

        # 4. Escape all remaining raw HTML
        s = _html.escape(s)

        # 5. Bold, highlight, italic, strikethrough
        s = re.sub(
            r"\*\*(.+?)\*\*",
            lambda m: f'<strong style="color:{self.primary};font-weight:700;">{m.group(1)}</strong>',
            s,
        )
        s = re.sub(
            r"==(.+?)==",
            lambda m: f'<span style="background:{self.soft};padding:1px 5px;border-radius:3px;">{m.group(1)}</span>',
            s,
        )
        s = re.sub(r"~~(.+?)~~", r"<s>\1</s>", s)
        s = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"<em>\1</em>", s)

        # 6. Restore stashed HTML fragments
        for idx, frag in enumerate(placeholders):
            s = s.replace(f"\x00PH{idx}\x00", frag)
        return s


def _is_table_sep(line: str) -> bool:
    s = line.strip()
    if "|" not in s:
        return False
    cells = [c.strip() for c in s.strip("|").split("|")]
    return bool(cells) and all(re.match(r"^:?-{3,}:?$", c) for c in cells)


def _split_table_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def render_wechat_html(
    markdown_text: str,
    theme: str = "tech_blue",
    accent_color: str = "",
    font_size: int = 15,
    show_footnotes: bool = True,
) -> dict:
    """Render Markdown to 100% inline-CSS HTML safe for pasting into WeChat MP editor."""
    t_cfg = WECHAT_THEMES.get(theme) or WECHAT_THEMES["tech_blue"]
    primary = accent_color.strip() if _HEX_COLOR_RE.match((accent_color or "").strip()) else t_cfg["primary"]
    soft = _hex_to_soft(primary, t_cfg["soft"]) if accent_color.strip() else t_cfg["soft"]
    border = _hex_to_border(primary, t_cfg["border"]) if accent_color.strip() else t_cfg["border"]
    text_color = t_cfg["text"]
    muted = t_cfg["muted"]
    font_family = t_cfg["font"]
    fs = max(13, min(19, int(font_size or 15)))

    inline = _InlineRenderer(primary=primary, soft=soft, text_color=text_color, show_footnotes=bool(show_footnotes))
    lines = (markdown_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        ln = lines[i]
        stripped = ln.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            lang = _html.escape(stripped[3:].strip())
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(_html.escape(lines[i]))
                i += 1
            if i < n:
                i += 1
            code_body = "\n".join(code_lines)
            lang_badge = f'<div style="font-size:11px;color:#9CA3AF;margin-bottom:6px;">{lang}</div>' if lang else ""
            blocks.append(
                f'<section style="margin:18px 0;padding:14px 16px;background:#1E293B;color:#F8FAFC;'
                f'border-radius:8px;overflow-x:auto;">{lang_badge}'
                f'<pre style="margin:0;font-family:Consolas,Monaco,monospace;font-size:{max(12, fs - 2)}px;'
                f'line-height:1.6;white-space:pre-wrap;word-break:break-all;"><code>{code_body}</code></pre></section>'
            )
            continue

        # Horizontal rule
        if re.match(r"^(?:---|\*\*\*|___)\s*$", stripped):
            blocks.append(f'<hr style="border:none;border-top:1px solid {border};margin:24px 0;" />')
            i += 1
            continue

        # Headings (# .. ####)
        hm = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            htxt = inline.render(hm.group(2).strip())
            if lvl == 1:
                blocks.append(
                    f'<h1 style="font-size:{fs + 6}px;font-weight:700;color:{text_color};'
                    f'margin:26px 0 14px;line-height:1.4;text-align:center;">{htxt}</h1>'
                )
            elif lvl == 2:
                blocks.append(
                    f'<h2 style="font-size:{fs + 3}px;font-weight:700;color:{primary};'
                    f'margin:28px 0 12px;padding:6px 12px;border-left:4px solid {primary};'
                    f'background:{soft};border-radius:0 6px 6px 0;line-height:1.45;">{htxt}</h2>'
                )
            elif lvl == 3:
                blocks.append(
                    f'<h3 style="font-size:{fs + 1}px;font-weight:700;color:{text_color};'
                    f'margin:20px 0 10px;padding-bottom:4px;border-bottom:1px dashed {border};line-height:1.45;">'
                    f'<span style="color:{primary};margin-right:6px;">▎</span>{htxt}</h3>'
                )
            else:
                blocks.append(
                    f'<h4 style="font-size:{fs}px;font-weight:700;color:{primary};margin:16px 0 8px;line-height:1.45;">{htxt}</h4>'
                )
            i += 1
            continue

        # Standalone image block ![alt](url)
        im_match = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", stripped)
        if im_match:
            alt = im_match.group(1).strip()
            url = _safe_url(im_match.group(2))
            if url:
                cap = (
                    f'<figcaption style="font-size:{max(12, fs - 3)}px;color:{muted};margin-top:6px;">'
                    f'{_html.escape(alt)}</figcaption>'
                    if alt else ""
                )
                blocks.append(
                    f'<figure style="margin:18px 0;text-align:center;">'
                    f'<img src="{url}" alt="{_html.escape(alt)}" style="max-width:100%;height:auto;border-radius:8px;display:block;margin:0 auto;" />'
                    f'{cap}</figure>'
                )
                i += 1
                continue

        # Blockquote (> ...)
        if stripped.startswith(">"):
            q_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            q_html = "<br/>".join(inline.render(ql) for ql in q_lines if ql != "") or "&nbsp;"
            blocks.append(
                f'<blockquote style="margin:18px 0;padding:12px 16px;background:{soft};'
                f'border-left:3px solid {primary};border-radius:0 8px 8px 0;'
                f'color:{text_color};font-size:{max(13, fs - 1)}px;line-height:1.75;">{q_html}</blockquote>'
            )
            continue

        # GFM Table
        if "|" in stripped and i + 1 < n and _is_table_sep(lines[i + 1]):
            headers = _split_table_row(stripped)
            i += 2
            rows: list[list[str]] = []
            while i < n and "|" in lines[i].strip() and lines[i].strip():
                rows.append(_split_table_row(lines[i]))
                i += 1
            ths = "".join(
                f'<th style="padding:8px 10px;border:1px solid {border};background:{soft};'
                f'color:{primary};font-weight:700;text-align:left;">{inline.render(h)}</th>'
                for h in headers
            )
            trs: list[str] = []
            for r_idx, r in enumerate(rows):
                bg = "#FFFFFF" if r_idx % 2 == 0 else "#F9FAFB"
                tds = "".join(
                    f'<td style="padding:8px 10px;border:1px solid {border};background:{bg};">'
                    f'{inline.render(r[c] if c < len(r) else "")}</td>'
                    for c in range(len(headers))
                )
                trs.append(f"<tr>{tds}</tr>")
            blocks.append(
                f'<section style="margin:18px 0;overflow-x:auto;">'
                f'<table style="width:100%;border-collapse:collapse;font-size:{max(12, fs - 1)}px;line-height:1.6;">'
                f'<thead><tr>{ths}</tr></thead><tbody>{"".join(trs)}</tbody></table></section>'
            )
            continue

        # Unordered list
        if re.match(r"^[-*+]\s+", stripped):
            items: list[str] = []
            while i < n and re.match(r"^\s*[-*+]\s+", lines[i]):
                item_txt = re.sub(r"^\s*[-*+]\s+", "", lines[i].strip())
                items.append(f'<li style="margin:6px 0;line-height:1.75;">{inline.render(item_txt)}</li>')
                i += 1
            blocks.append(
                f'<ul style="margin:12px 0;padding-left:22px;color:{text_color};">{"".join(items)}</ul>'
            )
            continue

        # Ordered list
        if re.match(r"^\d+[.)]\s+", stripped):
            items = []
            while i < n and re.match(r"^\s*\d+[.)]\s+", lines[i]):
                item_txt = re.sub(r"^\s*\d+[.)]\s+", "", lines[i].strip())
                items.append(f'<li style="margin:6px 0;line-height:1.75;">{inline.render(item_txt)}</li>')
                i += 1
            blocks.append(
                f'<ol style="margin:12px 0;padding-left:22px;color:{text_color};">{"".join(items)}</ol>'
            )
            continue

        # Paragraph
        p_lines: list[str] = []
        while i < n:
            cur = lines[i].strip()
            if (
                not cur
                or cur.startswith(("```", ">", "#"))
                or re.match(r"^(?:---|\*\*\*|___)\s*$", cur)
                or re.match(r"^[-*+]\s+", cur)
                or re.match(r"^\d+[.)]\s+", cur)
                or (("|" in cur) and i + 1 < n and _is_table_sep(lines[i + 1]))
                or re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", cur)
            ):
                break
            p_lines.append(inline.render(cur))
            i += 1
        if p_lines:
            blocks.append(
                f'<p style="margin:0 0 16px;line-height:1.85;color:{text_color};">{"<br/>".join(p_lines)}</p>'
            )

    if show_footnotes and inline.footnotes:
        fn_items = "".join(
            f'<li style="margin:4px 0;font-size:{max(12, fs - 3)}px;color:{muted};word-break:break-all;">'
            f'[{fn["index"]}] {_html.escape(fn["label"])}：{_html.escape(fn["url"])}</li>'
            for fn in inline.footnotes
        )
        blocks.append(
            f'<section style="margin:28px 0 8px;padding-top:14px;border-top:1px solid {border};">'
            f'<div style="font-size:{max(12, fs - 2)}px;font-weight:700;color:{primary};margin-bottom:8px;">参考链接</div>'
            f'<ol style="margin:0;padding-left:18px;list-style:none;">{fn_items}</ol></section>'
        )

    body_html = "".join(blocks)
    wrapped = (
        f'<section style="font-family:{font_family};font-size:{fs}px;line-height:1.85;'
        f'color:{text_color};letter-spacing:0.04em;word-break:break-word;padding:4px 2px;">'
        f'{body_html}</section>'
    )
    plain_chars = len(re.sub(r"\s+", "", re.sub(r"[#>*`|\[\]()\-!]", "", markdown_text or "")))
    return {
        "html": wrapped,
        "footnotes": inline.footnotes,
        "word_count": plain_chars,
        "read_minutes": max(1, round(plain_chars / 450)) if plain_chars else 1,
        "theme": t_cfg["key"],
        "primary": primary,
    }
