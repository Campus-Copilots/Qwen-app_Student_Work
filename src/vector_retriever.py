# -*- coding: utf-8 -*-
"""Chroma 向量检索。兼容 hybrid_retriever.py 的 search_faq_vector(query, top_k=..., recall_k=...) 调用。"""
import os
import re
from typing import Any, Dict, List

import chromadb
import dashscope
from dotenv import load_dotenv

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT_DIR, ".env"))
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

CHROMA_DIR = os.getenv("CHROMA_DIR", os.path.join(ROOT_DIR, "chroma_db"))
COLLECTION_NAME = os.getenv("CHROMA_COLLECTION", "campus_explore")
# 六类业务数据：来源信息（06表）不参与旅游问答召回
BUSINESS_TYPES = ["旅游问答", "旅游地点", "地点关联", "消费信息", "交通信息"]
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-v4")


def _first(*values: Any) -> Any:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str):
            value = value.strip()
            if value and value.lower() not in {"nan", "none", "null", "—", "-"}:
                return value
        elif value != "":
            return value
    return ""


def _parse_document(doc: str) -> Dict[str, str]:
    parsed = {}
    for line in (doc or "").splitlines():
        if "：" in line:
            k, v = line.split("：", 1)
            if k.strip():
                parsed[k.strip()] = v.strip()
    return parsed


def _aliases(value: Any) -> List[str]:
    if isinstance(value, list):
        values = value
    else:
        values = re.split(r"[；;、\n]", str(value or ""))
    return [x.strip() for x in values if x and x.strip()]


def search_faq_vector(user_query: str, top_k: int = 3, recall_k: int = None) -> List[Dict[str, Any]]:
    """返回 recall_k 条候选；未传 recall_k 时按 top_k 返回。"""
    if not str(user_query or "").strip():
        return []
    try:
        wanted = max(1, int(recall_k if recall_k is not None else top_k))
    except (TypeError, ValueError):
        wanted = 3

    try:
        client = chromadb.PersistentClient(path=os.path.abspath(CHROMA_DIR))
        collection = client.get_collection(name=COLLECTION_NAME)
        total = collection.count()
        if total <= 0:
            print("[Vector] Chroma 集合为空。")
            return []
    except Exception as exc:
        print(f"[Vector] 连接 Chroma 失败（路径={CHROMA_DIR}, 集合={COLLECTION_NAME}）：{exc}")
        return []

    if not os.getenv("DASHSCOPE_API_KEY"):
        print("[Vector] 未找到 DASHSCOPE_API_KEY，请检查项目根目录 .env。")
        return []

    try:
        response = dashscope.TextEmbedding.call(
            model=EMBEDDING_MODEL,
            input=[str(user_query)],
            text_type="query",
        )
        if getattr(response, "status_code", None) != 200:
            print(f"[Vector] Embedding API 返回异常：{getattr(response, 'message', response)}")
            return []
        vector = response.output["embeddings"][0]["embedding"]
    except Exception as exc:
        print(f"[Vector] 问题向量化失败：{exc}")
        return []

    # 只在五类业务数据中召回，来源信息/未知类型不进候选
    try:
        result = collection.query(
            query_embeddings=[vector],
            n_results=min(wanted, total),
            where={"record_type": {"$in": BUSINESS_TYPES}},
            include=["documents", "metadatas", "distances"],
        )
    except Exception as exc:
        print(f"[Vector] 条件查询失败，回退无过滤查询：{exc}")
        try:
            result = collection.query(
                query_embeddings=[vector],
                n_results=min(wanted, total),
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc2:
            print(f"[Vector] Chroma 查询失败：{exc2}")
            return []

    ids = (result.get("ids") or [[]])[0]
    docs = (result.get("documents") or [[]])[0]
    metas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]

    formatted = []
    for i, doc in enumerate(docs):
        doc = doc or ""
        meta = metas[i] if i < len(metas) and isinstance(metas[i], dict) else {}
        parsed = _parse_document(doc)
        chroma_id = ids[i] if i < len(ids) else ""
        record_id = _first(meta.get("record_id"), meta.get("序号"), parsed.get("序号"), chroma_id)
        record_type = _first(meta.get("record_type"), meta.get("数据类型"), parsed.get("数据类型"), "旅游问答")
        if record_type not in BUSINESS_TYPES:
            continue
        question = _first(meta.get("question"), meta.get("问题"), parsed.get("问题"), meta.get("地点名称"), parsed.get("地点名称"), "未知标题")
        answer = _first(meta.get("answer"), meta.get("答案"), parsed.get("答案"), parsed.get("地点介绍"), parsed.get("主要特色"), parsed.get("关联原因"), parsed.get("具体路线"), doc)
        distance = distances[i] if i < len(distances) else None

        formatted.append({
            "id": chroma_id,
            "record_id": str(record_id),
            "record_type": record_type,
            "question": question,
            "answer": answer,
            "aliases": _aliases(_first(meta.get("aliases"), meta.get("别名"), parsed.get("别名"))),
            "document": doc,
            "metadata": meta.copy(),
            "raw_data": {**parsed, **meta},
            "distance": distance,
            "source": _first(meta.get("source"), meta.get("真实来源（平台｜帖子标题）"), meta.get("真实来源"), parsed.get("真实来源"), "未知来源"),
            "original_link": _first(meta.get("original_link"), meta.get("原文链接"), parsed.get("原文链接")),
            "image_url": _first(meta.get("image_url"), meta.get("配图链接"), meta.get("图片链接"), parsed.get("配图链接")),
            "image_alt": _first(meta.get("image_alt"), meta.get("图片说明"), parsed.get("图片说明")),
            "excerpt": _first(meta.get("excerpt"), meta.get("原文摘录（佐证）"), parsed.get("原文摘录")),
            "verify": _first(meta.get("verify"), meta.get("核实程度"), parsed.get("核实程度")),
            "retrieval_sources": ["vector"],
        })
    return formatted


if __name__ == "__main__":
    for q in ["去西安玩两天大概要花多少钱？", "西安有哪些值得去的景点？", "兵马俑怎么去？"]:
        print("\\n问题：", q)
        for row in search_faq_vector(q, top_k=5, recall_k=10):
            print(row["record_id"], row["question"])
