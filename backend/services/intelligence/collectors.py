"""Real data collectors. Each returns list[RawItem]; failures are raised and handled by the caller."""
from __future__ import annotations
import asyncio
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Any
from calendar import timegm
from html import unescape

import feedparser
import httpx
from bs4 import BeautifulSoup

UA = {"User-Agent": "AI-Creator-Studio/1.0 (personal research tool; contact: local)"}

AI_RE = re.compile(r"\b(ai|a\.i\.|llm|llms|gpt|gpt-\d\w*|openai|anthropic|claude|gemini|deepseek|qwen|llama|mistral|grok|agent|agents|agentic|rag|mcp|copilot|cursor|diffusion|transformer|neural|machine learning|deep learning|chatbot|fine-tun\w*|embedding|multimodal|reasoning|model context protocol|hugging ?face|nvidia|openclaw|codex|sora|midjourney|stable diffusion|comfyui|langchain|vllm|ollama|inference|prompt)\b|人工智能|大模型|智能体", re.I)


@dataclass
class RawItem:
    title: str
    url: str
    source_key: str
    source_name: str
    source_type: str
    is_official: bool = False
    summary: str = ""
    content: str = ""
    published_at: datetime | None = None  # naive UTC
    event_time: datetime | None = None
    event_time_note: str = ""
    heat: int = 0
    key_data: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


def is_ai(text: str) -> bool:
    return bool(AI_RE.search(text or ""))


def clean_html(s: str, limit: int = 600) -> str:
    if not s:
        return ""
    txt = BeautifulSoup(unescape(s), "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", txt)[:limit]


def _utc_naive(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=timezone.utc).replace(tzinfo=None)


def _parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo:
            d = d.astimezone(timezone.utc).replace(tzinfo=None)
        return d
    except Exception:
        return None


async def collect_hackernews(client: httpx.AsyncClient, src: dict, hours: int) -> list[RawItem]:
    since = int(time.time() - hours * 3600)
    queries = (src.get("config") or {}).get("queries") or ["AI", "LLM"]

    async def one(q: str):
        r = await client.get(src["url"], params={"query": q, "tags": "story", "numericFilters": f"created_at_i>{since},points>=8", "hitsPerPage": 40})
        r.raise_for_status()
        return r.json().get("hits", [])

    results = await asyncio.gather(*[one(q) for q in queries], return_exceptions=True)
    seen: dict[str, RawItem] = {}
    ok = False
    for res in results:
        if isinstance(res, Exception):
            continue
        ok = True
        for h in res:
            title = h.get("title") or ""
            if not title or not is_ai(title):
                continue
            hn = f"https://news.ycombinator.com/item?id={h['objectID']}"
            url = h.get("url") or hn
            if h["objectID"] in seen:
                continue
            seen[h["objectID"]] = RawItem(
                title=title, url=url, source_key=src["key"], source_name=src["name"], source_type="hackernews",
                summary=f"Hacker News 讨论：{h.get('points', 0)} 分 / {h.get('num_comments', 0)} 条评论",
                published_at=_utc_naive(h["created_at_i"]), heat=int(h.get("points") or 0),
                key_data=[f"HN {h.get('points', 0)} points", f"{h.get('num_comments', 0)} comments"],
                extra={"hn_url": hn},
                event_time_note="HN 帖子发布时间（原文事件时间需核对）")
    if not ok:
        raise RuntimeError("Hacker News 所有查询均失败")
    return list(seen.values())


async def collect_github_trending(client: httpx.AsyncClient, src: dict, hours: int) -> list[RawItem]:
    out: list[RawItem] = []
    r = await client.get("https://github.com/trending", params={"since": "daily"})
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for art in soup.select("article.Box-row"):
        a = art.select_one("h2 a")
        if not a:
            continue
        full = re.sub(r"\s+", "", a.get_text()).strip("/")
        desc_el = art.select_one("p")
        desc = desc_el.get_text(" ", strip=True) if desc_el else ""
        if not is_ai(full + " " + desc):
            continue
        txt = art.get_text(" ", strip=True)
        m = re.search(r"([\d,]+)\s+stars today", txt)
        today = int(m.group(1).replace(",", "")) if m else 0
        m2 = art.select_one("a[href$='/stargazers']")
        total = int(m2.get_text(strip=True).replace(",", "")) if m2 and m2.get_text(strip=True).replace(",", "").isdigit() else 0
        lang = art.select_one("[itemprop=programmingLanguage]")
        out.append(RawItem(
            title=f"{full}：{desc}" if desc else full, url=f"https://github.com/{full}", source_key=src["key"], source_name=src["name"],
            source_type="github", summary=desc, published_at=now, heat=today or total,
            key_data=[x for x in (f"今日新增 ★{today}" if today else "", f"总 Star {total}" if total else "", lang.get_text(strip=True) if lang else "") if x],
            event_time_note="GitHub 今日趋势榜单（无单一事件时间）", extra={"repo": full}))
    return out


async def collect_github_api(client: httpx.AsyncClient, src: dict, hours: int) -> list[RawItem]:
    token = os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN", "")
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    topics = (src.get("config") or {}).get("topics") or ["llm"]
    days = max(7, hours // 24 + 6)  # new repos need a few days to gather stars
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    out: dict[str, RawItem] = {}
    last_err = None
    for t in topics:
        params = {"q": f"topic:{t} created:>{since} stars:>30", "sort": "stars", "order": "desc", "per_page": 10}
        r = await client.get(src["url"], headers=headers, params=params)
        if r.status_code in (401, 403) and "Authorization" in headers:  # token rejected → retry anonymously
            headers.pop("Authorization", None)
            r = await client.get(src["url"], headers=headers, params=params)
        if r.status_code != 200:
            last_err = f"GitHub API {r.status_code}"
            continue
        for repo in r.json().get("items", []):
            full = repo["full_name"]
            if full in out:
                continue
            out[full] = RawItem(
                title=f"{full}：{repo.get('description') or ''}".strip("："), url=repo["html_url"], source_key=src["key"], source_name=src["name"],
                source_type="github", summary=repo.get("description") or "", published_at=_parse_iso(repo.get("created_at")),
                event_time=_parse_iso(repo.get("created_at")), event_time_note="仓库创建时间", heat=repo.get("stargazers_count", 0),
                key_data=[f"★{repo.get('stargazers_count', 0)}", f"Fork {repo.get('forks_count', 0)}", repo.get("language") or ""],
                extra={"repo": full, "topics": repo.get("topics", [])})
    if not out and last_err:
        raise RuntimeError(last_err)
    return list(out.values())


async def collect_arxiv(client: httpx.AsyncClient, src: dict, hours: int) -> list[RawItem]:
    cats = (src.get("config") or {}).get("cats") or ["cs.AI"]
    q = " OR ".join(f"cat:{c}" for c in cats)
    r = await client.get(src["url"], params={"search_query": q, "sortBy": "submittedDate", "sortOrder": "descending", "max_results": 40})
    r.raise_for_status()
    feed = feedparser.parse(r.text)
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=hours)
    out = []
    for e in feed.entries:
        pub = _parse_iso(e.get("published"))
        if pub and pub < cutoff:
            continue
        out.append(RawItem(
            title=re.sub(r"\s+", " ", e.title), url=e.link, source_key=src["key"], source_name=src["name"], source_type="arxiv", is_official=True,
            summary=clean_html(e.get("summary", ""), 700), published_at=pub, event_time=pub, event_time_note="论文提交时间",
            heat=0, key_data=[], extra={"authors": [a.get("name") for a in e.get("authors", [])][:4]}))
    # papers are numerous: keep the ones most clearly about LLM/agents
    out.sort(key=lambda x: (0 if is_ai(x.title) else 1))
    return out[:15]


async def collect_rss(client: httpx.AsyncClient, src: dict, hours: int) -> list[RawItem]:
    r = await client.get(src["url"])
    r.raise_for_status()
    feed = feedparser.parse(r.content)
    if feed.bozo and not feed.entries:
        raise RuntimeError(f"RSS 解析失败：{feed.bozo_exception}")
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=hours)
    out = []
    for e in feed.entries[:60]:
        t = e.get("published_parsed") or e.get("updated_parsed")
        pub = _utc_naive(timegm(t)) if t else None
        if pub and pub < cutoff:
            continue
        title = re.sub(r"\s+", " ", e.get("title", "")).strip()
        summ = clean_html(e.get("summary", ""), 500)
        if not title or (not src.get("is_official") and not is_ai(title + " " + summ)):
            continue
        link = e.get("link", "")
        pub_name = src["name"]
        # Google News titles look like "Headline - Publisher": keep publisher as attribution
        if src["key"] == "google_news" and " - " in title:
            title, pub_name = title.rsplit(" - ", 1)
            pub_name = f"{pub_name}（经 Google News）"
        out.append(RawItem(title=title, url=link, source_key=src["key"], source_name=pub_name, source_type="rss", is_official=bool(src.get("is_official")),
                           summary=summ, published_at=pub, event_time_note="媒体/博客发布时间"))
    return out


async def collect_tavily(client: httpx.AsyncClient, src: dict, hours: int, key: str) -> list[RawItem]:
    if not key:
        raise RuntimeError("未配置 TAVILY_API_KEY")
    queries = (src.get("config") or {}).get("queries") or ["AI news"]
    days = max(1, hours // 24)
    out: dict[str, RawItem] = {}
    for q in queries:
        r = await client.post("https://api.tavily.com/search", json={"api_key": key, "query": q, "topic": "news", "days": days, "max_results": 8, "include_answer": False})
        r.raise_for_status()
        for h in r.json().get("results", []):
            url = h.get("url")
            if not url or url in out:
                continue
            out[url] = RawItem(title=h.get("title", ""), url=url, source_key=src["key"], source_name="Tavily · " + re.sub(r"^www\.", "", url.split("/")[2]), source_type="tavily",
                               summary=(h.get("content") or "")[:500], content=(h.get("content") or ""), published_at=_parse_iso(h.get("published_date")) or datetime.now(timezone.utc).replace(tzinfo=None),
                               heat=int(float(h.get("score", 0)) * 100), event_time_note="搜索结果发布时间")
    return list(out.values())


async def extract_article(client: httpx.AsyncClient, item: RawItem) -> str:
    """Fetch the page and pull readable paragraphs (best-effort)."""
    if item.source_type == "github" and item.extra.get("repo"):
        r = await client.get(f"https://api.github.com/repos/{item.extra['repo']}/readme", headers={"Accept": "application/vnd.github.raw+json"})
        if r.status_code == 200:
            return re.sub(r"<[^>]+>|!\[[^\]]*\]\([^)]*\)", "", r.text)[:4000]
        return ""
    url = item.url
    if "news.google.com" in url or "ycombinator.com" in url:
        return ""
    r = await client.get(url)
    if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
        return ""
    soup = BeautifulSoup(r.text, "html.parser")
    for t in soup(["script", "style", "nav", "footer", "header", "aside", "form"]):
        t.decompose()
    node = soup.find("article") or soup.find("main") or soup.body
    if not node:
        return ""
    paras = [p.get_text(" ", strip=True) for p in node.find_all("p")]
    paras = [p for p in paras if len(p) > 40]
    return "\n".join(paras)[:4000]
