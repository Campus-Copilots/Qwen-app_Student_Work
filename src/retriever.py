# -*- coding: utf-8 -*-
"""
FAQ 关键词检索（最终版）

兼容接口：
    search_knowledge(user_query, top_k=3, min_score=1)
    load_knowledge() / value_to_text() / clean_text()
    get_question_text() / get_searchable_text() / calculate_score()

特点：
  · 分字段加权（标题 3.0 / 别名 2.2 / 答案 0.45），避免长答案凭词多占优
  · 完整短语命中 +6，别名整体命中 +3，关键实体词 +2
  · 否定词（不推荐/避雷/不值得）保留参与匹配，不放进停用词
  · 兼容旧版所有辅助函数名，外部 import 不会断
"""
import json
import os
import re
from typing import Any, Dict, List, Tuple

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOWLEDGE_PATH = os.path.join(ROOT_DIR, "knowledge", "faq.json")

try:
    import jieba
except ImportError:  # 没装 jieba 时退回正则分词，不中断
    jieba = None

# 否定词不能进停用词表，否则“避雷/不推荐”会被当噪声丢掉
STOP_WORDS = set("""
我 的 了 啊 呀 是 在 有 怎么 如何 请问 想问 一下 今天 好 选 和 去 能 不 里 个
什么 哪些 哪个 一个 可以 有没有 请 帮 推荐 想 要 吗 呢 吧 比较 适合
""".split())

QUESTION_FIELDS = ("问题", "question", "标准问题", "标题", "景点名称", "景区名称",
                   "地点名称", "美食", "街区", "街区名称", "店铺名称", "推荐店铺", "名称")
ALIAS_FIELDS = ("别名（用户可能的问法）", "别名", "aliases")
ANSWER_FIELDS = ("答案（基于真实帖子的总结）", "答案", "answer", "内容", "信息摘要")

# 旧版字段清单，保留名字供外部引用
SEARCH_FIELDS = [
    "问题", "question", "标准问题", "标题", "地点名称", "名称",
    "别名（用户可能的问法）", "别名", "aliases",
    "答案（基于真实帖子的总结）", "答案", "answer", "地点介绍", "主要内容",
    "地点介绍", "主要特色", "主要体验", "门票信息", "预约要求", "具体地址",
    "真实来源（平台｜帖子标题）", "真实来源",
]

# 命中这些实体词直接加分（问法里出现概率高）
EXACT_TERMS = ("兵马俑", "钟楼", "鼓楼", "大雁塔", "华清宫", "陕历博", "城墙",
               "学生票", "门票", "地铁", "公交", "不值得", "不推荐", "避雷")


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple, set)):
        return " ".join(_text(x) for x in value if x is not None)
    if isinstance(value, dict):
        return " ".join(f"{k} {_text(v)}" for k, v in value.items() if v is not None)
    return str(value).strip()


def _is_blank(text: str) -> bool:
    return (not text) or text.strip().lower() in {"nan", "none", "null", "—", "-"}


def _first(item: Dict[str, Any], keys: Tuple[str, ...]) -> str:
    for key in keys:
        text = _text(item.get(key))
        if not _is_blank(text):
            return text
    return ""


def _tokens(text: str) -> List[str]:
    if not text:
        return []
    text = re.sub(r"[^\w\u4e00-\u9fff]+", " ", str(text).lower())
    if jieba is not None:
        words = jieba.lcut(text)
    else:
        words = re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9]+", text)
    return [w.strip() for w in words
            if w.strip() and w.strip() not in STOP_WORDS and len(w.strip()) > 1]


def _load(filepath: str = None) -> List[Dict[str, Any]]:
    path = filepath or KNOWLEDGE_PATH
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        print(f"[Keyword] 读取知识库失败：{exc}")
        return []
    if isinstance(data, dict):
        for key in ("data", "records", "items"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []


# ---------- 兼容旧版函数名 ----------
def load_knowledge(filepath: str = None) -> List[Dict[str, Any]]:
    return _load(filepath)


def value_to_text(value: Any) -> str:
    return _text(value)


def clean_text(text: str) -> List[str]:
    return _tokens(text)


def get_question_text(item: Dict[str, Any]) -> str:
    return _first(item, QUESTION_FIELDS)


def get_searchable_text(item: Dict[str, Any]) -> str:
    return " ".join(_text(item.get(f)) for f in SEARCH_FIELDS if _text(item.get(f)))


def _score(query: str, item: Dict[str, Any]) -> float:
    q_norm = re.sub(r"\s+", "", str(query).lower())
    q_tokens = set(_tokens(query))
    if not q_tokens:
        return 0.0

    question = _first(item, QUESTION_FIELDS)
    aliases = _first(item, ALIAS_FIELDS)
    answer = _first(item, ANSWER_FIELDS)
    source = _first(item, ("真实来源（平台｜帖子标题）", "真实来源", "source"))

    title_tokens = set(_tokens(question))
    alias_tokens = set(_tokens(aliases))
    answer_tokens = set(_tokens(answer))

    score = 0.0
    score += 3.0 * len(q_tokens & title_tokens)
    score += 2.2 * len(q_tokens & alias_tokens)
    score += 0.45 * len(q_tokens & answer_tokens)

    title_norm = re.sub(r"\s+", "", question.lower())
    if q_norm and title_norm and (q_norm in title_norm or title_norm in q_norm):
        score += 6.0

    for alias in re.split(r"[；;、\n]", aliases):
        a = re.sub(r"\s+", "", alias.lower())
        if len(a) >= 3 and (a in q_norm or q_norm in a):
            score += 3.0
            break

    for term in EXACT_TERMS:
        if term in query and term in (question + " " + aliases + " " + answer):
            score += 2.0

    if source and any(x in query for x in ("来源", "出处")):
        score += 0.2
    return score


def calculate_score(user_query: str, item: Dict[str, Any]) -> float:
    """旧版函数名，等价于 _score。"""
    return _score(user_query, item) if isinstance(item, dict) else 0.0


def search_knowledge(user_query: str, top_k: int = 3, min_score: float = 1) -> List[Dict[str, Any]]:
    if not str(user_query or "").strip():
        return []
    try:
        top_k = max(1, int(top_k))
    except (TypeError, ValueError):
        top_k = 3

    scored = []
    for item in _load():
        score = _score(str(user_query), item)
        if score < min_score:
            continue
        question = _first(item, QUESTION_FIELDS)
        answer = _first(item, ANSWER_FIELDS)
        record_id = _first(item, ("序号", "record_id", "id"))
        image_url = _first(item, ("配图链接", "图片链接", "image_url"))
        scored.append({
            **item,
            "id": record_id,
            "record_id": record_id,
            "record_type": "旅游问答",
            "question": question,
            "answer": answer,
            "aliases": _first(item, ALIAS_FIELDS),
            "source": _first(item, ("真实来源（平台｜帖子标题）", "真实来源", "source")),
            "original_link": _first(item, ("原文链接", "original_link")),
            "image_url": image_url,
            "image_alt": _first(item, ("图片说明", "image_alt")),
            "excerpt": _first(item, ("原文摘录（佐证）", "原文摘录", "excerpt")),
            "verify": _first(item, ("核实程度", "verify")),
            "keyword_score": score,
            "retrieval_sources": ["keyword"],
            "raw_data": item.copy(),
        })

    scored.sort(key=lambda x: x["keyword_score"], reverse=True)
    return scored[:top_k]


if __name__ == "__main__":
    for q in ["钟楼到兵马俑怎么走？", "西安有哪些值得去的景点？", "兵马俑门票多少钱？"]:
        print("\n问题：", q)
        for i, row in enumerate(search_knowledge(q, top_k=5), 1):
            print(i, row.get("record_id"), (row.get("question") or "")[:30],
                  "| img:", bool(row.get("image_url")))
