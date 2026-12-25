# -*- coding: utf-8 -*-
"""
创新点四 · 阶段五：图片智能检索主模块（独立于文本检索）

放置位置：<项目根>/src/image_search.py

典型调用：
    from src.image_search import ImageSearchEngine
    eng = ImageSearchEngine()                      # 默认 data/tourism_images.db
    out = eng.search("兵马俑里面是什么样子的？", top_k=3)
    for r in out["results"]:
        print(r["image_id"], r["score"], r["spot_name"], r["scene_type"], r["file_path"])

独立调用（不经文本检索）也能工作；要和文本检索协同，把 hybrid 的
 (record_type, record_id) 通过 knowledge_records=[("旅游问答","Q2"), ...] 传进来即可。

返回结构（统一）：
{
 "query": str,
 "intent": {…图片需求识别结果…},
 "results": [ {
     "image_id","image_name","spot_name","area","scene_type","image_type","time_of_day",
     "description","file_path","abs_path","tags","knowledge_refs","knowledge_ids",
     "source_type","source_platform","source_url","review_status","allow_use",
     "score","clip_similarity","score_breakdown","penalty"
 } ],
 "meta": {"clip_used": bool, "clip_error": str|None, "candidates": n}
}
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.image_database import get_connection
from src.image_intent import ImageIntentAnalyzer
from src.image_recall import recall_for_intent
from src.image_reranker import rerank_images, explain


# ---------------------------------------------------------------
# 与文本检索的接口
# ---------------------------------------------------------------
def knowledge_records_from_results(items: Iterable[dict]) -> List[Tuple[str, str]]:
    """把 hybrid_search 的 top-k 结果转成 [(record_type, record_id), ...]。"""
    out = []
    for it in items or []:
        rt = it.get("record_type") or it.get("数据类型") or it.get("type")
        rid = it.get("record_id") or it.get("序号") or it.get("id")
        if rt and rid:
            out.append((str(rt), str(rid)))
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------
# 输出整理
# ---------------------------------------------------------------
def to_public_result(item: dict, root: Path) -> dict:
    """把 reranker 的 item 整理成给前端/调用方的统一结构。"""
    fp = item.get("file_path") or ""
    kr = item.get("knowledge_refs") or []
    return {
        "image_id": item.get("image_id"),
        "image_name": item.get("image_name"),
        "spot_name": item.get("spot_name"),
        "area": item.get("area"),
        "scene_type": item.get("scene_type"),
        "image_type": item.get("image_type"),
        "time_of_day": item.get("time_of_day"),
        "description": item.get("description"),
        "image_path": fp,                           # 相对项目根（库里存的）
        "abs_path": str((root / fp).resolve()) if fp else None,
        "tags": item.get("tags") or [],
        "knowledge_refs": kr,
        "knowledge_ids": [f"{k.get('record_type')}:{k.get('record_id')}" for k in kr],
        "source_type": item.get("source_type"),
        "source_platform": item.get("source_platform"),
        "source_url": item.get("source_url"),
        "review_status": item.get("review_status"),
        "allow_use": item.get("allow_use"),
        "score": item.get("score"),
        "clip_similarity": item.get("clip_similarity"),
        "score_breakdown": item.get("score_breakdown"),
        "penalty": item.get("penalty"),
        "explain": explain(item),
    }


# ---------------------------------------------------------------
# 主引擎
# ---------------------------------------------------------------
class ImageSearchEngine:
    def __init__(self, db_path: Optional[str | Path] = None,
                 project_root: Optional[str | Path] = None,
                 use_clip: bool = True, embedder=None):
        self.root = Path(project_root).resolve() if project_root else Path(__file__).resolve().parents[1]
        self.db_path = Path(db_path).expanduser().resolve() if db_path else None
        self.conn = get_connection(self.db_path)
        self.analyzer = ImageIntentAnalyzer(self.conn, self.root)
        self.use_clip = use_clip
        self.embedder = embedder
        self.clip_error: Optional[str] = None
        self._vectors: Optional[Dict[str, Any]] = None

    # ---- 资源 ----
    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass

    def _clip_scores(self, text: str, candidates: Sequence[dict]) -> Dict[str, float]:
        """算 text 与候选图片的余弦相似度；任何异常都降级为空（不影响其它特征）。"""
        if not candidates:
            return {}
        try:
            from src.image_clip import ClipEmbedder, build_image_vectors, load_vectors

            if self.embedder is None:
                self.embedder = ClipEmbedder()
            vectors, meta = load_vectors(self.root)
            if not vectors or meta.get("model") != self.embedder.model_id:
                build_image_vectors(self.conn, self.embedder, project_root=self.root,
                                    verbose=False)
                vectors, meta = load_vectors(self.root)
            qv = self.embedder.embed_texts([text])[0]
            out = {}
            for c in candidates:
                v = vectors.get(c["image_id"])
                if v is not None:
                    out[c["image_id"]] = float(qv @ v)
            return out
        except Exception as exc:  # 模型/依赖/网络任何问题都不许把问答带崩
            self.clip_error = f"{type(exc).__name__}: {exc}"
            return {}

    # ---- 检索 ----
    def search(self, query: str, *, top_k: int = 3,
               previous_intent: Optional[dict] = None,
               knowledge_records: Optional[Sequence[Tuple[str, str]]] = None,
               use_clip: Optional[bool] = None,
               eligible_only: bool = True,
               require_file: bool = True) -> dict:
        """输入一句中文旅游问题 → 返回 intent / results / meta。"""
        # 兼容：knowledge_records 可能是 hybrid_search 的 dict 列表，也可能是 (type,id) 元组
        if knowledge_records:
            try:
                if isinstance(knowledge_records[0], dict):
                    knowledge_records = knowledge_records_from_results(knowledge_records)
                else:
                    knowledge_records = [(str(a), str(b)) for a, b in knowledge_records]
            except Exception:
                knowledge_records = None

        intent = self.analyzer.analyze(query, previous=previous_intent)
        out = {"query": query, "intent": intent, "results": [],
               "meta": {"clip_used": False, "clip_error": None, "candidates": 0}}

        if not intent.get("needs_image"):
            out["meta"]["reason"] = "no_image_needed"
            return out

        candidates = recall_for_intent(self.conn, intent, knowledge_records or None)
        out["meta"]["candidates"] = len(candidates)
        if not candidates:
            out["meta"]["reason"] = "no_candidates"
            return out

        clip_on = self.use_clip if use_clip is None else use_clip
        sims: Dict[str, float] = {}
        if clip_on:
            sims = self._clip_scores(intent.get("clip_query") or query, candidates)
            out["meta"]["clip_used"] = bool(sims)
            if self.clip_error:
                out["meta"]["clip_error"] = self.clip_error

        ranked = rerank_images(
            candidates, intent, clip_sims=sims or None,
            knowledge_records=knowledge_records or None,
            eligible_only=eligible_only, require_file=require_file,
            project_root=self.root, top_k=None)   # 先不截断：等硬约束过滤完再 top_k

        # 用户点了景点但候选全不是这个景点（如 "钟楼晚上" 只靠 time 召回了大雁塔）：
        # 宁可返回空，也不拿别处图片硬凑 —— "地点不确定就不强行匹配"
        if intent.get("spots"):
            ranked = [x for x in ranked
                      if (x.get("score_breakdown") or {}).get("spot", 0) > 0]
            out["meta"]["spot_guard"] = "filtered_to_requested_spot"

        # 用户点名了场景（内部/夜景/入口/美食…）：没有匹配场景的候选不要硬凑
        if intent.get("scene_types"):
            matched = [x for x in ranked
                       if (x.get("score_breakdown") or {}).get("scene", 0) > 0]
            out["meta"]["scene_guard"] = "filtered_to_requested_scene"
            ranked = matched

        # 用户点名了时段：没匹配到该时段的图 → 宁缺毋滥
        if intent.get("time_of_day"):
            matched = [x for x in ranked
                       if (x.get("score_breakdown") or {}).get("time", 0) > 0]
            out["meta"]["time_guard"] = "filtered_to_requested_time"
            ranked = matched

        # 用户没点景点、但点了主题（"博物馆的图片"）：
        # 标签/描述完全不含该主题的图（美食、交通等）直接丢掉，宁缺毋滥。
        # 注意：打分用的 terms 会过滤单字词（如"寺"），所以守门除了看 tag/desc 得分，
        # 还要对主题词做一次原始子串检查兜底。
        if not intent.get("spots") and intent.get("topic_terms"):
            tts = [t for t in intent["topic_terms"] if t]

            def _topic_hit(x: dict) -> bool:
                bd = x.get("score_breakdown") or {}
                if (bd.get("tag") or 0) > 0 or (bd.get("desc") or 0) > 0:
                    return True
                blob = (" ".join(x.get("tags") or []) + " "
                        + (x.get("description") or "") + " "
                        + (x.get("image_name") or ""))
                return any(t in blob for t in tts)

            ranked = [x for x in ranked if _topic_hit(x)]
            out["meta"]["topic_guard"] = "filtered_to_requested_topic"

        ranked = ranked[:max(0, int(top_k))]
        out["results"] = [to_public_result(x, self.root) for x in ranked]
        out["meta"]["returned"] = len(out["results"])
        return out


# ---------------------------------------------------------------
# 便捷入口（安全版：任何异常 → 空结果，不拖垮文本问答）
# ---------------------------------------------------------------
def search_images(query: str, *, top_k: int = 3, db_path=None, project_root=None,
                  previous_intent: Optional[dict] = None,
                  knowledge_records: Optional[Sequence[Tuple[str, str]]] = None,
                  use_clip: bool = True, eligible_only: bool = True) -> dict:
    try:
        eng = ImageSearchEngine(db_path, project_root, use_clip=use_clip)
        try:
            return eng.search(query, top_k=top_k, previous_intent=previous_intent,
                              knowledge_records=knowledge_records,
                              eligible_only=eligible_only)
        finally:
            eng.close()
    except Exception as exc:
        return {"query": query, "intent": None, "results": [],
                "meta": {"clip_used": False, "clip_error": f"{type(exc).__name__}: {exc}",
                         "candidates": 0, "error": True}}


if __name__ == "__main__":
    import json
    import sys

    q = sys.argv[1] if len(sys.argv) > 1 else "兵马俑里面是什么样子的？"
    out = search_images(q, top_k=3, use_clip=False)   # 默认 demo 不强制下载模型
    print(json.dumps(out["intent"], ensure_ascii=False, indent=2))
    for r in out["results"]:
        print(r["image_id"], r["score"], r["spot_name"], r["scene_type"], r["file_path"])
    print("meta:", out["meta"])
