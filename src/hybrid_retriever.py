# -*- coding: utf-8 -*-
"""
六类旅游数据混合检索模块
向量检索 + 关键词检索 + RRF 排名融合。

兼容调用：
    from src.hybrid_retriever import hybrid_search
    hybrid_search(query, top_k=5, recall_k=10)

设计说明：
1. 兼容新版结构化向量结果和旧版向量结果。
2. 兼容关键词检索返回的原始中文 JSON 字段。
3. 优先按 record_type + record_id 去重；当一路缺少 ID 时，
   再用“类型 + 标准问题/名称”进行跨检索源匹配。
4. 保留 metadata 和 raw_data，避免六类数据字段丢失。
5. RRF 只融合排名，不直接比较不同检索器的分数。
"""

import os
import re
import sys
from typing import Any, Dict, List, Optional

# 保证直接运行 python src/hybrid_retriever.py 时也能导入 src 包
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.vector_retriever import search_faq_vector
from src.retriever import search_knowledge


BUSINESS_TYPES = {
    "旅游问答",
    "旅游地点",
    "地点关联",
    "消费信息",
    "交通信息",
}


# =========================================================
# 1. 通用字段处理
# =========================================================

def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return "；".join(
            text for text in (clean_text(x) for x in value) if text
        )
    if isinstance(value, dict):
        return str(value)
    return str(value).strip()


def first_value(item: Dict[str, Any], *keys: str, default: str = "") -> str:
    for key in keys:
        value = item.get(key)
        text = clean_text(value)
        if text:
            return text
    return default


def normalize_text(value: Any) -> str:
    text = clean_text(value).lower()
    text = re.sub(r"\s+", "", text)
    text = re.sub(
        r"[，。！？、；：,.!?;:'\"（）()【】\[\]《》〈〉·\-—_]",
        "",
        text,
    )
    return text


# =========================================================
# 2. 识别六类记录
# =========================================================

def infer_record_type(item: Dict[str, Any]) -> str:
    explicit = first_value(item, "record_type", "数据类型", "类型", "类别")
    if explicit in BUSINESS_TYPES:
        return explicit

    # 按各表独有字段识别，避免“类型/类别”含义混淆
    if any(k in item for k in (
        "消费记录ID", "消费项目名称", "参考价格", "最低价格"
    )):
        return "消费信息"

    if any(k in item for k in (
        "交通记录ID", "出发地点名称", "目的地点名称", "具体路线"
    )):
        return "交通信息"

    if any(k in item for k in (
        "地点A_ID", "地点B_ID", "关联类型", "关联强度"
    )):
        return "地点关联"

    if any(k in item for k in (
        "地点名称", "具体地址", "主要特色", "主要体验"
    )):
        return "旅游地点"

    if any(k in item for k in (
        "问题", "答案（基于真实帖子的总结）", "别名（用户可能的问法）"
    )):
        return "旅游问答"

    # 旧版向量检索只返回 question / answer，没有 record_type
    if first_value(item, "question", "标准问题") and (
        first_value(item, "answer", "document")
    ):
        return "旅游问答"

    return "未知类型"


def normalize_item(item: Any) -> Optional[Dict[str, Any]]:
    """将不同检索器的返回值统一为标准结构。"""
    if not isinstance(item, dict):
        return None

    nested_meta = item.get("metadata")
    metadata = nested_meta.copy() if isinstance(nested_meta, dict) else {}

    # 以顶层字段优先，metadata 补充缺失字段
    raw = metadata.copy()
    raw.update(item)

    record_type = infer_record_type(raw)

    record_id = first_value(
        raw,
        "record_id", "id", "raw_id",
        "序号", "消费记录ID", "交通记录ID", "来源记录ID", "ID",
    )

    # 六类数据分别选取有意义的标题
    question = first_value(
        raw,
        "question", "问题", "标准问题", "标题",
        "地点名称", "地点A名称", "消费项目名称",
        "出发地点名称", "街区名称", "名称",
    )

    aliases = first_value(
        raw, "aliases", "别名（用户可能的问法）", "别名"
    )

    # 各类数据分别组织答案摘要
    answer = first_value(
        raw,
        "answer",
        "答案（基于真实帖子的总结）",
        "答案",
        "地点介绍",
        "主要特色",
        "关联原因",
        "消费项目描述",
        "推荐理由",
        "具体路线",
        "信息摘要",
        "内容",
    )

    if record_type == "交通信息":
        parts = [
            first_value(raw, "出发地点名称"),
            first_value(raw, "目的地点名称"),
            first_value(raw, "交通方式"),
            first_value(raw, "具体路线"),
            first_value(raw, "预计交通时间"),
            first_value(raw, "预计交通费用"),
            first_value(raw, "注意事项"),
        ]
        answer = answer or "；".join(x for x in parts if x)

    elif record_type == "消费信息":
        parts = [
            first_value(raw, "消费项目名称"),
            first_value(raw, "消费项目描述"),
            first_value(raw, "参考价格"),
            first_value(raw, "最低价格"),
            first_value(raw, "最高价格"),
            first_value(raw, "计价单位"),
            first_value(raw, "价格性质"),
            first_value(raw, "优惠条件"),
        ]
        answer = answer or "；".join(x for x in parts if x)

    elif record_type == "地点关联":
        parts = [
            first_value(raw, "地点A名称"),
            first_value(raw, "地点B名称"),
            first_value(raw, "关联类型"),
            first_value(raw, "关联原因"),
            first_value(raw, "距离"),
            first_value(raw, "推荐交通方式"),
            first_value(raw, "预计交通时间"),
            first_value(raw, "推荐游览顺序"),
        ]
        answer = answer or "；".join(x for x in parts if x)

    elif record_type == "旅游地点":
        parts = [
            first_value(raw, "地点介绍"),
            first_value(raw, "主要特色"),
            first_value(raw, "主要体验"),
            first_value(raw, "所属区域"),
            first_value(raw, "具体地址"),
            first_value(raw, "门票信息"),
            first_value(raw, "推荐游玩时长"),
        ]
        answer = answer or "；".join(x for x in parts if x)

    document = first_value(raw, "document", "text")
    if not answer:
        answer = document

    if not question:
        question = document.split("\n", 1)[0] if document else ""

    # 对旧版向量结果，question/answer 已足以构成问答记录
    if record_type == "未知类型" and question and answer:
        record_type = "旅游问答"

    category = first_value(
        raw,
        "category",
        "一级分类",
        "二级分类",
        "消费类别",
        "交通方式",
        "关联类型",
        "类型",
        "类别",
        default=record_type,
    )

    source = first_value(
        raw,
        "source",
        "真实来源（平台｜帖子标题）",
        "真实来源",
        "信息来源",
        "来源平台",
        "来源",
        default="未知来源",
    )

    return {
        "id": record_id,
        "record_id": record_id,
        "record_type": record_type,
        "question": question,
        "answer": answer,
        "category": category or record_type,
        "aliases": aliases,
        "document": document,
        "source": source,
        "original_link": first_value(raw, "original_link", "原文链接", "来源链接"),
        "image_url": first_value(raw, "image_url", "配图链接", "图片链接"),
        "image_alt": first_value(raw, "image_alt", "图片说明", "图片描述"),
        "excerpt": first_value(raw, "excerpt", "原文摘录（佐证）", "原文摘录"),
        "verify": first_value(raw, "verify", "核实程度", "核验状态"),
        "distance": raw.get("distance"),
        "similarity": raw.get("similarity"),
        "metadata": metadata or raw.copy(),
        "raw_data": raw.copy(),
        "retrieval_sources": [],
    }


# =========================================================
# 3. 去重：ID 优先，标题作为跨检索器兜底
# =========================================================

def make_id_key(item: Dict[str, Any]) -> Optional[str]:
    record_id = clean_text(item.get("record_id") or item.get("id"))
    if not record_id:
        return None
    record_type = clean_text(item.get("record_type")) or "未知类型"
    return f"id::{record_type}::{record_id}"


def make_title_key(item: Dict[str, Any]) -> Optional[str]:
    title = normalize_text(item.get("question"))
    if not title:
        return None
    record_type = clean_text(item.get("record_type")) or "未知类型"
    return f"title::{record_type}::{title}"


# =========================================================
# 4. RRF 混合检索
# =========================================================

def hybrid_search(
    user_query: str,
    top_k: int = 5,
    recall_k: int = 10,
) -> List[Dict[str, Any]]:
    if not user_query or not str(user_query).strip():
        return []

    try:
        top_k = max(1, int(top_k))
        recall_k = max(top_k, int(recall_k))
    except (TypeError, ValueError):
        top_k, recall_k = 5, 10

    print("\n========== 混合检索开始 ==========")
    print(f"[Hybrid] 用户问题：{user_query}")

    # A. 向量检索
    try:
        vector_results = search_faq_vector(user_query, top_k=recall_k) or []
    except Exception as exc:
        vector_results = []
        print(f"[Hybrid] 向量检索失败：{exc}")
    print(f"[Hybrid] 向量检索召回：{len(vector_results)} 条")

    # B. 关键词检索
    try:
        keyword_results = search_knowledge(
            user_query, top_k=recall_k
        ) or []
    except Exception as exc:
        keyword_results = []
        print(f"[Hybrid] 关键词检索失败：{exc}")
    print(f"[Hybrid] 关键词检索召回：{len(keyword_results)} 条")

    # C. 融合。question_index 用来解决“旧向量结果无 ID、
    #    关键词结果有 ID”时无法按 ID 对上的问题。
    rrf_k = 60
    merged: Dict[str, Dict[str, Any]] = {}
    question_index: Dict[str, str] = {}

    def add_results(results: List[Any], source_name: str) -> None:
        for rank, raw_item in enumerate(results, start=1):
            item = normalize_item(raw_item)
            if not item:
                continue

            id_key = make_id_key(item)
            title_key = make_title_key(item)

            # 先按 ID 找；找不到时，再按类型+标准问题/名称找
            key = id_key if id_key and id_key in merged else None
            if key is None and title_key:
                key = question_index.get(title_key)

            # 如果都没有匹配，优先建立 ID key；没有 ID 才建立标题 key
            if key is None:
                key = id_key or title_key
            if key is None:
                # 无 ID、无标题的记录无法可靠去重
                continue

            if key not in merged:
                merged[key] = item.copy()
                merged[key]["retrieval_sources"] = []
                merged[key]["rrf_score"] = 0.0

            target = merged[key]
            target["rrf_score"] += 1.0 / (rrf_k + rank)

            if source_name not in target["retrieval_sources"]:
                target["retrieval_sources"].append(source_name)

            # 建立标题索引，让后续另一检索器的同题记录合并进来
            if title_key:
                question_index[title_key] = key

            # 补充缺失信息，不覆盖已有的非空字段
            for field in (
                "record_id", "id", "record_type", "question", "answer",
                "category", "aliases", "document", "source",
                "original_link", "image_url", "image_alt", "excerpt",
                "verify", "distance", "similarity",
            ):
                if not target.get(field) and item.get(field):
                    target[field] = item[field]

            # 合并原始字段，保留两路检索各自提供的信息
            target_meta = target.get("metadata")
            item_meta = item.get("metadata")
            if isinstance(target_meta, dict) and isinstance(item_meta, dict):
                for meta_key, meta_value in item_meta.items():
                    if meta_key not in target_meta or target_meta[meta_key] in ("", None):
                        target_meta[meta_key] = meta_value

            target_raw = target.get("raw_data")
            item_raw = item.get("raw_data")
            if isinstance(target_raw, dict) and isinstance(item_raw, dict):
                for raw_key, raw_value in item_raw.items():
                    if raw_key not in target_raw or target_raw[raw_key] in ("", None):
                        target_raw[raw_key] = raw_value

    add_results(vector_results, "vector")
    add_results(keyword_results, "keyword")

    final_results = sorted(
        merged.values(),
        key=lambda x: x.get("rrf_score", 0.0),
        reverse=True,
    )[:top_k]

    print(f"[Hybrid] 合并去重后：{len(merged)} 条")
    print(f"[Hybrid] 最终返回：{len(final_results)} 条")

    for index, item in enumerate(final_results, 1):
        print(
            f"[Hybrid] Top{index}：{item.get('question', '')} | "
            f"类型：{item.get('record_type', '未知类型')} | "
            f"ID：{item.get('record_id', '') or '无'} | "
            f"来源：{item.get('retrieval_sources', [])} | "
            f"RRF：{item.get('rrf_score', 0):.5f}"
        )

    print("========== 混合检索结束 ==========\n")
    return final_results


# =========================================================
# 5. 独立测试
# =========================================================

if __name__ == "__main__":
    test_questions = [
        "西安两天旅游怎么安排比较省钱？",
        "兵马俑学生票怎么买？",
        "西安有哪些适合晚上逛的地方？",
        "西安去兵马俑玩一趟大概要多少钱？",
        "从钟楼到大雁塔怎么走，大概需要多久？",
    ]

    for question in test_questions:
        print("\n\n测试问题：", question)
        results = hybrid_search(question, top_k=5, recall_k=10)

        for index, item in enumerate(results, 1):
            print(f"\n第 {index} 条")
            print("类型：", item.get("record_type"))
            print("记录 ID：", item.get("record_id"))
            print("问题/名称：", item.get("question"))
            print("答案：", item.get("answer"))
            print("类别：", item.get("category"))
            print("来源：", item.get("source"))
            print("检索方式：", item.get("retrieval_sources"))
            print("RRF：", item.get("rrf_score"))

