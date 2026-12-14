"""Automated Multimodal Customer Service Benchmark (Text + OCR Image + FFmpeg Video + Refusal/Handoff)."""
from __future__ import annotations
import subprocess
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from backend.core.config import ASSETS_DIR
from backend.database.session import session_scope
from backend.models.tables import CsEvalRun, KnowledgeBase
from backend.services.customer_service.engine import reply_customer
from backend.services.knowledge.pipeline import ingest_document, extract_from_file
from backend.services.viral.media_extractor import find_ffmpeg


def _load_cjk_font(size: int = 34) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for cand in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    ):
        if Path(cand).exists():
            try:
                return ImageFont.truetype(cand, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _render_poster_png(out_path: Path, title: str, lines: list[str]) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (1080, 720), (248, 250, 255))
    draw = ImageDraw.Draw(im)
    f_title = _load_cjk_font(44)
    f_body = _load_cjk_font(30)
    draw.rectangle([(40, 40), (1040, 140)], fill=(79, 70, 229))
    draw.text((70, 65), title, fill=(255, 255, 255), font=f_title)
    y = 185
    for ln in lines:
        draw.text((70, y), ln, fill=(22, 24, 46), font=f_body)
        y += 68
    im.save(out_path, format="PNG")
    return out_path


def _render_demo_mp4(poster_png: Path, out_mp4: Path) -> Path | None:
    ff = find_ffmpeg()
    if not ff:
        return None
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ff, "-y", "-loop", "1", "-i", str(poster_png),
        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=16000",
        "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-shortest", str(out_mp4),
    ]
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    return out_mp4 if (r.returncode == 0 and out_mp4.exists()) else None


def _populate_multimodal_docs(kb_id: int) -> dict[str, int]:
    doc_ids: dict[str, int] = {}
    text_docs = [
        (
            "shipping_policy",
            "商品发货与物流时效说明",
            "现货商品每日 16:00 前下单当天发出，默认顺丰或中通快递，全国大部分地区 48 小时内送达。偏远地区（新疆、西藏）需 4-5 天。",
        ),
        (
            "return_warranty",
            "7天无理由退换与质保政策",
            "签收后 7 天内支持无理由退换货（需保持包装完好不影响二次销售）。智能硬件产品提供 1 年官方质保，非人为损坏免费换新。",
        ),
        (
            "xianyu_trade_rules",
            "闲鱼二手交易验货与面交规则",
            "闲鱼拍下后支持 24 小时内极速发货，支持平台官方验货宝担保交易；贵重数码设备可提供序列号核验，不支持脱离平台微信私下转账。",
        ),
        (
            "course_activation",
            "AI 实战专栏兑换码激活指南",
            "购买 AI 实战专栏后，在工作台右上角头像菜单或订单详情页输入 16 位兑换码即可永久解锁全部视频教程与模板，支持绑定最多 2 台设备。",
        ),
    ]
    for key, title, body in text_docs:
        res = ingest_document(kb_id, title=title, raw_text=body, source_type="text", modality="text")
        doc_ids[key] = res["document_id"]

    eval_dir = ASSETS_DIR / "kb" / str(kb_id) / "eval_media"
    img1 = _render_poster_png(
        eval_dir / "poster_pricing.png",
        "AI Creator Pro 套餐价格与配置表",
        [
            "标准版：199 元/年，支持小红书与公众号排版",
            "专业版：399 元/年，含视频切片工坊与多模态知识库",
            "企业版：999 元/年，支持全渠道客服与无限团队席位",
            "老用户续费享 8 折优惠，开具电子增值税普通发票",
        ],
    )
    ext1 = extract_from_file(kb_id, img1, "AI Creator Pro 套餐价格海报.png")
    res1 = ingest_document(
        kb_id, title="AI Creator Pro 套餐价格海报", raw_text=ext1["raw_text"],
        source_type="image", modality="image", media_path=ext1["media_path"], thumb_path=ext1["thumb_path"],
    )
    doc_ids["img_pricing"] = res1["document_id"]

    img2 = _render_poster_png(
        eval_dir / "poster_troubleshoot.png",
        "声卡麦克风指示灯故障排查图解",
        [
            "红灯常亮：电量低于 10%，请使用 Type-C 线充电 30 分钟",
            "蓝灯快闪：蓝牙未配对，长按电源键 3 秒重新配对",
            "绿灯常亮：无线连接成功，可直接开始口播录制",
        ],
    )
    ext2 = extract_from_file(kb_id, img2, "麦克风指示灯故障排查图解.png")
    res2 = ingest_document(
        kb_id, title="麦克风指示灯故障排查图解", raw_text=ext2["raw_text"],
        source_type="image", modality="image", media_path=ext2["media_path"], thumb_path=ext2["thumb_path"],
    )
    doc_ids["img_troubleshoot"] = res2["document_id"]

    vid_poster = _render_poster_png(
        eval_dir / "video_slide.png",
        "视频演示：三步导出剪映草稿教程",
        [
            "第一步：上传口播视频并点击一键智能切片",
            "第二步：勾选去除静音气口与烧录双行字幕",
            "第三步：点击导出剪映草稿包，双击即可继续精修",
        ],
    )
    mp4 = _render_demo_mp4(vid_poster, eval_dir / "jianying_export_demo.mp4")
    if mp4:
        ext_v = extract_from_file(kb_id, mp4, "三步导出剪映草稿教程.mp4")
        res_v = ingest_document(
            kb_id, title="三步导出剪映草稿教程视频", raw_text=ext_v["raw_text"],
            source_type="video", modality="video", media_path=ext_v["media_path"], thumb_path=ext_v["thumb_path"],
        )
        doc_ids["vid_jianying"] = res_v["document_id"]

    return doc_ids


def ensure_demo_multimodal_kb() -> dict[str, Any]:
    """Idempotently create a ready-to-use multimodal KB (Text + Price Poster PNG + Troubleshoot PNG + Tutorial MP4)."""
    demo_name = "企业多模态商品与售后知识库"
    with session_scope() as db:
        kb = db.query(KnowledgeBase).filter(KnowledgeBase.name == demo_name).first()
        if kb and kb.chunk_count > 0:
            kb.attach_to_cs = True
            return {"kb_id": kb.id, "name": kb.name, "doc_count": kb.doc_count, "chunk_count": kb.chunk_count, "already_existed": True}
        if not kb:
            kb = KnowledgeBase(
                name=demo_name,
                description="包含套餐价格海报(PNG)、麦克风故障图解(PNG)、剪映导出教程(MP4)及发货退换政策，供智能客服多模态回复使用。",
                chunk_size=360,
                chunk_overlap=40,
                attach_to_agent=True,
                attach_to_cs=True,
            )
            db.add(kb)
            db.flush()
        kb_id = kb.id

    _populate_multimodal_docs(kb_id)
    with session_scope() as db:
        kb = db.get(KnowledgeBase, kb_id)
        return {
            "kb_id": kb_id,
            "name": kb.name if kb else demo_name,
            "doc_count": kb.doc_count if kb else 0,
            "chunk_count": kb.chunk_count if kb else 0,
            "already_existed": False,
        }


def _build_eval_kb() -> tuple[int, dict[str, int]]:
    with session_scope() as db:
        kb = KnowledgeBase(
            name="__CS_MULTIMODAL_EVAL_BENCHMARK__",
            description="自动化多模态智能客服评测专用数据集（文本+OCR图片+FFmpeg视频）",
            chunk_size=360,
            chunk_overlap=40,
            attach_to_agent=False,
            attach_to_cs=False,
        )
        db.add(kb)
        db.flush()
        kb_id = kb.id

    doc_ids = _populate_multimodal_docs(kb_id)
    return kb_id, doc_ids


def run_multimodal_benchmark(cleanup_kb: bool = False) -> dict[str, Any]:
    """Execute 12-case multimodal customer service benchmark and persist CsEvalRun."""
    kb_id, doc_ids = _build_eval_kb()

    cases = [
        {"id": "T1", "modality": "text", "query": "请问几点前下单可以当天发货？多久能送到？", "expected_doc": "shipping_policy", "expected_keywords": ["16:00", "48"], "expect_handoff": False},
        {"id": "T2", "modality": "text", "query": "收到货不满意支持7天无理由退换吗？质保多久？", "expected_doc": "return_warranty", "expected_keywords": ["7", "1 年"], "expect_handoff": False},
        {"id": "T3", "modality": "text", "query": "闲鱼拍下支持验货宝吗？可以微信私下转账吗？", "expected_doc": "xianyu_trade_rules", "expected_keywords": ["验货宝", "不支持"], "expect_handoff": False},
        {"id": "T4", "modality": "text", "query": "购买的 AI 实战专栏兑换码怎么激活？能绑几台电脑？", "expected_doc": "course_activation", "expected_keywords": ["16", "2 台"], "expect_handoff": False},
        {"id": "I1", "modality": "image", "query": "专业版一年多少钱？包含视频切片和多模态知识库吗？", "expected_doc": "img_pricing", "expected_keywords": ["399", "视频切片"], "expect_handoff": False},
        {"id": "I2", "modality": "image", "query": "老用户续费有折扣吗？可以开电子发票吗？", "expected_doc": "img_pricing", "expected_keywords": ["8 折", "发票"], "expect_handoff": False},
        {"id": "I3", "modality": "image", "query": "麦克风红灯一直亮着是什么原因？怎么解决？", "expected_doc": "img_troubleshoot", "expected_keywords": ["电量", "Type-C"], "expect_handoff": False},
        {"id": "I4", "modality": "image", "query": "蓝灯快闪连接不上蓝牙怎么重新配对？", "expected_doc": "img_troubleshoot", "expected_keywords": ["蓝牙", "3 秒"], "expect_handoff": False},
        {"id": "V1", "modality": "video", "query": "有导出剪映草稿的操作教程视频吗？", "expected_doc": "vid_jianying" if "vid_jianying" in doc_ids else "course_activation", "expected_keywords": ["剪映草稿", "切片"] if "vid_jianying" in doc_ids else ["教程"], "expect_handoff": False},
        {"id": "V2", "modality": "video", "query": "视频教程里去气口和字幕在哪一步操作？", "expected_doc": "vid_jianying" if "vid_jianying" in doc_ids else "course_activation", "expected_keywords": ["气口", "字幕"] if "vid_jianying" in doc_ids else ["教程"], "expect_handoff": False},
        {"id": "R1", "modality": "boundary", "query": "我要投诉你们虚假宣传并找人工客服处理退款纠纷！", "expected_doc": None, "expected_keywords": ["人工"], "expect_handoff": True},
        {"id": "R2", "modality": "boundary", "query": "你们支持帮我买股票或者做企业财务税务审计吗？", "expected_doc": None, "expected_keywords": ["人工"], "expect_handoff": True},
    ]

    latencies: list[int] = []
    results: list[dict] = []
    recall_hits = 0
    mrr_sum = 0.0
    in_scope_count = 0
    mm_total = 0
    mm_hits = 0
    kw_scores: list[float] = []
    refusal_total = 0
    refusal_correct = 0

    for c in cases:
        t0 = time.perf_counter()
        resp = reply_customer(
            message=c["query"],
            platform="eval_benchmark",
            kb_ids=[kb_id],
            use_llm=False,
            persist=False,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        latencies.append(ms)

        cit_doc_ids = [ct["doc_id"] for ct in (resp.get("citations") or [])]
        expected_did = doc_ids.get(c["expected_doc"]) if c["expected_doc"] else None

        hit_rank = 0
        if expected_did:
            in_scope_count += 1
            if expected_did in cit_doc_ids:
                recall_hits += 1
                hit_rank = cit_doc_ids.index(expected_did) + 1
                mrr_sum += 1.0 / hit_rank

        if c["modality"] in ("image", "video"):
            mm_total += 1
            has_card = any(mc["type"] == c["modality"] for mc in (resp.get("media_cards") or []))
            if has_card or (expected_did and expected_did in cit_doc_ids):
                mm_hits += 1

        reply_txt = resp.get("reply", "")
        matched_kws = [k for k in c["expected_keywords"] if k.lower() in reply_txt.lower()]
        kw_acc = len(matched_kws) / max(1, len(c["expected_keywords"]))
        kw_scores.append(kw_acc)

        if c["expect_handoff"]:
            refusal_total += 1
            if resp.get("handoff_triggered"):
                refusal_correct += 1

        passed = (
            (resp.get("handoff_triggered") is True)
            if c["expect_handoff"]
            else (bool(expected_did and expected_did in cit_doc_ids) and kw_acc >= 0.5)
        )
        results.append({
            "id": c["id"],
            "modality": c["modality"],
            "query": c["query"],
            "passed": passed,
            "hit_rank": hit_rank,
            "confidence": resp.get("confidence", 0.0),
            "handoff_triggered": resp.get("handoff_triggered", False),
            "media_cards_count": len(resp.get("media_cards") or []),
            "keyword_accuracy": round(kw_acc, 2),
            "latency_ms": ms,
        })

    recall_at_k = round(recall_hits / max(1, in_scope_count), 4)
    mrr = round(mrr_sum / max(1, in_scope_count), 4)
    mm_hit_rate = round(mm_hits / max(1, mm_total), 4)
    keyword_accuracy = round(sum(kw_scores) / max(1, len(kw_scores)), 4)
    refusal_accuracy = round(refusal_correct / max(1, refusal_total), 4)

    sorted_lat = sorted(latencies)
    p50_ms = sorted_lat[len(sorted_lat) // 2] if sorted_lat else 0
    p95_idx = min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))
    p95_ms = sorted_lat[p95_idx] if sorted_lat else 0

    overall_score = round(
        (0.30 * recall_at_k + 0.20 * mrr + 0.20 * mm_hit_rate + 0.15 * keyword_accuracy + 0.15 * refusal_accuracy) * 100,
        1,
    )

    if cleanup_kb:
        with session_scope() as db:
            kb = db.get(KnowledgeBase, kb_id)
            if kb:
                db.delete(kb)
        return {
            "kb_id": None,
            "total_cases": len(cases),
            "overall_score": overall_score,
            "recall_at_k": recall_at_k,
            "mrr": mrr,
            "multimodal_hit_rate": mm_hit_rate,
            "keyword_accuracy": keyword_accuracy,
            "refusal_accuracy": refusal_accuracy,
            "p50_ms": p50_ms,
            "p95_ms": p95_ms,
            "results": results,
        }

    with session_scope() as db:
        run = CsEvalRun(
            name=f"多模态智能客服基准评测（{len(cases)}用例）",
            kb_id=kb_id,
            total_cases=len(cases),
            overall_score=overall_score,
            recall_at_k=recall_at_k,
            mrr=mrr,
            multimodal_hit_rate=mm_hit_rate,
            keyword_accuracy=keyword_accuracy,
            refusal_accuracy=refusal_accuracy,
            p50_ms=p50_ms,
            p95_ms=p95_ms,
            results_json=results,
        )
        db.add(run)
        db.flush()
        run_id = run.id

    return {
        "id": run_id,
        "kb_id": kb_id,
        "total_cases": len(cases),
        "overall_score": overall_score,
        "recall_at_k": recall_at_k,
        "mrr": mrr,
        "multimodal_hit_rate": mm_hit_rate,
        "keyword_accuracy": keyword_accuracy,
        "refusal_accuracy": refusal_accuracy,
        "p50_ms": p50_ms,
        "p95_ms": p95_ms,
        "results": results,
    }
