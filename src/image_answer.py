# -*- coding: utf-8 -*-
"""
创新点四 · 阶段五：把图片检索结果接到聊天回答里（App/llm_client.py 用）

放置位置：<项目根>/src/image_answer.py

`build_image_answer(query, knowledge_records=...)` → HTML 字符串（没有图/失败 → ""）
  * 懒加载全局 ClipEmbedder + 线程锁（Gradio 会并发）
  * 检索结果全部走 ImageSearchEngine（已含审核过滤）
  * 缩略图转 base64 data URI 内嵌（不依赖 gradio 静态文件路由）
  * 只用于"附在文字回答后面"，不参与文字检索、不改文字结果
"""
from __future__ import annotations

import base64
import html
import io
import threading
from pathlib import Path
from typing import Optional

_ROOT = Path(__file__).resolve().parents[1]
_LOCK = threading.Lock()
_EMBEDDER = None


def _get_embedder():
    global _EMBEDDER
    if _EMBEDDER is None:
        from src.image_clip import ClipEmbedder
        _EMBEDDER = ClipEmbedder()
    return _EMBEDDER


def _thumb_data_uri(path: str | Path, max_side: int = 640, quality: int = 78) -> str:
    """读本地图片 → 缩到 max_side → JPEG base64 data URI（避免每次聊天塞几 MB 原图）。"""
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _is_portrait(path: str | Path) -> bool:
    """竖图不要用 object-fit:cover 裁切（会裁掉画面主体），改用 contain 完整展示。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.height > im.width
    except Exception:
        return False


def _caption_parts(r: dict) -> tuple[str, str]:
    """生成卡片图注：地点 + 场景/时段标签（不展示内部 image_id 与匹配分）。"""
    spot = (r.get("spot_name") or "").strip()
    if not spot or spot == "西安美食":
        # 「西安美食」不是地名，这种图用图片名更有信息量
        name = (r.get("image_name") or "").strip()
        if name:
            spot = name.split("·")[-1].strip() or "西安"
    if not spot:
        spot = "西安"
    bits = []
    scene = (r.get("scene_type") or "").strip()
    if scene and scene not in ("其他", "未确认"):
        bits.append(scene)
    tod = (r.get("time_of_day") or "").strip()
    if tod and tod not in ("未确认", "其他") and tod not in bits:
        bits.append(tod)
    return spot, " · ".join(bits)


def render_images_html(results: list, root: Optional[str | Path] = None,
                       width: int = 300,
                       requested_count: Optional[int] = None) -> str:
    """把 ImageSearchEngine.search()["results"] 渲染成响应式图片卡片。

    参数 width 仅为兼容旧调用保留；排版现在由 App/main.py 的 .xg-gallery
    样式表统一控制（3 列网格、4:3 画幅、圆角卡片、竖图完整展示）。
    """
    if not results:
        return ""
    root = Path(root or _ROOT)
    items = []
    for r in results:
        ap = r.get("abs_path") or str(root / (r.get("image_path") or ""))
        try:
            uri = _thumb_data_uri(ap)
        except Exception as e:            # 单张坏了跳过，不影响其它
            print(f"[Image] 缩略图失败 {r.get('image_id')}: {e}")
            continue
        spot, meta = _caption_parts(r)
        alt = html.escape((spot + " " + meta).strip(), quote=True)
        media_cls = "xg-gallery-media is-portrait" if _is_portrait(ap) else "xg-gallery-media"
        meta_html = ('<span class="xg-gallery-meta">' + html.escape(meta) + "</span>") if meta else ""
        items.append(
            '<figure class="xg-gallery-card">'
            f'<div class="{media_cls}"><img src="{uri}" alt="{alt}" loading="lazy" '
            'referrerpolicy="no-referrer" '
            "onerror=\"this.dataset.loadError='1';console.error('[xg-gallery] 图片加载失败',this.alt||'未知图片')\">"
            '</div>'
            '<figcaption class="xg-gallery-cap">'
            f'<span class="xg-gallery-spot" title="{html.escape(spot, quote=True)}">'
            f'{html.escape(spot)}</span>{meta_html}'
            "</figcaption></figure>"
        )
    if not items:
        return ""
    count = len(items)
    note = "图片来自本地已审核的西安景点图片库"
    if requested_count and count < int(requested_count):
        note += f" · 符合条件的已审核图片只有 {count} 张"
    return (
        '\n\n<div class="xg-gallery" role="group" aria-label="相关图片">'
        '<div class="xg-gallery-head">'
        '<span class="xg-gallery-title"><span class="xg-gallery-mark"></span>相关图片</span>'
        f'<span class="xg-gallery-count">{count} 张</span>'
        "</div>"
        '<div class="xg-gallery-grid">' + "".join(items) + "</div>"
        f'<div class="xg-gallery-note">{html.escape(note)}</div>'
        "</div>\n"
    )


def build_image_answer(query: str, knowledge_records=None, top_k: int = 3,
                       project_root: Optional[str | Path] = None,
                       db_path: Optional[str | Path] = None,
                       status_out: Optional[dict] = None,
                       context_queries: Optional[list] = None) -> str:
    """一条问题 → 图片 HTML（没有相关图片 / 任何异常 → ""）。

    status_out 是给调用方（llm_client）用的可选状态字典：例如用户明确
    想看图、但图库没有符合条件的结果时，调用方需要把这一点告诉模型，
    让它如实说明，而不是承诺发图或假装已经展示。

    context_queries 是本轮之前的最近几条用户消息（按时间正序）：
    用于"给我来几张图片"这类追问——从里面找回最近一次带有
    景点/场景/主题/时段约束的问题，作为上一轮意图传给分析器继承。
    """
    if status_out is not None:
        status_out.clear()
    try:
        from src.image_search import ImageSearchEngine

        with _LOCK:
            eng = ImageSearchEngine(db_path=db_path, project_root=project_root,
                                    use_clip=True, embedder=_get_embedder())
            try:
                previous_intent = None
                for prev_q in reversed(list(context_queries or [])):
                    prev_q = (prev_q or "").strip()
                    if not prev_q:
                        continue
                    it = eng.analyzer.analyze(prev_q)
                    if (it.get("spots") or it.get("scene_types")
                            or it.get("topic_terms") or it.get("time_of_day")):
                        previous_intent = it
                        break
                out = eng.search(query or "", top_k=top_k,
                                 knowledge_records=knowledge_records or None,
                                 previous_intent=previous_intent)
            finally:
                eng.close()
        intent = out.get("intent") or {}
        results = out.get("results") or []
        meta = out.get("meta") or {}
        if status_out is not None:
            captions = []
            for r in results:
                spot, label = _caption_parts(r)
                captions.append((spot + (" · " + label if label else "")).strip())
            status_out.update({
                "needs_image": bool(intent.get("needs_image")),
                "returned": len(results),
                "requested_count": intent.get("requested_count"),
                "reason": meta.get("reason"),
                "candidates": meta.get("candidates", 0),
                "image_captions": captions,
                "inherited": bool(intent.get("inherited")),
            })
        req_count = intent.get("requested_count")
        html_str = render_images_html(results, project_root or _ROOT,
                                      requested_count=req_count)
        print(f"[Image] needs={intent.get('needs_image')} "
              f"results={len(results)} html_len={len(html_str)} "
              f"clip_used={meta.get('clip_used')} "
              f"inherited={intent.get('inherited')}")
        return html_str
    except Exception as e:                 # 图片挂了绝不能拖垮文字回答
        print(f"[Image] 跳过：{type(e).__name__}: {e}")
        if status_out is not None:
            status_out["error"] = f"{type(e).__name__}: {e}"
        return ""


if __name__ == "__main__":
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else "兵马俑里面是什么样子的？"
    h = build_image_answer(q)
    print("html length", len(h))
    print(h[:300])
