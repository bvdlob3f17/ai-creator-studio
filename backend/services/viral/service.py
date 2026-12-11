"""Viral XiaoHongShu case capture, 8-dimension commercial breakdown & multi-case synthesis."""
from __future__ import annotations
import hashlib
import re
from pathlib import Path
from urllib.parse import quote

from backend.core.config import ASSETS_DIR, DATA_DIR, redact, to_bj_iso
from backend.database.session import session_scope
from backend.models.tables import ViralCase, Article, AppSetting
from backend.providers import llm_provider as llm
from backend.services.publishing.xhs_publisher import WORKER, _detect_challenge, BrowserWorker
from backend.services.viral import media_extractor as me
from backend.services.writing import writer

SORT_LABELS = {
    "most_liked": "最多点赞",
    "most_commented": "最多评论",
    "most_collected": "最多收藏",
    "manual": "手动录入",
}

ANGLES = {
    "essence_playbook": ("爆款精华提纯 + 实操落地SOP", "深度拆解高赞/高收藏的流量共性，去水提纯核心论点，并整合成普通人可直接照做的3步实操SOP与避坑清单。"),
    "balanced_roundup": ("爆款合集+理性落地拆解", "整理多个真实案例的方向、做法、盈利模式与收益范围，同时给出可信度标注与落地门槛建议。"),
    "monetization_compare": ("盈利模式横向对比", "对比不同 AI 变现路径（App/小程序/工具站/服务）的投入产出比、适合人群与天花板。"),
    "step_by_step_playbook": ("3步实操复刻指南", "提炼共性验证流程，给开发者/普通人一份可直接上手的 MVP 验证与变现路线图。"),
    "myth_busting": ("技术博主冷静避坑", "拆解高赞爆款背后的幸存者偏差、真实成本与常见卖课话术，帮读者避坑。"),
}


class ViralError(Exception):
    pass


def parse_cn_count(val) -> int:
    if val is None:
        return 0
    if isinstance(val, (int, float)):
        return max(0, int(val))
    s = str(val).strip().lower().replace(",", "").replace("+", "")
    if not s:
        return 0
    m = re.search(r"(\d+(?:\.\d+)?)\s*([万wk])?", s)
    if not m:
        return 0
    num = float(m.group(1))
    unit = m.group(2) or ""
    if unit in ("万", "w"):
        num *= 10000
    elif unit == "k":
        num *= 1000
    return max(0, int(num))


def case_fingerprint(note_url: str, title: str, author: str = "") -> str:
    clean = (note_url or "").split("?")[0].strip().lower()
    base = clean if ("xiaohongshu.com" in clean and "/explore/" in clean or "/discovery/item/" in clean) else f"{title.strip().lower()}|{author.strip().lower()}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def case_dict(c: ViralCase) -> dict:
    return {
        "id": c.id,
        "platform": c.platform,
        "keyword": c.keyword,
        "sort_by": c.sort_by,
        "sort_label": SORT_LABELS.get(c.sort_by, c.sort_by),
        "capture_mode": c.capture_mode,
        "note_id": c.note_id,
        "note_url": c.note_url,
        "title": c.title,
        "author": c.author,
        "raw_content": c.raw_content,
        "likes": c.likes,
        "collects": c.collects,
        "comments": c.comments,
        "cover_url": c.cover_url,
        "hashtags": c.hashtags or [],
        "media_type": c.media_type or "text",
        "media_assets": c.media_assets or {},
        "extracted_media_text": c.extracted_media_text or "",
        "analysis": c.analysis or {},
        "analyzed": c.analyzed,
        "analyze_mode": c.analyze_mode,
        "used_article_ids": c.used_article_ids or [],
        "created_at": to_bj_iso(c.created_at),
        "updated_at": to_bj_iso(c.updated_at),
    }


def _persona() -> dict:
    with session_scope() as db:
        r = db.get(AppSetting, "persona")
        return dict(r.value) if r else {}


# ---------------- Channel A: Visible Browser Assisted Capture ----------------

def open_search_browser(keyword: str, sort_by: str = "most_liked") -> dict:
    kw = (keyword or "AI 开发 app 赚钱").strip()
    sort_txt = SORT_LABELS.get(sort_by, "最多点赞")
    url = f"https://www.xiaohongshu.com/search_result?keyword={quote(kw)}&source=web_explore_feed"

    def job(w: BrowserWorker):
        pg = w.page()
        pg.goto(url, wait_until="domcontentloaded", timeout=45000)
        pg.wait_for_timeout(2000)
        if _detect_challenge(pg):
            return {"paused": True, "url": pg.url}
        # Best-effort click filter/sort tab in UI
        clicked = False
        if sort_by in ("most_liked", "most_commented", "most_collected"):
            try:
                for flt in ('text=筛选', '.filter-box', '[class*=filter]'):
                    loc = pg.locator(flt)
                    if loc.count() > 0:
                        loc.first.hover(timeout=2000)
                        try:
                            loc.first.click(timeout=2000)
                        except Exception:
                            pass
                        pg.wait_for_timeout(500)
                        break
                opt = pg.get_by_text(sort_txt, exact=False)
                if opt.count() > 0:
                    opt.first.click(timeout=3000)
                    clicked = True
                    pg.wait_for_timeout(1500)
            except Exception:
                clicked = False
        return {"paused": False, "clicked_sort": clicked, "url": pg.url}

    try:
        r = WORKER.run_with_retry(job, 90)
    except Exception as e:
        raise ViralError(f"打开搜索页失败：{redact(str(e))[:200]}")
    if r.get("paused"):
        raise ViralError("小红书出现登录或安全验证弹窗，已暂停自动化；请在弹出的浏览器窗口手动完成验证后，再点击提取。")
    msg = f"已在本地浏览器打开「{kw}」搜索页" + (f"并尝试切换为「{sort_txt}」" if r.get("clicked_sort") else f"，请在页面确认已选中「{sort_txt}」后点击提取")
    return {"ok": True, "message": msg, "clicked_sort": r.get("clicked_sort", False), "url": r.get("url", url)}


_EXTRACT_SEARCH_JS = """(limit) => {
  const out = [];
  const seen = new Set();
  const cards = document.querySelectorAll('section.note-item, [class*="note-item"]');
  for (const el of cards) {
    if (out.length >= limit) break;
    const linkEl = el.querySelector('a[href*="/explore/"], a[href*="/discovery/item/"], a.cover');
    const href = linkEl ? linkEl.getAttribute('href') || '' : '';
    const titleEl = el.querySelector('.title span, .title, [class*="title"]');
    const title = (titleEl ? titleEl.innerText : '').trim();
    if (!title && !href) continue;
    const authorEl = el.querySelector('.author .name, [class*="author"] [class*="name"], .author-wrapper');
    const author = (authorEl ? authorEl.innerText : '').trim().split('\\n')[0];
    const likeEl = el.querySelector('.like-wrapper .count, [class*="like"] .count, span.count');
    const likesText = (likeEl ? likeEl.innerText : '0').trim();
    const imgEl = el.querySelector('img');
    const cover = imgEl ? (imgEl.getAttribute('src') || '') : '';
    const m = href.match(/\\/(?:explore|discovery\\/item)\\/([a-zA-Z0-9]+)/);
    const noteId = m ? m[1] : '';
    const fullUrl = href.startsWith('http') ? href : (href ? ('https://www.xiaohongshu.com' + href) : '');
    const key = noteId || title;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ note_id: noteId, note_url: fullUrl, title, author, likes_text: likesText, cover_url: cover });
  }
  if (out.length === 0 && window.__INITIAL_STATE__?.search?.feeds) {
    const feeds = window.__INITIAL_STATE__.search.feeds._value || window.__INITIAL_STATE__.search.feeds || [];
    for (const f of feeds.slice(0, limit)) {
      const nc = f.noteCard || f.note_card || {};
      const nid = f.id || nc.noteId || '';
      const title = nc.displayTitle || nc.title || '';
      if (!title && !nid) continue;
      out.push({
        note_id: nid,
        note_url: nid ? `https://www.xiaohongshu.com/explore/${nid}` : '',
        title,
        author: nc.user?.nickname || '',
        likes_text: String(nc.interactInfo?.likedCount || '0'),
        cover_url: nc.cover?.urlDefault || '',
      });
    }
  }
  return out;
}"""


def capture_current_search_page(keyword: str = "", sort_by: str = "most_liked", limit: int = 15) -> dict:
    def job(w: BrowserWorker):
        pg = w.page()
        if "xiaohongshu.com" not in pg.url:
            raise ViralError("当前浏览器未停留在小红书页面，请先点击『1. 打开小红书搜索页』")
        if _detect_challenge(pg):
            raise ViralError("检测到安全验证弹窗，已暂停提取；请先在浏览器中手动完成验证。")
        return pg.evaluate(_EXTRACT_SEARCH_JS, limit)

    try:
        rows = WORKER.run_with_retry(job, 60)
    except ViralError:
        raise
    except Exception as e:
        raise ViralError(f"读取搜索页失败：{redact(str(e))[:200]}")

    if not rows:
        raise ViralError("未在当前页面检测到笔记卡片（请确认已登录并在小红书搜索结果页）。")

    created, updated, saved_ids = 0, 0, []
    with session_scope() as db:
        for r in rows:
            title = (r.get("title") or "").strip()
            if not title:
                continue
            fp = case_fingerprint(r.get("note_url", ""), title, r.get("author", ""))
            existing = db.query(ViralCase).filter_by(fingerprint=fp).first()
            likes = parse_cn_count(r.get("likes_text"))
            if existing:
                if likes > existing.likes:
                    existing.likes = likes
                if r.get("cover_url") and not existing.cover_url:
                    existing.cover_url = r["cover_url"]
                updated += 1
                saved_ids.append(existing.id)
            else:
                row = ViralCase(
                    fingerprint=fp, keyword=keyword, sort_by=sort_by, capture_mode="browser_assist",
                    note_id=r.get("note_id", ""), note_url=r.get("note_url", ""), title=title,
                    author=r.get("author", "")[:120], likes=likes, cover_url=r.get("cover_url", ""),
                )
                db.add(row)
                db.flush()
                created += 1
                saved_ids.append(row.id)
    return {"captured": len(saved_ids), "created": created, "updated": updated, "ids": saved_ids}


_EXTRACT_DETAIL_JS = """() => {
  const titleEl = document.querySelector('#detail-title, .note-content .title, [class*="detail"] .title');
  const descEl = document.querySelector('#detail-desc, .note-content .desc, .note-text');
  const authorEl = document.querySelector('.author-container .username, .user-info .name, [class*="author"] .username');
  const likeEl = document.querySelector('.like-wrapper .count, [class*="engage-bar"] .like-wrapper .count');
  const colEl = document.querySelector('.collect-wrapper .count, [class*="engage-bar"] .collect-wrapper .count');
  const chatEl = document.querySelector('.chat-wrapper .count, [class*="engage-bar"] .chat-wrapper .count');
  const tags = Array.from(document.querySelectorAll('#detail-desc a.tag, a[href*="keyword="]')).map(a => a.innerText.replace(/^#/, '').trim()).filter(Boolean);

  // Extract carousel images
  const imgSet = new Set();
  const mNote = location.href.match(/\\/(?:explore|discovery\\/item)\\/([a-zA-Z0-9]+)/);
  const nid = mNote ? mNote[1] : '';
  let videoUrls = [];
  let noteType = '';
  const pushVid = (u) => {
    if (typeof u === 'string' && u.startsWith('http') && !u.startsWith('blob:') && !videoUrls.includes(u)) {
      videoUrls.push(u);
    }
  };
  try {
    const map = window.__INITIAL_STATE__?.note?.noteDetailMap;
    const entry = map && (map[nid] || Object.values(map)[0]);
    const note = entry?.note || entry;
    if (note) {
      noteType = note.type || '';
      for (const im of (note.imageList || [])) {
        const u = im.urlDefault || im.urlPre || (im.infoList && im.infoList[0]?.url) || '';
        if (u) imgSet.add(u);
      }
      const stream = note.video?.media?.stream || {};
      pushVid(note.video?.consumer?.originVideoKey ? ('https://sns-video-bd.xhscdn.com/' + note.video.consumer.originVideoKey) : '');
      for (const codec of ['h264', 'h265', 'av1', 'audio']) {
        for (const item of (stream[codec] || [])) {
          pushVid(item.masterUrl);
          for (const bu of (item.backupUrls || [])) pushVid(bu);
        }
      }
    }
  } catch (_) {}

  for (const img of document.querySelectorAll('.swiper-slide:not(.swiper-slide-duplicate) img, .note-slider-img img, .media-container img')) {
    const u = img.getAttribute('src') || '';
    if (u && u.startsWith('http') && !u.includes('avatar')) imgSet.add(u);
  }
  for (const vid of document.querySelectorAll('video[src], video source[src], audio[src], audio source[src]')) {
    pushVid(vid.getAttribute('src') || '');
  }
  const hasVideo = Boolean(videoUrls.length || noteType === 'video' || document.querySelector('video'));
  const imageUrls = Array.from(imgSet).slice(0, 9);
  const mediaType = hasVideo ? 'video' : (imageUrls.length ? 'image' : 'text');

  return {
    url: location.href,
    title: (titleEl ? titleEl.innerText : '').trim(),
    content: (descEl ? descEl.innerText : '').trim(),
    author: (authorEl ? authorEl.innerText : '').trim(),
    likes_text: (likeEl ? likeEl.innerText : '0').trim(),
    collects_text: (colEl ? colEl.innerText : '0').trim(),
    comments_text: (chatEl ? chatEl.innerText : '0').trim(),
    hashtags: [...new Set(tags)].slice(0, 10),
    media_type: mediaType,
    image_urls: imageUrls,
    video_urls: videoUrls,
  };
}"""


def _download_video_candidates(pg, case_dir: Path, video_urls: list[str]) -> Path | None:
    import subprocess
    clean_urls = []
    for u in video_urls:
        if isinstance(u, str) and u.startswith("http") and not u.startswith("blob:") and u not in clean_urls:
            clean_urls.append(u)
    headers = {"Referer": "https://www.xiaohongshu.com/"}
    dest = case_dir / "video.mp4"
    ff = me.find_ffmpeg()
    video_only: Path | None = None
    audio_only: Path | None = None

    def _cleanup_temps():
        for tmp in (video_only, audio_only):
            if tmp is not None and tmp.exists():
                tmp.unlink(missing_ok=True)
        for c in case_dir.glob("_cand_*"):
            if c.is_file():
                c.unlink(missing_ok=True)

    for idx, u in enumerate(clean_urls):
        cand = case_dir / f"_cand_{idx}.mp4"
        cand.unlink(missing_ok=True)
        downloaded_ok = False
        if ".m3u8" not in u.lower() and pg is not None:
            try:
                resp = pg.request.get(u, headers=headers, timeout=90000)
                if resp.ok:
                    body = resp.body()
                    if len(body) > 2_000 and not body[:32].lstrip().startswith(b"<"):
                        cand.write_bytes(body)
                        downloaded_ok = True
            except Exception:
                pass
        if not downloaded_ok and ff:
            try:
                r = subprocess.run(
                    [ff, "-y", "-headers", "Referer: https://www.xiaohongshu.com/\r\n", "-i", u, "-c", "copy", "-t", "900", str(cand)],
                    capture_output=True, timeout=120,
                )
                if r.returncode == 0 and cand.exists() and cand.stat().st_size > 2_000:
                    downloaded_ok = True
            except Exception:
                pass
        if not downloaded_ok or not cand.exists():
            cand.unlink(missing_ok=True)
            continue

        if not ff:
            cand.replace(dest)
            _cleanup_temps()
            return dest

        has_v, has_a = me.probe_media_streams(ff, cand)
        if has_v and has_a:
            cand.replace(dest)
            _cleanup_temps()
            return dest
        if has_v and not has_a and video_only is None:
            video_only = case_dir / "_video_only.mp4"
            cand.replace(video_only)
        elif has_a and not has_v and audio_only is None:
            audio_only = case_dir / "_audio_only.mp4"
            cand.replace(audio_only)
        else:
            cand.unlink(missing_ok=True)

        if video_only is not None and audio_only is not None:
            for cmd in (
                [ff, "-y", "-i", str(video_only), "-i", str(audio_only), "-c", "copy", "-shortest", str(dest)],
                [ff, "-y", "-i", str(video_only), "-i", str(audio_only), "-c:v", "copy", "-c:a", "aac", "-shortest", str(dest)],
            ):
                try:
                    r = subprocess.run(cmd, capture_output=True, timeout=120)
                    if r.returncode == 0 and dest.exists() and dest.stat().st_size > 2_000:
                        mv, ma = me.probe_media_streams(ff, dest)
                        if mv and ma:
                            _cleanup_temps()
                            return dest
                except Exception:
                    pass

    fallback = video_only or audio_only
    if fallback is not None and fallback.exists():
        fallback.replace(dest)
        _cleanup_temps()
        return dest
    _cleanup_temps()
    return None


def _download_media_in_browser(pg, case_dir: Path, image_urls: list[str], video_urls: list[str]) -> tuple[list[Path], Path | None]:
    case_dir.mkdir(parents=True, exist_ok=True)
    headers = {"Referer": "https://www.xiaohongshu.com/"}
    img_paths: list[Path] = []
    for idx, u in enumerate(image_urls[:9], 1):
        try:
            resp = pg.request.get(u, headers=headers, timeout=25000)
            if resp.ok and len(resp.body()) > 1000:
                p = case_dir / f"img_{idx:02d}.jpg"
                p.write_bytes(resp.body())
                img_paths.append(p)
        except Exception:
            continue
    vid_path = _download_video_candidates(pg, case_dir, video_urls) if video_urls else None
    return img_paths, vid_path


def _save_and_extract_detail(d: dict, downloaded: dict, keyword: str, sort_by: str) -> dict:
    title = (d.get("title") or "").strip()
    content = (d.get("content") or "").strip()
    if not title and not content:
        raise ViralError("未检测到打开的笔记详情，请先在小红书浏览器窗口确认已登录并点开笔记再试。")
    title = title or content.splitlines()[0][:60]
    url = d.get("url", "")
    m = re.search(r"/(?:explore|discovery/item)/([a-zA-Z0-9]+)", url)
    nid = m.group(1) if m else ""
    fp = case_fingerprint(url, title, d.get("author", ""))
    with session_scope() as db:
        row = db.query(ViralCase).filter_by(fingerprint=fp).first()
        if not row:
            row = ViralCase(fingerprint=fp, keyword=keyword, sort_by=sort_by, capture_mode="browser_assist", note_id=nid, note_url=url, title=title)
            db.add(row)
        row.author = (d.get("author") or row.author)[:120]
        row.raw_content = content or row.raw_content
        row.likes = max(row.likes, parse_cn_count(d.get("likes_text")))
        row.collects = max(row.collects, parse_cn_count(d.get("collects_text")))
        row.comments = max(row.comments, parse_cn_count(d.get("comments_text")))
        if d.get("hashtags"):
            row.hashtags = d["hashtags"]
        if d.get("media_type"):
            row.media_type = d["media_type"]
        db.flush()
        cid = row.id

    case_dir = ASSETS_DIR / "viral" / f"case_{cid}"
    case_dir.mkdir(parents=True, exist_ok=True)
    img_paths: list[Path] = []
    for p in downloaded.get("imgs") or []:
        if p.exists():
            dest = case_dir / p.name
            p.replace(dest)
            img_paths.append(dest)
    vid_path: Path | None = None
    if downloaded.get("vid") and downloaded["vid"].exists():
        vid_path = case_dir / downloaded["vid"].name
        downloaded["vid"].replace(vid_path)

    if img_paths or vid_path:
        extract_case_media(cid, image_paths=img_paths or None, video_path=vid_path, reanalyze=True)
    else:
        analyze_case(cid)
    with session_scope() as db:
        return case_dict(db.get(ViralCase, cid))


def capture_note_by_url(note_url: str, keyword: str = "", sort_by: str = "manual") -> dict:
    """Open any Xiaohongshu note URL, intercept video/image streams, download & extract frame+speech."""
    target = (note_url or "").strip()
    if not target.startswith("http") or "xiaohongshu.com" not in target:
        raise ViralError("请输入有效的小红书笔记链接（https://www.xiaohongshu.com/...）")
    downloaded: dict = {}

    def job(w: BrowserWorker):
        pg = w.page()
        intercepted_vids: list[str] = []

        def on_resp(resp):
            try:
                u = resp.url
                ct = (resp.headers.get("content-type") or "").lower()
                low = u.lower()
                if any(x in low for x in (".jpg", ".jpeg", ".png", ".webp", ".gif", "avatar")):
                    return
                if ("sns-video" in low or "xhscdn" in low or "video/" in ct or "audio/" in ct or any(ext in low for ext in (".mp4", ".m4s", ".m4a", ".aac", ".m3u8"))) and not u.startswith("blob:"):
                    if u not in intercepted_vids:
                        intercepted_vids.append(u)
            except Exception:
                pass

        pg.on("response", on_resp)
        try:
            pg.goto(target, wait_until="domcontentloaded", timeout=45000)
            pg.wait_for_timeout(2000)
            try:
                pg.evaluate("document.querySelector('video')?.play().catch(()=>{})")
            except Exception:
                pass
            pg.wait_for_timeout(2000)
            if _detect_challenge(pg):
                raise ViralError("检测到安全验证或登录弹窗，已暂停；请在浏览器窗口手动完成登录后重试。")
            d = pg.evaluate(_EXTRACT_DETAIL_JS)
            vids = list(d.get("video_urls") or []) + [u for u in intercepted_vids if u not in (d.get("video_urls") or [])]
            if vids and d.get("media_type") == "text":
                d["media_type"] = "video"
            tmp_dir = ASSETS_DIR / "viral" / "_staging"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            for old in tmp_dir.glob("*"):
                if old.is_file():
                    old.unlink(missing_ok=True)
            imgs, vid = _download_media_in_browser(pg, tmp_dir, d.get("image_urls") or [], vids)
            downloaded["imgs"] = imgs
            downloaded["vid"] = vid
            return d
        finally:
            try:
                pg.remove_listener("response", on_resp)
            except Exception:
                pass

    try:
        d = WORKER.run_with_retry(job, 180)
    except ViralError:
        raise
    except Exception as e:
        raise ViralError(f"打开并提取笔记链接失败：{redact(str(e))[:200]}")

    return _save_and_extract_detail(d, downloaded, keyword, sort_by)


def capture_current_note_detail(keyword: str = "", sort_by: str = "most_liked") -> dict:
    downloaded: dict = {}

    def job(w: BrowserWorker):
        pg = w.page()
        if "xiaohongshu.com" not in pg.url:
            raise ViralError("当前浏览器未停留在小红书页面")
        if _detect_challenge(pg):
            raise ViralError("检测到安全验证弹窗，已暂停提取；请手动完成验证。")
        d = pg.evaluate(_EXTRACT_DETAIL_JS)
        title = (d.get("title") or "").strip()
        content = (d.get("content") or "").strip()
        if not title and not content:
            return d
        tmp_dir = ASSETS_DIR / "viral" / "_staging"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        for old in tmp_dir.glob("*"):
            if old.is_file():
                old.unlink(missing_ok=True)
        imgs, vid = _download_media_in_browser(pg, tmp_dir, d.get("image_urls") or [], d.get("video_urls") or [])
        downloaded["imgs"] = imgs
        downloaded["vid"] = vid
        return d

    try:
        d = WORKER.run_with_retry(job, 180)
    except ViralError:
        raise
    except Exception as e:
        raise ViralError(f"提取笔记详情失败：{redact(str(e))[:200]}")

    return _save_and_extract_detail(d, downloaded, keyword, sort_by)


def extract_case_media(case_id: int, image_paths: list[Path] | None = None, video_path: Path | None = None, reanalyze: bool = True) -> dict:
    """Extract text from existing/downloaded/uploaded images or video for a ViralCase."""
    case_dir = ASSETS_DIR / "viral" / f"case_{case_id}"
    if image_paths is None:
        image_paths = sorted(p for p in case_dir.glob("img_*") if p.is_file())
    if video_path is None:
        v = next((p for p in case_dir.glob("video.*") if p.is_file()), None)
        video_path = v

    assets: dict = {}
    blocks: list[str] = []
    mtype = "text"
    if video_path and video_path.exists():
        mtype = "video"
        vres = me.extract_video_content(video_path, case_dir)
        assets["video"] = vres
        if vres.get("combined_text"):
            blocks.append(vres["combined_text"])
    if image_paths and not (video_path and video_path.exists() and len(image_paths) <= 1):
        if mtype == "text":
            mtype = "image"
        ires = me.extract_images_content(image_paths)
        assets["images"] = ires["items"]
        assets["vision_mode"] = ires["vision_mode"]
        if ires.get("combined_text"):
            blocks.append("【图文图片提取内容】\n" + ires["combined_text"])

    combined = "\n\n".join(blocks).strip()
    with session_scope() as db:
        c = db.get(ViralCase, case_id)
        if not c:
            raise KeyError(case_id)
        if mtype != "text":
            c.media_type = mtype
        if assets:
            c.media_assets = assets
        if combined:
            c.extracted_media_text = combined
    if reanalyze:
        analyze_case(case_id, force=True)
    with session_scope() as db:
        return case_dict(db.get(ViralCase, case_id))


# ---------------- Channel B: Manual Paste & Batch Import ----------------

def create_manual_case(data: dict, auto_analyze: bool = True) -> dict:
    title = (data.get("title") or "").strip()
    raw = (data.get("raw_content") or "").strip()
    if not title and not raw:
        raise ViralError("标题或正文至少填写一项")
    title = title or raw.splitlines()[0][:80]
    fp = case_fingerprint(data.get("note_url", ""), title, data.get("author", ""))
    with session_scope() as db:
        row = db.query(ViralCase).filter_by(fingerprint=fp).first()
        if not row:
            row = ViralCase(fingerprint=fp, capture_mode=data.get("capture_mode", "manual_paste"))
            db.add(row)
        row.title = title
        row.raw_content = raw
        row.note_url = (data.get("note_url") or "").strip()
        row.author = (data.get("author") or "").strip()[:120]
        row.keyword = (data.get("keyword") or "").strip()
        row.sort_by = data.get("sort_by") or "manual"
        row.likes = parse_cn_count(data.get("likes"))
        row.collects = parse_cn_count(data.get("collects"))
        row.comments = parse_cn_count(data.get("comments"))
        db.flush()
        cid = row.id
    if auto_analyze:
        analyze_case(cid)
    with session_scope() as db:
        return case_dict(db.get(ViralCase, cid))


def batch_import_cases(raw_blob: str, keyword: str = "", sort_by: str = "manual", auto_analyze: bool = True) -> dict:
    blocks = [b.strip() for b in re.split(r"\n\s*---+\s*\n|\n{3,}", raw_blob or "") if len(b.strip()) >= 10]
    if not blocks:
        raise ViralError("未识别到有效笔记内容（多篇请用 --- 分隔）")
    created_ids = []
    for blk in blocks[:15]:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        title = lines[0][:80]
        body = "\n".join(lines[1:]) if len(lines) > 1 else lines[0]
        likes = parse_cn_count(m.group(1)) if (m := re.search(r"赞[:：\s]*([\d.,万wk]+)", blk, re.I)) else 0
        collects = parse_cn_count(m.group(1)) if (m := re.search(r"藏[:：\s]*([\d.,万wk]+)", blk, re.I)) else 0
        comments = parse_cn_count(m.group(1)) if (m := re.search(r"评[:：\s]*([\d.,万wk]+)", blk, re.I)) else 0
        url_m = re.search(r"https?://\S+", blk)
        c = create_manual_case(
            {"title": title, "raw_content": body, "note_url": url_m.group(0) if url_m else "", "keyword": keyword, "sort_by": sort_by, "likes": likes, "collects": collects, "comments": comments, "capture_mode": "batch_import"},
            auto_analyze=auto_analyze,
        )
        created_ids.append(c["id"])
    return {"imported": len(created_ids), "ids": created_ids}


# ---------------- Text Cleaning, Salience Distillation & Traffic Diagnostics ----------------

_NOISE_LINE_PAT = re.compile(
    r"^(?:【(?:视频时长|画面帧|完整口播逐字稿|图文图片提取内容)[^】]*】|\[\d{2}:\d{2}\s*-\s*\d{2}:\d{2}\]|\[图片\d+\]|右划查看全文|左滑查看|点击查看|下载|聊天记录|共享|关注我|点赞收藏|主页|评论区见)\s*$"
)
_CODE_OCR_PAT = re.compile(r"(?:import\s*[\(\{]|@Component|styleUrls|templateUrl|from\s+['\"@]|=>|console\.log|\.html|\.css)")
_FILLER_PAT = re.compile(r"^(?:今天也是|家人们|哈喽|大家好|欢迎来到|视频里的例子|本视频不含|先点赞|记得收藏)")
_HIGH_SIGNAL_PAT = re.compile(
    r"(?:第一步|第二步|第三步|第[一二三四五1-5]步|①|②|③|④|步骤|流程|方法|核心|关键|秘诀|逻辑|变现|盈利|收入|月入|日入|到账|卖了|营收|流量主|订阅|接单|客户|本土化|差异化|痛点|刚需|复盘|避坑|建议|模板|提示词|工具|Cursor|Claude|GPT|Skill|App|小程序|网站|Agent|SOP)"
)


def _strip_tags_and_meta(text: str) -> str:
    if not text:
        return ""
    lines = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s or _NOISE_LINE_PAT.match(s):
            continue
        s = re.sub(r"^(?:画面文字|口播内容)\s*[:：]\s*", "", s)
        s = re.sub(r"#[^\s#]{1,24}", "", s)
        s = re.sub(r"\[(?:图片\d+|\d{2}:\d{2}\s*-\s*\d{2}:\d{2})\]", "", s)
        s = re.sub(r"\s+", " ", s).strip(" /|·•-")
        if not s or len(s) < 4:
            continue
        if _CODE_OCR_PAT.search(s):
            continue
        lines.append(s)
    return "\n".join(lines)


def _split_clean_sentences(text: str) -> list[str]:
    if not text:
        return []
    raw_parts = re.split(r"[。！？!?;\n]+", text)
    seen: set[str] = set()
    out: list[str] = []
    for p in raw_parts:
        s = re.sub(r"^\s*[-•·\d\.\)）、]+\s*", "", p).strip()
        if len(s) < 8 or _FILLER_PAT.match(s) or _CODE_OCR_PAT.search(s):
            continue
        key = re.sub(r"\W+", "", s)[:24]
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    return out


def _distill_key_points(text: str, limit: int = 4, max_len: int = 58) -> list[str]:
    sents = _split_clean_sentences(text)
    if not sents:
        return []
    scored: list[tuple[int, int, str]] = []
    for idx, s in enumerate(sents):
        score = 0
        hits = _HIGH_SIGNAL_PAT.findall(s)
        score += len(hits) * 4
        if re.search(r"\d+", s):
            score += 3
        if 14 <= len(s) <= 64:
            score += 2
        if idx < 5:
            score += 1
        scored.append((score, -idx, s))
    scored.sort(reverse=True)
    picked: list[str] = []
    for _, _, s in scored:
        if len(s) > max_len:
            cut = max(s.rfind("，", 0, max_len), s.rfind(",", 0, max_len))
            s = (s[:cut] if cut >= 18 else s[:max_len]).rstrip("，,、：: ") + "…"
        picked.append(s)
        if len(picked) >= limit:
            break
    return picked


def _clean_case_material(raw_content: str, extracted_media_text: str) -> dict:
    clean_raw = _strip_tags_and_meta(raw_content or "")
    speech_part = ""
    frame_lines: list[str] = []
    media = extracted_media_text or ""
    if "【完整口播逐字稿】" in media:
        speech_part = _strip_tags_and_meta(media.split("【完整口播逐字稿】", 1)[1])
    for ln in media.splitlines():
        st = ln.strip()
        if st.startswith("画面文字："):
            cl = _strip_tags_and_meta(st)
            if cl and cl not in frame_lines:
                frame_lines.append(cl)
        elif st.startswith("口播内容：") and not speech_part:
            cl = _strip_tags_and_meta(st)
            if cl:
                speech_part += ("\n" if speech_part else "") + cl
    if not speech_part and not frame_lines and media:
        clean_media = _strip_tags_and_meta(media)
    else:
        clean_media = "\n".join(filter(None, [speech_part, "\n".join(frame_lines[:12])]))
    combined = "\n".join(filter(None, [clean_raw, clean_media]))
    key_points = _distill_key_points(combined, limit=5, max_len=66)
    return {
        "clean_raw": clean_raw[:1200],
        "clean_speech": speech_part[:1800],
        "clean_frames": "\n".join(frame_lines[:10])[:800],
        "key_points": key_points,
        "summary_sentence": key_points[0] if key_points else (clean_raw[:80] if clean_raw else ""),
    }


def _infer_viral_hooks(title: str, text: str, likes: int = 0, collects: int = 0, comments: int = 0) -> str:
    hooks: list[str] = []
    if re.search(r"\d+(?:\.\d+)?\s*(?:万|千|元|刀|\$|%|天|小时|分钟|步)", title):
        hooks.append("强数字/结果反差标题")
    if re.search(r"别再|竟然|居然|凭什么|为什么|抄袭|躺平|红利|普通人|不懂代码|0基础", title):
        hooks.append("反常识/低门槛代入钩子")
    if re.search(r"全流程|拆解|指南|框架|教程|清单|步骤|公式|SOP|附", title + text[:200]):
        hooks.append("可抄流程/框架拉高收藏")
    if collects > 0 and likes > 0 and (collects / likes) >= 0.3:
        hooks.append(f"高藏赞比({int(collects * 100 / likes)}%)强存查价值")
    if comments >= 500 or (likes > 0 and comments / likes >= 0.03):
        hooks.append("痛点共鸣激发高评论互动")
    return " + ".join(hooks[:3]) if hooks else "痛点场景 + 具体结果反差"


def _traffic_diagnostics(cases: list[ViralCase]) -> dict:
    total_likes = sum(max(0, c.likes or 0) for c in cases)
    total_collects = sum(max(0, c.collects or 0) for c in cases)
    total_comments = sum(max(0, c.comments or 0) for c in cases)
    max_likes = max((c.likes or 0 for c in cases), default=0)
    collect_ratios = [(c.collects / c.likes) for c in cases if (c.likes or 0) > 0 and (c.collects or 0) > 0]
    avg_collect_pct = int(round((sum(collect_ratios) / len(collect_ratios)) * 100)) if collect_ratios else 0
    comment_ratios = [(c.comments / c.likes) for c in cases if (c.likes or 0) > 0 and (c.comments or 0) > 0]
    avg_comment_pct = round((sum(comment_ratios) / len(comment_ratios)) * 100, 1) if comment_ratios else 0.0

    drivers: list[str] = []
    titles_joined = " ".join(c.title or "" for c in cases)
    if re.search(r"\d+(?:\.\d+)?\s*(?:万|千|元|刀|\$|小时|分钟|天)", titles_joined):
        drivers.append("开头直接甩出具体时间和结果反差，用普通人视角让人愿意点进来")
    else:
        drivers.append("标题直接讲清楚解决了什么实际麻烦，没有堆砌空泛概念")
    if avg_collect_pct >= 25 or any("全流程" in (c.title or "") or "拆解" in (c.title or "") or "教你" in (c.title or "") for c in cases):
        pct_hint = f"（这几篇平均藏赞比 {avg_collect_pct}%）" if avg_collect_pct else ""
        drivers.append(f"内容里给了能直接照着试的步骤和例子{pct_hint}，大家觉得以后用得上就会顺手存下来")
    else:
        drivers.append("把原本复杂的技术过程拆成 3 步左右的小白做法，看起来没那么劝退")
    if total_comments >= 500 or avg_comment_pct >= 2.0:
        drivers.append("写出了真实做单或做产品的细节，大家很容易在评论区追问怎么起步")
    else:
        drivers.append("从具体需求切入，先讲怎么交付再讲怎么收钱，比纯科普更有代入感")

    return {
        "case_count": len(cases),
        "total_likes": total_likes,
        "total_collects": total_collects,
        "total_comments": total_comments,
        "max_likes": max_likes,
        "avg_collect_pct": avg_collect_pct,
        "avg_comment_pct": avg_comment_pct,
        "drivers": drivers,
    }


# ---------------- 8-Dimension Commercial Breakdown ----------------

def _rule_breakdown(title: str, content: str, likes: int = 0, collects: int = 0, comments: int = 0) -> dict:
    cleaned = _strip_tags_and_meta(content)
    txt = f"{title}\n{cleaned}"
    direction = "AI 工具与副业"
    for pat, label in (
        (r"提示词|prompt", "AI 提示词/效率方法"),
        (r"skill|模板|指令", "AI 技能模板/数字产品"),
        (r"小程序|微信", "AI 微信小程序"),
        (r"接单|外包|定制|交稿", "AI 辅助接单变现"),
        (r"app|ios|安卓|应用|上架", "AI 独立 App"),
        (r"网站|saas|web|插件|chrome|网页", "AI Web 工具/插件"),
        (r"agent|工作流|自动化|n8n|coze|dify", "AI Agent / 工作流服务"),
    ):
        if re.search(pat, txt, re.I):
            direction = label
            break
    monetization = "原文未明确说明盈利模式"
    for pat, label in (
        (r"买断|源码|模板|售卖|卖出去|每份|一份", "数字模板/Skill 售卖"),
        (r"接单|定制|代做|外包|客户|交稿|到账", "B端/小商家外包接单"),
        (r"广告|流量主|激励视频", "流量主广告"),
        (r"订阅|会员|月费|年费|付费解锁|营收|月入.*刀|美刀", "订阅/会员或产品付费"),
        (r"签证|咨询|服务|商品|下单", "AI升级既有服务/咨询转化"),
        (r"卖课|训练营|私域|收徒", "疑似教学引流 / 社群"),
    ):
        if re.search(pat, txt, re.I):
            monetization = label
            break
    rev_m = re.search(r"((?:月入|日入|变现|赚了?|收入|营收|流水|到账|卖了|做到)[^，。\n]{0,16}\d+[^，。\n]{0,10})", txt)
    rev = rev_m.group(1).strip() if rev_m else "原文未披露具体金额"
    cred = "疑似引流/待核实" if re.search(r"私信领|领资料|加我|训练营|带飞", txt) else ("原文自述待核实" if rev_m else "干货分享/无夸大收益")
    pts = _distill_key_points(cleaned, limit=3, max_len=64)
    what = "；".join(pts[:2]) if pts else (cleaned[:90] or title)
    tools = [w for w in ("Cursor", "Claude", "ChatGPT", "GPT", "Codex", "Coze", "Dify", "Skill", "微信小程序", "SwiftUI", "React") if w.lower() in txt.lower()]
    return {
        "direction": direction,
        "what_they_did": what[:110],
        "tech_stack": tools or ["通用大模型 + 垂直场景工作流"],
        "monetization": monetization,
        "revenue_claim": rev,
        "credibility_tag": cred,
        "entry_barrier": "核心门槛不在写复杂代码，而在选准高频刚需痛点、跑通交付闭环与持续获客",
        "viral_hooks": _infer_viral_hooks(title, cleaned, likes, collects, comments),
        "takeaways": pts[:2] if len(pts) >= 2 else ["先找已有付费意愿的细分刚需，再用 AI 提效交付", "把经验封装成标准模板/SOP，比卖时间更有杠杆"],
    }


def analyze_case(case_id: int, force: bool = False) -> dict:
    with session_scope() as db:
        c = db.get(ViralCase, case_id)
        if not c:
            raise KeyError(case_id)
        if c.analyzed and not force:
            return c.analysis or {}
        snap = dict(
            title=c.title,
            content=(c.raw_content or "")[:2500],
            media_extracted=(c.extracted_media_text or "")[:6000],
            likes=c.likes, collects=c.collects, comments=c.comments, author=c.author,
        )

    ana, mode = None, "rule"
    if llm.llm_available():
        try:
            ana = llm.chat_json(
                "你是商业洞察力极强的 AI 技术博主分析师。请综合【笔记正文】与【图片/视频提取内容】拆解这篇小红书 AI 变现爆款笔记，只提取真实存在的信息，严禁编造收益数字或虚构技术栈。\n"
                "输出 JSON：{\"direction\":\"赛道方向(<=12字,如 AI 独立App/AI小程序/AI工具站/AI接单等)\","
                "\"what_they_did\":\"具体干了什么(解决什么痛点、产品形态，<=80字)\","
                "\"tech_stack\":[\"使用的AI工具或技术，没有写['原文未详述']\"],"
                "\"monetization\":\"盈利模式(如流量主/订阅/买断/接单/引流等，<=24字)\","
                "\"revenue_claim\":\"声称盈利多少(原文原话或数字，没写则填'原文未披露具体金额')\","
                "\"credibility_tag\":\"可信度标注(从'有实操细节较可信'/'原文自述待核实'/'疑似卖课引流'中选一)\","
                "\"entry_barrier\":\"落地门槛与隐性成本(<=60字)\","
                "\"viral_hooks\":\"流量密码(为什么高赞/高收藏/高评论，<=60字)\","
                "\"takeaways\":[\"可复用的启示1\",\"可复用的启示2\"]}",
                str(snap), max_tokens=1600,
            )
            mode = "llm"
        except Exception:
            ana = None
    if not isinstance(ana, dict) or not ana.get("direction"):
        ana = _rule_breakdown(
            snap["title"],
            f"{snap['content']}\n{snap['media_extracted']}",
            likes=snap["likes"],
            collects=snap["collects"],
            comments=snap["comments"],
        )
        mode = "rule"
    with session_scope() as db:
        c = db.get(ViralCase, case_id)
        c.analysis = ana
        c.analyzed = True
        c.analyze_mode = mode
        return ana


# ---------------- Multi-Case Synthesis → Article ----------------

def _fmt_cn_num(n: int) -> str:
    if n >= 10000:
        return f"{n / 10000:.1f}万".replace(".0万", "万")
    return str(n)


def _normalize_slide_plan(raw_slides: list | None, fallback_slides: list[dict]) -> list[dict]:
    if not isinstance(raw_slides, list) or len(raw_slides) < 3:
        return fallback_slides
    out: list[dict] = []
    default_roles = ["cover", "viral_logic", "case_matrix", "key_args", "playbook", "cta"]
    for idx, item in enumerate(raw_slides[:8]):
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or (default_roles[idx] if idx < len(default_roles) else "key_args")).strip()
        pts = [str(p).strip()[:48] for p in (item.get("points") or []) if str(p).strip()][:4]
        metric = item.get("metric") if isinstance(item.get("metric"), dict) and item["metric"].get("value") else {}
        out.append({
            "role": role,
            "kicker": str(item.get("kicker") or "").strip()[:16],
            "title": str(item.get("title") or "").strip()[:26],
            "subtitle": str(item.get("subtitle") or "").strip()[:56],
            "points": pts,
            "metric": {"value": str(metric.get("value", ""))[:14], "label": str(metric.get("label", ""))[:20]} if metric else {},
            "callout": str(item.get("callout") or "").strip()[:56],
            "swipe_hint": str(item.get("swipe_hint") or "").strip()[:24],
        })
    return out if len(out) >= 3 else fallback_slides


def _build_viral_slide_plan(dossiers: list[dict], diag: dict, title: str, sec: dict) -> list[dict]:
    n = len(dossiers)
    likes_lbl = _fmt_cn_num(diag["total_likes"]) if diag["total_likes"] else f"{n}篇"
    collect_lbl = f"{diag['avg_collect_pct']}%" if diag["avg_collect_pct"] else "高收藏"
    case_pts: list[str] = []
    arg_pts: list[str] = []
    for idx, d in enumerate(dossiers[:4], 1):
        a = d["analysis"] or {}
        direction = (a.get("direction") or "AI应用")[:12]
        mon = (a.get("monetization") or "轻资产变现")[:14]
        rev = (a.get("revenue_claim") or "未披露")[:16]
        kp = (d["key_points"][0] if d["key_points"] else a.get("what_they_did") or d["title"])[:32]
        case_pts.append(f"{direction}｜{kp}（{mon}·{rev}）"[:46])
        for pt in d["key_points"][:2]:
            clean_pt = pt.rstrip("…")
            if clean_pt and all(clean_pt[:12] not in x for x in arg_pts):
                arg_pts.append(f"经验{len(arg_pts) + 1}｜{clean_pt}"[:46])
                if len(arg_pts) >= 4:
                    break
    if not arg_pts:
        arg_pts = [
            "切入小需求｜别一上来做大平台，先解决一个具体小麻烦",
            "把经验打包｜把重复劳动整理成模板或小工具，就能反复交付",
            "先测再开发｜先看有没有人愿意用或付费，再决定要不要继续做",
        ]
    sop_lines = [
        re.sub(r"^(?:Step\s*\d+|步骤\d+|\d+[\.、\)])\s*[:：]?\s*", "", ln.strip())
        for ln in (sec.get("practice") or "").splitlines()
        if ln.strip() and not ln.strip().startswith("避坑") and not ln.strip().startswith("这几步")
    ]
    sop_pts = [x[:46] for x in sop_lines[:3]] or [
        "挑一个真实问题｜去同领域高赞评论区找大家反复问的麻烦",
        "48小时做出初版｜用 AI 整理成文档模板或轻量化小工具先跑起来",
        "顺手写实操复盘｜把过程和踩过的坑写出来，比硬推更有自然阅读",
    ]
    pitfall = next(
        (re.sub(r"^避坑[提醒]*[:：]?\s*", "", ln.strip()) for ln in (sec.get("practice") or "").splitlines() if "避坑" in ln),
        "别先花几周憋大系统，先拿真实反馈再慢慢改",
    )
    return [
        {
            "role": "cover",
            "kicker": "笔记复盘",
            "title": title[:18],
            "subtitle": (sec.get("hook") or f"翻了{n}篇高赞AI笔记，整理出普通人能直接上手的几个做法").splitlines()[0][:44],
            "points": [],
            "metric": {"value": likes_lbl, "label": f"参考样本累计点赞 · 藏赞比 {collect_lbl}"} if diag["total_likes"] else {},
            "callout": "",
            "swipe_hint": "往左滑看笔记 →",
        },
        {
            "role": "viral_logic",
            "kicker": "为什么被收藏",
            "title": "这几篇笔记做对了什么",
            "subtitle": "看完数据才发现，真正让人愿意存下来的不是复杂概念",
            "points": [d[:46] for d in diag["drivers"][:3]],
            "metric": {"value": collect_lbl, "label": "高干货样本平均藏赞比"} if diag["avg_collect_pct"] else {},
            "callout": "核心原因：讲清具体结果 + 给出能直接照着试的步骤",
            "swipe_hint": "",
        },
        {
            "role": "case_matrix",
            "kicker": "几个真实案例",
            "title": f"{n}个案例的做法与变现",
            "subtitle": "去掉水话，只留方向、具体做法和客观收益标注",
            "points": case_pts[:4],
            "metric": {},
            "callout": "注：收益数字均为原作者自述，动手前建议按最小成本先试",
            "swipe_hint": "",
        },
        {
            "role": "key_args",
            "kicker": "提炼出的经验",
            "title": "最值得记住的几条实操认知",
            "subtitle": "把长视频和图文里真正有用的细节浓缩成这几句",
            "points": arg_pts[:4],
            "metric": {},
            "callout": "",
            "swipe_hint": "",
        },
        {
            "role": "playbook",
            "kicker": "具体怎么试",
            "title": "普通人可以先试的 3 步",
            "subtitle": "不用写很多代码，周末就能跑一遍的小步骤",
            "points": sop_pts[:3],
            "metric": {},
            "callout": f"避坑：{pitfall[:44]}",
            "swipe_hint": "",
        },
        {
            "role": "cta",
            "kicker": "写在最后",
            "title": "先跑通小事，再慢慢放大",
            "subtitle": (sec.get("cta") or "这几个方向你最想先试哪一个？评论区聊聊")[:52],
            "points": [
                "从具体麻烦切入｜不追泛泛的大概念",
                "先做小版本交付｜用 AI 把半天活压成半小时",
                "真实记录过程｜把踩坑经验写出来更有共鸣",
            ],
            "metric": {},
            "callout": "有具体想看的方向，可以在评论区告诉我",
            "swipe_hint": "",
        },
    ]


def _build_distilled_synthesis(dossiers: list[dict], diag: dict, angle: str, custom_focus: str = "") -> dict:
    n = len(dossiers)
    likes_lbl = _fmt_cn_num(diag["total_likes"]) if diag["total_likes"] else f"{n}篇"
    collect_hint = f"（最高一篇有 {_fmt_cn_num(diag['max_likes'])} 赞，平均藏赞比 {diag['avg_collect_pct']}%）" if diag["avg_collect_pct"] else (f"（累计 {likes_lbl} 赞）" if diag["total_likes"] else "")

    hook = (
        f"这几天翻了 {n} 篇热度挺高的 AI 实操笔记{collect_hint}，发现大家愿意点赞收藏的，"
        f"往往不是代码写得多深，而是把一个具体小需求做成了能直接用上的东西。"
    )
    viral_common = (
        "为什么这几篇容易被点赞收藏？\n"
        + "\n".join(f"{i}. {d}" for i, d in enumerate(diag["drivers"][:3], 1))
    )

    core_blocks: list[str] = []
    all_tools: list[str] = []
    for idx, d in enumerate(dossiers, 1):
        a = d["analysis"] or {}
        for t in (a.get("tech_stack") or []):
            if t and "未详述" not in t and t not in all_tools:
                all_tools.append(t)
        essence = (d["key_points"][0] if d["key_points"] else a.get("what_they_did") or d["title"])[:64]
        extra_arg = d["key_points"][1][:52] if len(d["key_points"]) > 1 else ""
        rev = a.get("revenue_claim") or "原文没提"
        cred = a.get("credibility_tag") or "原文自述"
        blk = (
            f"第{idx}个案例是做{a.get('direction', 'AI应用')}的（{_fmt_cn_num(d['likes'])}赞）："
            f"核心做法是{essence}。"
            + (f"另外比较有启发的一点：{extra_arg}。" if extra_arg else "")
            + f"变现主要靠{a.get('monetization', '轻资产交付')}，收益参考：{rev}（{cred}）。"
        )
        core_blocks.append(blk)
    core = "\n\n".join(core_blocks)
    if len(core) > 460:
        compact_blocks = []
        for idx, d in enumerate(dossiers, 1):
            a = d["analysis"] or {}
            essence = (d["key_points"][0] if d["key_points"] else a.get("what_they_did") or d["title"])[:46]
            compact_blocks.append(
                f"{idx}. {a.get('direction', 'AI应用')}：{essence}。"
                f"变现靠{a.get('monetization', '轻资产交付')}，参考：{a.get('revenue_claim', '原文没提')}（{a.get('credibility_tag', '自述')}）。"
            )
        core = "\n".join(compact_blocks)

    tools_str = "、".join(all_tools[:4]) if all_tools else "AI 提示词、自动化模板和轻量化小工具"
    tech = (
        f"把这几个案例放在一起看，其实核心思路很朴素：用 {tools_str} 把原本要花半天的手工活压成标准化交付，"
        f"不管做模板、本土化小工具还是接单，本质都是在帮别人省时间、拿确定结果。"
    )
    if custom_focus:
        tech += f"这次也重点看了{custom_focus[:40]}。"

    practice = (
        "普通人如果想动手试试，可以先按这 3 步来：\n"
        "1. 去同领域高赞评论区找一个大家反复问、又懒得自己折腾的小问题\n"
        "2. 花一两个晚上用 AI 整理成文档模板、Skill 或小工具，先给身边两三个人用起来\n"
        "3. 把做的过程和前后对比写成真实复盘发出来，看大家反馈再决定要不要继续加功能\n"
        "避坑提醒：别人的收益数字只能当方向参考，千万别一上来花几周憋大系统。"
    )
    cta = "这几个方向里，你最想先拿哪一个动手试试？评论区聊聊想法。"

    titles = [
        f"翻了{n}篇高赞AI笔记，普通人可以这样试",
        "AI副业做不起来，多半卡在这3个地方",
        f"整理了{n}个AI真实做法，这3步最值得抄",
        "别一上来做大项目，先试这几个小切口",
    ]
    sec = {"hook": hook, "viral_common": viral_common, "core": core, "tech": tech, "practice": practice, "cta": cta}
    return {
        "titles": [t[:20] for t in titles],
        **sec,
        "hashtags": ["AI副业", "AI实操", "普通人用AI", "独立开发", "AI工具", "搞钱思路", "经验分享"],
        "slide_plan": _build_viral_slide_plan(dossiers, diag, titles[0][:20], sec),
    }


def synthesize_cases(case_ids: list[int], angle: str = "essence_playbook", custom_focus: str = "") -> dict:
    if not case_ids:
        raise ViralError("请至少勾选 1 个爆款案例")
    if angle not in ANGLES:
        angle = "essence_playbook"
    for cid in case_ids:
        with session_scope() as db:
            c0 = db.get(ViralCase, cid)
            need_refresh = bool(c0 and (not c0.analyzed or c0.analyze_mode == "rule"))
        if need_refresh:
            analyze_case(cid, force=True)

    pers = _persona()
    with session_scope() as db:
        cases = db.query(ViralCase).filter(ViralCase.id.in_(case_ids)).all()
        if not cases:
            raise ViralError("未找到选中的爆款案例")
        # Preserve user selection order
        by_id = {c.id: c for c in cases}
        ordered_cases = [by_id[cid] for cid in case_ids if cid in by_id]
        diag = _traffic_diagnostics(ordered_cases)
        dossiers = []
        for c in ordered_cases:
            cleaned = _clean_case_material(c.raw_content or "", c.extracted_media_text or "")
            dossiers.append({
                "id": c.id,
                "title": c.title,
                "likes": c.likes,
                "collects": c.collects,
                "comments": c.comments,
                "collect_ratio_pct": int(round((c.collects / c.likes) * 100)) if (c.likes and c.collects) else 0,
                "url": c.note_url,
                "analysis": c.analysis or {},
                "clean_raw": cleaned["clean_raw"],
                "clean_speech": cleaned["clean_speech"],
                "clean_frames": cleaned["clean_frames"],
                "key_points": cleaned["key_points"],
            })

    angle_name, angle_desc = ANGLES[angle]
    data, mode, llm_warning = None, "template", ""
    if llm.llm_available():
        try:
            sysmsg = (
                f"你是小红书真实分享型创作者「{pers.get('name', 'AI 创作者')}」，人设：{pers.get('bio', '')}；语气：{pers.get('tone', '')}；"
                f"绝对禁用词汇（去 AI 味）：{list(dict.fromkeys(list(pers.get('banned_words', [])) + list(writer.AI_CLICHE_WORDS)))}。\n"
                f"任务：把【对标案例库】中 {len(dossiers)} 篇高流量笔记的精华消化掉，写成一篇**像真人自己复盘笔记一样自然、有温度、可动手试**的小红书图文，并规划 6 页极简手记风配图大纲。\n"
                f"整合角度：{angle_name}（{angle_desc}）。{('用户额外要求：' + custom_focus) if custom_focus else ''}\n"
                "【去 AI 味与高转化规则】\n"
                "1. 像跟朋友聊天一样第一人称开场（例如“这几天翻了几个做AI小工具的帖子，越看越有意思…”），用大白话讲清楚为什么这些笔记让人愿意点赞收藏，严禁使用“底层逻辑/闭环/SOP/赋能/杠杆/痛点/赛道/流量密码/熬夜拆完/建议先收藏/防走丢/👇”；\n"
                "2. 严禁段首用“📌/🔥/💡/🛠️/⚠️”这类营销号图标，也不要机械列出工整对称的“• 干了什么：… • 如何盈利：…”，用自然段落和口语把每篇最值钱的做法、盈利方式和客观收益标注（必须标注自述/原文没提）串起来；\n"
                "3. 给出 3 个普通人周末就能动手的实操小步骤和 1 句实在的避坑提醒；\n"
                "4. 4 个备选标题（每个≤20字，平实有信息量，不像营销号）；正文总长 650~900 字，长短句错落，整篇最多 0-1 个克制的 emoji；\n"
                "5. 同步产出 6 页极简手记风配图 `slide_plan`（角色依次为 cover, viral_logic, case_matrix, key_args, playbook, cta）：标题≤14字、每页最多4条要点、每条≤32字（可用「短标签｜内容」），cover 的 `swipe_hint` 保持克制（如“往左滑看笔记 →”）。\n"
                "输出严格 JSON：\n"
                "{\"titles\":[4个≤20字标题],"
                "\"hook\":\"真人聊天式开头(2-3句，≤90字)\","
                "\"viral_common\":\"为什么这几篇容易火(2-3条大白话，≤180字)\","
                "\"core\":\"多案例精华提纯(自然口语分段，≤340字)\","
                "\"tech\":\"背后方法与工具点评(≤130字)\","
                "\"practice\":\"普通人可以先试的3步 + 避坑提醒(≤220字)\","
                "\"cta\":\"随口一问的互动结尾(≤50字)\","
                "\"hashtags\":[6-8个不带#号的话题],"
                "\"slide_plan\":[{\"role\":\"cover|viral_logic|case_matrix|key_args|playbook|cta\",\"kicker\":\"顶部小标签\",\"title\":\"主标题\",\"subtitle\":\"副标题\",\"points\":[\"短标签｜内容\"],\"metric\":{\"value\":\"数字或空\",\"label\":\"说明\"},\"callout\":\"底部避坑/笔记条或空\",\"swipe_hint\":\"封面引导语或空\"}]}"
            )
            prompt_payload = {
                "traffic_diagnostics": diag,
                "cases": [
                    {
                        "title": d["title"],
                        "likes": d["likes"],
                        "collects": d["collects"],
                        "comments": d["comments"],
                        "collect_ratio_pct": d["collect_ratio_pct"],
                        "analysis": d["analysis"],
                        "key_points": d["key_points"],
                        "clean_raw": d["clean_raw"][:600],
                        "clean_speech_excerpt": d["clean_speech"][:900],
                        "clean_frames_excerpt": d["clean_frames"][:400],
                    }
                    for d in dossiers
                ],
            }
            data = llm.chat_json(sysmsg, "【对标爆款案例库】\n" + str(prompt_payload), temperature=0.65, max_tokens=4000, retries=1)
            if isinstance(data, list) and data and isinstance(data[0], dict):
                data = data[0]
            if not isinstance(data, dict) or not data.get("core"):
                data = None
            else:
                mode = "llm"
        except Exception as e:
            llm_warning = f"主大模型调用失败（{redact(str(e))[:120]}），已启用高密度结构化提纯引擎生成。"
            data = None
    else:
        llm_warning = "当前默认大模型不可用（可能未配置或鉴权失败），已启用高密度结构化提纯引擎生成；可在「模型与 API」更新密钥或切换 CLI 模型。"

    fallback_data = _build_distilled_synthesis(dossiers, diag, angle, custom_focus=custom_focus)
    if not isinstance(data, dict):
        data = fallback_data

    titles = [str(t).strip()[:20] for t in (data.get("titles") or []) if str(t).strip()][:4] or fallback_data["titles"]
    sec_text = {k: str(data.get(k, "") or "").strip() for k in ("hook", "viral_common", "core", "tech", "practice", "cta")}
    if not sec_text["viral_common"]:
        sec_text["viral_common"] = fallback_data["viral_common"]
    for k in ("hook", "viral_common", "core", "tech", "practice", "cta"):
        if sec_text[k]:
            sec_text[k], _ = writer._rule_de_ai_rewrite(sec_text[k])
    slide_plan = _normalize_slide_plan(data.get("slide_plan"), _build_viral_slide_plan(dossiers, diag, titles[0], sec_text))
    sec = {
        **sec_text,
        "_slide_plan": slide_plan,
        "_viral_meta": {
            "angle": angle,
            "angle_name": angle_name,
            "diagnostics": diag,
            "case_ids": [d["id"] for d in dossiers],
            "llm_warning": llm_warning,
        },
    }
    tags = [str(h).lstrip("#").strip() for h in (data.get("hashtags") or []) if str(h).strip()][:8] or fallback_data["hashtags"]
    refs = [{"name": f"小红书对标：{d['title'][:28]}（赞 {_fmt_cn_num(d['likes'])}）", "url": d["url"] or "https://www.xiaohongshu.com", "type": "viral_case"} for d in dossiers]

    with session_scope() as db:
        art = Article(
            title=titles[0][:20],
            title_candidates=titles,
            hook=sec_text["hook"],
            body=writer.assemble_body(sec),
            sections=sec,
            hashtags=tags,
            references_json=refs,
            style="trend_analysis",
            category="AI商业",
            status="draft",
            gen_mode=mode,
            visual_template="memo_note",
        )
        db.add(art)
        db.flush()
        writer.add_version(db, art, f"爆款精华整合（{len(dossiers)} 篇 · {angle_name}）")
        aid = art.id
        for cid in case_ids:
            vc = db.get(ViralCase, cid)
            if vc:
                used = list(vc.used_article_ids or [])
                if aid not in used:
                    used.append(aid)
                vc.used_article_ids = used
    try:
        writer.quality_check(aid)
    except Exception:
        pass
    return {
        "article_id": aid,
        "mode": mode,
        "case_count": len(dossiers),
        "diagnostics": diag,
        "llm_warning": llm_warning,
    }
