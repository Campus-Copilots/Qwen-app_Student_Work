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


def render_images_html(results: list, root: Optional[str | Path] = None,
                       width: int = 300) -> str:
    """把 ImageSearchEngine.search()["results"] 渲染成 HTML（含图注/得分）。"""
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
        cap = f"{r.get('spot_name') or ''} · {r.get('scene_type') or ''}".strip(" ·")
        alt = html.escape(cap, quote=True)
        meta = html.escape(f"{r.get('image_id')} · 匹配分 {r.get('score')}", quote=True)
        items.append(
            '<div style="display:inline-block;width:%dpx;margin:6px 10px 6px 0;'
            'vertical-align:top;">'
            '<img src="%s" alt="%s" width="%d" referrerpolicy="no-referrer" '
            'style="border-radius:8px;display:block;">'
            '<div style="font-size:12px;color:#555;margin-top:2px;">%s</div>'
            '<div style="font-size:11px;color:#999;">%s</div>'
            '</div>' % (width, uri, alt, width, html.escape(cap), meta))
    if not items:
        return ""
    return ('\n\n<div style="margin-top:10px;">'
            '<div style="font-weight:bold;margin-bottom:4px;">🖼 相关图片（独立图片库）</div>'
            '<div>' + "".join(items) + '</div></div>\n')


def build_image_answer(query: str, knowledge_records=None, top_k: int = 3,
                       project_root: Optional[str | Path] = None,
                       db_path: Optional[str | Path] = None) -> str:
    """一条问题 → 图片 HTML（没有相关图片 / 任何异常 → ""）。"""
    try:
        from src.image_search import ImageSearchEngine

        with _LOCK:
            eng = ImageSearchEngine(db_path=db_path, project_root=project_root,
                                    use_clip=True, embedder=_get_embedder())
            try:
                out = eng.search(query or "", top_k=top_k,
                                 knowledge_records=knowledge_records or None)
            finally:
                eng.close()
        html_str = render_images_html(out.get("results") or [], project_root or _ROOT)
        print(f"[Image] needs={out['intent'].get('needs_image')} "
              f"results={len(out.get('results') or [])} html_len={len(html_str)} "
              f"clip_used={out['meta'].get('clip_used')}")
        return html_str
    except Exception as e:                 # 图片挂了绝不能拖垮文字回答
        print(f"[Image] 跳过：{type(e).__name__}: {e}")
        return ""


if __name__ == "__main__":
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else "兵马俑里面是什么样子的？"
    h = build_image_answer(q)
    print("html length", len(h))
    print(h[:300])
