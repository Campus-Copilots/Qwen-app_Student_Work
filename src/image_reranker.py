# -*- coding: utf-8 -*-
"""
创新点四 · 阶段五：多条件动态重排序

放置位置：<项目根>/src/image_reranker.py

评分 = Σ(各特征 × 按 query_type 的权重) 再乘"硬条件惩罚"：
  - 用户点了景点，但候选不是这个景点 → 分数 ×0.25（防止"语义像但地点错"）
  - 用户点了场景，但候选场景不符   → ×0.6
  - 用户点了时段，但候选时段不符   → ×0.8

特征（全部 0~1，缺的维度不算进加权）：
  spot / area / scene / time / tag / desc / clip / knowledge / source

硬过滤（eligible_only=True）：review_status='审核通过' AND allow_use='是'
（不满足的直接不参与排序 —— 这是"唯一可展示口径"）
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

SOURCE_RELIABILITY = {
    "官方来源": 1.0,
    "授权开放平台": 0.9,
    "其他可核实来源": 0.5,
    "来源不明": 0.2,
}

# 三种问题类型的权重（合计≈1）
WEIGHT_PRESETS = {
    "specific": {  # 问具体场景（内部/夜景/入口/美食）
        "spot": 0.20, "area": 0.08, "scene": 0.24, "time": 0.12, "tag": 0.10,
        "desc": 0.08, "clip": 0.12, "knowledge": 0.04, "source": 0.02,
    },
    "overall": {   # 问景点整体
        "spot": 0.30, "area": 0.05, "scene": 0.10, "time": 0.06, "tag": 0.10,
        "desc": 0.08, "clip": 0.22, "knowledge": 0.07, "source": 0.02,
    },
    "generic": {   # 泛推荐，没有明确景点
        "spot": 0.00, "area": 0.00, "scene": 0.10, "time": 0.03, "tag": 0.20,
        "desc": 0.18, "clip": 0.38, "knowledge": 0.09, "source": 0.02,
    },
}

TIME_TAG_SYNONYMS = {
    "夜晚": ("夜景", "夜", "灯光", "亮灯"),
    "黄昏日落": ("黄昏", "傍晚", "夕阳", "日落"),
    "白天": ("白天", "日景"),
}


# ---------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------
def _terms(intent: dict) -> List[str]:
    """用于 tag / desc 文本匹配的 term：关键词 + 主题 + 景点名 + 时间同义词。"""
    out: List[str] = []
    out += list(intent.get("keywords") or [])
    out += list(intent.get("themes") or [])
    out += list(intent.get("spots") or [])
    out += list(intent.get("areas") or [])
    if intent.get("time_of_day"):
        out.append(intent["time_of_day"])
        out += list(TIME_TAG_SYNONYMS.get(intent["time_of_day"], ()))
    seen, res = set(), []
    for t in out:
        t = str(t or "").strip()
        if len(t) >= 2 and t not in seen:
            seen.add(t)
            res.append(t)
    return res


def _ratio(hits: int, denom: int) -> float:
    return min(1.0, hits / max(1, denom))


def _tag_score(cand: dict, terms: Sequence[str]) -> Optional[float]:
    if not terms:
        return None
    tags = cand.get("tags") or []
    hit = sum(1 for t in terms if any(t == g or t in g or g in t for g in tags))
    return _ratio(hit, min(3, len(terms)))


def _desc_score(cand: dict, terms: Sequence[str]) -> Optional[float]:
    if not terms:
        return None
    blob = (cand.get("description") or "") + " " + (cand.get("image_name") or "")
    hit = sum(1 for t in terms if t in blob)
    return _ratio(hit, min(3, len(terms)))


def _match_spot(cand: dict, spots: Sequence[str]) -> float:
    c = cand.get("spot_name") or ""
    if c in spots:
        return 1.0
    if any(s and (s in c or c in s) for s in spots):
        return 0.5
    return 0.0


# ---------------------------------------------------------------
# 特征
# ---------------------------------------------------------------
def build_features(cand: dict, intent: dict, *,
                   clip_sim: Optional[float] = None,
                   clip_norm: Optional[float] = None,
                   knowledge_records: Optional[Sequence[Tuple[str, str]]] = None) -> Dict[str, Optional[float]]:
    f: Dict[str, Optional[float]] = {
        "spot": None, "area": None, "scene": None, "time": None, "tag": None,
        "desc": None, "clip": None, "knowledge": None,
        "source": SOURCE_RELIABILITY.get(cand.get("source_type") or "", 0.3),
    }
    spots = intent.get("spots") or []
    if spots:
        f["spot"] = _match_spot(cand, spots)

    areas = intent.get("areas") or []
    if areas:
        ca = cand.get("area") or ""
        f["area"] = 1.0 if any(a and (a == ca or a in ca or ca in a) for a in areas) else 0.0

    scenes = intent.get("scene_types") or []
    if scenes:
        f["scene"] = 1.0 if (cand.get("scene_type") in scenes) else 0.0

    tod = intent.get("time_of_day")
    if tod:
        ctod = cand.get("time_of_day") or ""
        # 时段必须严格一致：不能把「未确认」的白天照片当成夜景图的一张
        # （例如「钟楼晚上好看吗」曾把白天钟楼和冰箱贴文创图配给夜景问题）。
        f["time"] = 1.0 if ctod == tod else 0.0

    terms = _terms(intent)
    f["tag"] = _tag_score(cand, terms)
    f["desc"] = _desc_score(cand, terms)

    if clip_norm is not None:
        f["clip"] = float(clip_norm)
    if knowledge_records:
        kset = {(a, b) for a, b in knowledge_records}
        f["knowledge"] = 1.0 if any(
            (k.get("record_type"), k.get("record_id")) in kset
            for k in (cand.get("knowledge_refs") or [])) else 0.0
    return f


# ---------------------------------------------------------------
# 重排序
# ---------------------------------------------------------------
def rerank_images(
    candidates: Sequence[dict],
    intent: dict,
    *,
    clip_sims: Optional[Dict[str, float]] = None,
    knowledge_records: Optional[Sequence[Tuple[str, str]]] = None,
    eligible_only: bool = True,
    require_file: bool = True,
    project_root: Optional[str | Path] = None,
    top_k: Optional[int] = None,
) -> List[dict]:
    """返回已按综合分排序的结果（每项带 score / breakdown）。"""
    qtype = intent.get("query_type") or "overall"
    if qtype == "none":
        return []
    weights = dict(WEIGHT_PRESETS.get(qtype, WEIGHT_PRESETS["overall"]))
    root = Path(project_root).resolve() if project_root else Path(__file__).resolve().parents[1]

    # 1) 先把绝对不能展示的剔掉（审核闸门）
    pool = []
    for c in candidates:
        if eligible_only:
            if c.get("review_status") != "审核通过" or c.get("allow_use") != "是":
                continue
        if require_file:
            fp = c.get("file_path") or ""
            if not fp or not (root / fp).is_file():
                continue
        pool.append(c)

    if not pool:
        return []

    # 2) CLIP 相似度归一化（min-max 到 0~1；只有一张候选时给 1）
    sims = clip_sims or {}
    raw_vals = [float(sims.get(c["image_id"], 0.0)) for c in pool]
    lo, hi = min(raw_vals), max(raw_vals) if raw_vals else (0.0, 0.0)
    def norm(v: float) -> float:
        if hi - lo < 1e-6:
            return 0.5 if hi > 0 else None  # 没有有效 CLIP → 不给分
        return max(0.0, min(1.0, (v - lo) / (hi - lo)))

    out = []
    for c, raw in zip(pool, raw_vals):
        cn = norm(raw)
        feats = build_features(c, intent, clip_sim=raw if sims else None,
                               clip_norm=cn, knowledge_records=knowledge_records)

        # 权重归一：只加"有特征值"的维度
        num = den = 0.0
        for k, w in weights.items():
            v = feats.get(k)
            if v is None or w <= 0:
                continue
            num += w * float(v)
            den += w
        base = (num / den) if den else 0.0

        # 硬条件惩罚
        pen = 1.0
        if feats.get("spot") == 0.0:
            pen *= 0.25
        elif feats.get("spot") == 0.5:
            pen *= 0.80
        if feats.get("scene") == 0.0:
            pen *= 0.60
        if feats.get("time") == 0.0:
            pen *= 0.80
        score = base * pen

        item = dict(c)                    # 保留原字段（image_id/name/file_path/tags/...）
        item["score"] = round(score, 4)
        item["base_score"] = round(base, 4)
        item["penalty"] = round(pen, 3)
        item["clip_similarity"] = (round(float(raw), 4) if sims else None)
        item["score_breakdown"] = {k: (None if v is None else round(float(v), 3))
                                   for k, v in feats.items()}
        item["weights"] = weights
        item["query_type"] = qtype
        item["review_ok"] = (c.get("review_status") == "审核通过" and c.get("allow_use") == "是")
        out.append(item)

    out.sort(key=lambda x: (-x["score"], -(x.get("clip_similarity") or 0), x["image_id"]))
    if top_k is not None:
        out = out[:top_k]
    return out


def explain(item: dict) -> str:
    """把一条结果翻译成一句可读的理由（给前端/日志用）。"""
    bd = item.get("score_breakdown") or {}
    parts = []
    for k, label in [("spot", "景点"), ("area", "区域"), ("scene", "场景"),
                     ("time", "时段"), ("tag", "标签"), ("desc", "描述"),
                     ("clip", "CLIP"), ("knowledge", "知识关联")]:
        v = bd.get(k)
        if v:
            parts.append(f"{label}{v:.2f}")
    return (f"得分 {item.get('score')}（" + "，".join(parts) + "）") if parts else ""


if __name__ == "__main__":
    from src.image_database import get_connection
    from src.image_recall import load_all_images
    from src.image_intent import analyze_image_intent

    c = get_connection()
    it = analyze_image_intent("兵马俑里面是什么样子的？", c)
    print(it["query_type"], it["spots"], it["scene_types"])
    # 用伪造的 clip 分数演示：故意给 IMG000003 最高
    sims = {"IMG000003": 0.30, "IMG000001": 0.22, "IMG000004": 0.20,
            "IMG000002": 0.0, "IMG000005": 0.0}
    res = rerank_images(load_all_images(c), it, clip_sims=sims, eligible_only=False)
    for x in res:
        print(x["image_id"], x["score"], x["clip_similarity"], explain(x))
