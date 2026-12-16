# -*- coding: utf-8 -*-
"""
六类旅游数据混合检索模块

核心机制：
1. 向量语义检索
2. 关键词检索
3. RRF 排名融合
4. 查询意图识别
5. 数据类型动态加权
6. 查询条件精细化匹配

精细化排序：
- 起点、终点匹配
- 景点推荐正负向识别
- 消费类型匹配
- 行程天数匹配
- 交通概览与具体路线区分

兼容调用：
    from src.hybrid_retriever import hybrid_search
    hybrid_search(query, top_k=5, recall_k=10)
"""

import os
import re
import sys
from typing import Any, Dict, List, Optional


# =========================================================
# 0. 项目路径
# =========================================================

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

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
    """统一清理字段内容。"""

    if value is None:
        return ""

    if isinstance(value, (list, tuple, set)):
        return "；".join(
            text
            for text in (clean_text(x) for x in value)
            if text
        )

    if isinstance(value, dict):
        return str(value)

    return str(value).strip()


def first_value(
    item: Dict[str, Any],
    *keys: str,
    default: str = ""
) -> str:
    """按照优先级读取多个可能的字段名称。"""

    for key in keys:
        value = item.get(key)
        text = clean_text(value)

        if text:
            return text

    return default


def normalize_text(value: Any) -> str:
    """文本标准化，方便比较和匹配。"""

    text = clean_text(value).lower()

    text = re.sub(r"\s+", "", text)

    text = re.sub(
        r"[，。！？、；：,.!?;:'\"（）()【】\[\]《》〈〉·\-—_]",
        "",
        text,
    )

    return text


def contains_any(text: str, keywords: List[str]) -> bool:
    return any(keyword in text for keyword in keywords)


# =========================================================
# 2. 识别记录类型
# =========================================================

def infer_record_type(item: Dict[str, Any]) -> str:

    explicit = first_value(
        item,
        "record_type",
        "数据类型",
        "类型",
        "类别",
    )

    if explicit in BUSINESS_TYPES:
        return explicit

    if any(k in item for k in (
        "消费记录ID",
        "消费项目名称",
        "消费项目",
        "参考价格",
        "最低价格",
    )):
        return "消费信息"

    if any(k in item for k in (
        "交通记录ID",
        "出发地点名称",
        "出发地点",
        "目的地点名称",
        "目的地点",
        "具体路线",
    )):
        return "交通信息"

    if any(k in item for k in (
        "地点A_ID",
        "地点B_ID",
        "地点A",
        "地点B",
        "关联类型",
        "关联强度",
    )):
        return "地点关联"

    if any(k in item for k in (
        "地点名称",
        "具体地址",
        "主要特色",
        "主要体验",
    )):
        return "旅游地点"

    if any(k in item for k in (
        "问题",
        "答案（基于真实帖子的总结）",
        "别名（用户可能的问法）",
    )):
        return "旅游问答"

    if first_value(item, "question", "标准问题") and (
        first_value(item, "answer", "document")
    ):
        return "旅游问答"

    return "未知类型"


# =========================================================
# 3. 统一不同检索器的返回格式
# =========================================================

def normalize_item(item: Any) -> Optional[Dict[str, Any]]:

    if not isinstance(item, dict):
        return None

    nested_meta = item.get("metadata")

    metadata = (
        nested_meta.copy()
        if isinstance(nested_meta, dict)
        else {}
    )

    raw = metadata.copy()
    raw.update(item)

    record_type = infer_record_type(raw)

    record_id = first_value(
        raw,
        "record_id",
        "id",
        "raw_id",
        "序号",
        "消费记录ID",
        "交通记录ID",
        "来源记录ID",
        "ID",
    )

    # 统一标题字段
    question = first_value(
        raw,
        "question",
        "问题",
        "标准问题",
        "标题",
        "地点名称",
        "地点A名称",
        "地点A",
        "消费项目名称",
        "消费项目",
        "出发地点名称",
        "出发地点",
        "街区名称",
        "名称",
    )

    aliases = first_value(
        raw,
        "aliases",
        "别名（用户可能的问法）",
        "别名",
    )

    answer = first_value(
        raw,
        "answer",
        "答案（基于真实帖子的总结）",
        "答案",
        "地点介绍",
        "主要特色",
        "关联原因",
        "消费项目描述",
        "项目描述",
        "推荐理由",
        "具体路线",
        "信息摘要",
        "内容",
    )

    # -------------------------
    # 交通信息
    # -------------------------

    if record_type == "交通信息":

        parts = [
            first_value(raw, "出发地点名称", "出发地点"),
            first_value(raw, "目的地点名称", "目的地点"),
            first_value(raw, "交通方式"),
            first_value(raw, "具体路线"),
            first_value(raw, "预计交通时间"),
            first_value(raw, "预计交通费用"),
            first_value(raw, "注意事项"),
        ]

        answer = answer or "；".join(
            x for x in parts if x
        )

    # -------------------------
    # 消费信息
    # -------------------------

    elif record_type == "消费信息":

        parts = [
            first_value(raw, "消费项目名称", "消费项目"),
            first_value(raw, "消费项目描述", "项目描述"),
            first_value(raw, "参考价格"),
            first_value(raw, "最低价格"),
            first_value(raw, "最高价格"),
            first_value(raw, "计价单位"),
            first_value(raw, "价格性质"),
            first_value(raw, "优惠条件"),
            first_value(raw, "关联地点名称", "关联地点"),
        ]

        answer = answer or "；".join(
            x for x in parts if x
        )

    # -------------------------
    # 地点关联
    # -------------------------

    elif record_type == "地点关联":

        parts = [
            first_value(raw, "地点A名称", "地点A"),
            first_value(raw, "地点B名称", "地点B"),
            first_value(raw, "关联类型"),
            first_value(raw, "关联原因"),
            first_value(raw, "距离"),
            first_value(raw, "推荐交通方式"),
            first_value(raw, "预计交通时间"),
            first_value(raw, "推荐游览顺序"),
        ]

        answer = answer or "；".join(
            x for x in parts if x
        )

    # -------------------------
    # 旅游地点
    # -------------------------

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

        answer = answer or "；".join(
            x for x in parts if x
        )

    document = first_value(raw, "document", "text")

    if not answer:
        answer = document

    if not question:
        question = document.split("\n", 1)[0] if document else ""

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
        "original_link": first_value(
            raw,
            "original_link",
            "原文链接",
            "来源链接",
        ),
        "image_url": first_value(
            raw,
            "image_url",
            "配图链接",
            "图片链接",
        ),
        "image_alt": first_value(
            raw,
            "image_alt",
            "图片说明",
            "图片描述",
        ),
        "excerpt": first_value(
            raw,
            "excerpt",
            "原文摘录（佐证）",
            "原文摘录",
        ),
        "verify": first_value(
            raw,
            "verify",
            "核实程度",
            "核验状态",
        ),
        "distance": raw.get("distance"),
        "similarity": raw.get("similarity"),
        "metadata": metadata or raw.copy(),
        "raw_data": raw.copy(),
        "retrieval_sources": [],
    }


# =========================================================
# 4. 查询意图识别
# =========================================================

def detect_query_intent(query: str) -> str:

    q = normalize_text(query)

    route_keywords = [
        "怎么去",
        "怎么走",
        "如何去",
        "如何走",
        "从哪里到",
        "到哪里",
        "路线",
        "乘车",
        "坐几号线",
        "换乘",
        "交通时间",
        "多长时间到",
        "公交路线",
        "地铁路线",
    ]

    transport_keywords = [
        "有哪些交通方式",
        "交通方式有哪些",
        "交通工具",
        "公交地铁",
        "西安交通",
        "交通出行",
        "出行方式",
        "公共交通",
        "交通便利",
    ]

    price_keywords = [
        "多少钱",
        "价格",
        "费用",
        "消费",
        "预算",
        "花费",
        "门票",
        "票价",
        "学生票",
        "优惠",
        "收费",
    ]

    relation_keywords = [
        "附近有什么",
        "周边有什么",
        "附近的景点",
        "周边景点",
        "附近还有",
        "顺路",
        "一起玩",
        "组合游览",
        "相邻景点",
    ]

    itinerary_keywords = [
        "怎么安排",
        "行程安排",
        "旅游路线",
        "几天怎么玩",
        "两天怎么玩",
        "三天怎么玩",
        "一日游",
        "两日游",
        "三日游",
        "游玩顺序",
        "旅游攻略",
    ]

    attraction_keywords = [
        "有哪些景点",
        "值得去的景点",
        "推荐景点",
        "有什么好玩的",
        "适合玩的地方",
        "值得游玩的地方",
        "景点推荐",
        "有哪些地方可以玩",
    ]

    # 优先级
    if contains_any(q, route_keywords):
        return "具体路线"

    if contains_any(q, transport_keywords):
        return "交通概览"

    if contains_any(q, price_keywords):
        return "消费价格"

    if contains_any(q, relation_keywords):
        return "地点关联"

    if contains_any(q, itinerary_keywords):
        return "行程规划"

    if contains_any(q, attraction_keywords):
        return "景点推荐"

    return "综合查询"


# =========================================================
# 5. 数据类型动态权重
# =========================================================

def get_type_weight(
    intent: str,
    record_type: str
) -> float:

    weights = {

        "交通概览": {
            "旅游问答": 1.30,
            "交通信息": 1.15,
            "旅游地点": 0.90,
            "地点关联": 0.85,
            "消费信息": 0.80,
        },

        "具体路线": {
            "交通信息": 1.35,
            "旅游问答": 1.15,
            "地点关联": 1.05,
            "旅游地点": 0.90,
            "消费信息": 0.75,
        },

        "消费价格": {
            "消费信息": 1.35,
            "旅游问答": 1.15,
            "旅游地点": 1.00,
            "交通信息": 0.85,
            "地点关联": 0.75,
        },

        "地点关联": {
            "地点关联": 1.40,
            "旅游地点": 1.15,
            "旅游问答": 1.00,
            "交通信息": 0.90,
            "消费信息": 0.75,
        },

        "行程规划": {
            "旅游问答": 1.25,
            "旅游地点": 1.20,
            "地点关联": 1.10,
            "交通信息": 1.00,
            "消费信息": 0.90,
        },

        "景点推荐": {
            "旅游地点": 1.35,
            "旅游问答": 1.20,
            "地点关联": 1.00,
            "交通信息": 0.80,
            "消费信息": 0.75,
        },

        "综合查询": {
            "旅游问答": 1.10,
            "旅游地点": 1.05,
            "地点关联": 1.00,
            "交通信息": 1.00,
            "消费信息": 1.00,
        },
    }

    return weights.get(intent, {}).get(record_type, 0.90)


# =========================================================
# 6. 查询条件识别
# =========================================================

def extract_query_conditions(query: str) -> Dict[str, Any]:

    q = normalize_text(query)

    conditions = {
        "start": "",
        "end": "",
        "days": 0,
        "price_type": "",
        "positive_attraction": False,
        "negative_attraction": False,
        "broad_transport": False,
    }

    # -------------------------
    # 起点、终点
    # -------------------------

    route_patterns = [
        r"(.+?)到(.+?)(?:怎么走|怎么去|如何走|如何去|路线)",
        r"从(.+?)到(.+?)(?:怎么走|怎么去|如何走|如何去|路线)",
    ]

    for pattern in route_patterns:

        match = re.search(pattern, q)

        if match:
            conditions["start"] = match.group(1).strip()
            conditions["end"] = match.group(2).strip()
            break

    # -------------------------
    # 游玩天数
    # -------------------------

    day_patterns = [
        (r"([一二三四五六七八九十\d]+)天", 1),
        (r"([一二三四五六七八九十\d]+)日", 1),
    ]

    chinese_numbers = {
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
    }

    for pattern, _ in day_patterns:

        match = re.search(pattern, q)

        if match:

            value = match.group(1)

            if value.isdigit():
                conditions["days"] = int(value)

            elif value in chinese_numbers:
                conditions["days"] = chinese_numbers[value]

            break

    # -------------------------
    # 消费细分
    # -------------------------

    if contains_any(q, ["门票", "票价", "景区票"]):
        conditions["price_type"] = "门票"

    elif contains_any(q, ["学生票", "学生优惠"]):
        conditions["price_type"] = "学生票"

    elif contains_any(q, ["住宿", "酒店", "民宿"]):
        conditions["price_type"] = "住宿"

    elif contains_any(q, ["打车", "出租车", "网约车"]):
        conditions["price_type"] = "交通费用"

    elif contains_any(q, ["吃饭", "餐饮", "美食", "吃什么"]):
        conditions["price_type"] = "餐饮"

    # -------------------------
    # 景点正负向
    # -------------------------

    positive_words = [
        "值得去",
        "推荐",
        "好玩的",
        "值得游玩",
        "必去",
    ]

    negative_words = [
        "不值得去",
        "不推荐",
        "避雷",
        "坑",
        "不建议去",
    ]

    conditions["positive_attraction"] = contains_any(
        q, positive_words
    )

    conditions["negative_attraction"] = contains_any(
        q, negative_words
    )

    # -------------------------
    # 交通概览
    # -------------------------

    conditions["broad_transport"] = (
        "交通概览" in query
        or contains_any(
            q,
            [
                "有哪些交通方式",
                "交通方式有哪些",
                "出行方式",
                "交通工具",
                "西安交通",
                "交通出行",
            ],
        )
    )

    return conditions


# =========================================================
# 7. 文本匹配辅助函数
# =========================================================

def get_item_text(item: Dict[str, Any]) -> str:

    raw = item.get("raw_data", {})

    metadata = item.get("metadata", {})

    parts = [
        item.get("question", ""),
        item.get("answer", ""),
        item.get("aliases", ""),
        item.get("category", ""),
        item.get("document", ""),
    ]

    if isinstance(raw, dict):
        parts.extend(
            clean_text(value)
            for value in raw.values()
            if not isinstance(value, dict)
        )

    if isinstance(metadata, dict):
        parts.extend(
            clean_text(value)
            for value in metadata.values()
        )

    return normalize_text(" ".join(parts))


def get_route_endpoints(
    item: Dict[str, Any]
) -> tuple:

    raw = item.get("raw_data", {})

    if not isinstance(raw, dict):
        raw = {}

    start = first_value(
        raw,
        "出发地点名称",
        "出发地点",
        "上车地点或起点站",
    )

    end = first_value(
        raw,
        "目的地点名称",
        "目的地点",
        "下车地点或终点站",
    )

    return normalize_text(start), normalize_text(end)


# =========================================================
# 8. 精细化排序
# =========================================================

def get_match_adjustment(
    query: str,
    item: Dict[str, Any],
    intent: str,
    conditions: Dict[str, Any],
) -> float:
    """
    根据查询中的具体条件调整排序。

    返回乘数：
    大于 1：提高排名
    小于 1：降低排名
    """

    adjustment = 1.0

    record_type = item.get("record_type", "未知类型")

    item_text = get_item_text(item)

    question = normalize_text(item.get("question", ""))

    answer = normalize_text(item.get("answer", ""))

    # =====================================================
    # A. 具体路线：起点和终点匹配
    # =====================================================

    if intent == "具体路线":

        start = conditions.get("start", "")
        end = conditions.get("end", "")

        if start and end:

            item_start, item_end = get_route_endpoints(item)

            # 起点、终点都匹配
            if (
                start in item_start
                and end in item_end
            ):
                adjustment *= 1.65

            # 反向路线
            elif (
                start in item_end
                and end in item_start
            ):
                adjustment *= 0.85

            # 只匹配其中一个地点
            elif (
                start in item_text
                or end in item_text
            ):
                adjustment *= 0.75

            # 两个地点均未出现
            else:
                adjustment *= 0.60

        # 具体路线查询，优先交通信息
        if record_type == "交通信息":
            adjustment *= 1.10

    # =====================================================
    # B. 景点推荐：区分正向和负向
    # =====================================================

    if intent == "景点推荐":

        negative_words = [
            "不值得去",
            "不推荐",
            "避雷",
            "不建议去",
            "千万别去",
            "踩坑",
        ]

        is_negative = contains_any(
            question + answer,
            negative_words,
        )

        if conditions.get("positive_attraction"):

            if is_negative:
                adjustment *= 0.45

            elif record_type == "旅游地点":
                adjustment *= 1.20

        if conditions.get("negative_attraction"):

            if is_negative:
                adjustment *= 1.35

    # =====================================================
    # C. 消费价格：细分消费项目
    # =====================================================

    if intent == "消费价格":

        price_type = conditions.get("price_type", "")

        if price_type:

            if price_type == "门票":

                ticket_words = [
                    "门票",
                    "成人票",
                    "学生票",
                    "景区票",
                    "票价",
                ]

                service_words = [
                    "电瓶车",
                    "讲解",
                    "导游",
                    "停车",
                    "餐饮",
                    "住宿",
                ]

                if contains_any(item_text, ticket_words):
                    adjustment *= 1.45

                elif contains_any(item_text, service_words):
                    adjustment *= 0.55

            elif price_type == "学生票":

                if "学生票" in item_text:
                    adjustment *= 1.50

                elif "成人票" in item_text:
                    adjustment *= 0.70

            elif price_type == "住宿":

                if contains_any(item_text, ["酒店", "住宿", "民宿"]):
                    adjustment *= 1.40

            elif price_type == "交通费用":

                if contains_any(item_text, ["打车", "出租车", "网约车"]):
                    adjustment *= 1.40

            elif price_type == "餐饮":

                if contains_any(item_text, ["餐饮", "美食", "吃饭"]):
                    adjustment *= 1.40

        # 消费信息优先，但问答可能包含直接答案
        if record_type == "消费信息":
            adjustment *= 1.10

    # =====================================================
    # D. 行程规划：游玩天数匹配
    # =====================================================

    if intent == "行程规划":

        days = conditions.get("days", 0)

        if days:

            # 从标题和内容中识别天数
            day_match = re.search(
                r"([一二三四五六七八九十\d]+)天",
                item_text,
            )

            item_days = 0

            if day_match:

                value = day_match.group(1)

                number_map = {
                    "一": 1,
                    "二": 2,
                    "两": 2,
                    "三": 3,
                    "四": 4,
                    "五": 5,
                    "六": 6,
                    "七": 7,
                    "八": 8,
                    "九": 9,
                    "十": 10,
                }

                if value.isdigit():
                    item_days = int(value)

                else:
                    item_days = number_map.get(value, 0)

            if item_days == days:
                adjustment *= 1.45

            elif item_days and item_days != days:
                adjustment *= 0.60

        # 预算问题不能直接等同于行程安排
        budget_words = [
            "多少钱",
            "预算",
            "花费",
            "人均",
            "费用",
        ]

        if contains_any(question, budget_words):

            if not contains_any(
                question,
                ["怎么玩", "怎么安排", "行程", "路线"],
            ):
                adjustment *= 0.65

    # =====================================================
    # E. 交通概览：降低具体路线的干扰
    # =====================================================

    if intent == "交通概览":

        if record_type == "交通信息":

            adjustment *= 0.65

        elif record_type == "旅游问答":

            # 综合介绍交通方式的问答优先
            overview_words = [
                "交通方式",
                "公交",
                "地铁",
                "出租车",
                "交通出行",
                "公共交通",
            ]

            if contains_any(question + answer, overview_words):
                adjustment *= 1.25

            # 预算问题不应排在交通概览前面
            if contains_any(
                question,
                ["多少钱", "预算", "花费", "人均"],
            ):
                adjustment *= 0.45

    # =====================================================
    # F. 地点关联：地点关联记录优先
    # =====================================================

    if intent == "地点关联":

        if record_type == "地点关联":
            adjustment *= 1.20

        elif record_type == "旅游地点":
            adjustment *= 0.85

        elif record_type == "旅游问答":
            adjustment *= 0.85

    # =====================================================
    # G. 综合查询不额外调整
    # =====================================================

    return max(0.30, min(adjustment, 2.0))


# =========================================================
# 9. 去重
# =========================================================

def make_id_key(
    item: Dict[str, Any]
) -> Optional[str]:

    record_id = clean_text(
        item.get("record_id") or item.get("id")
    )

    if not record_id:
        return None

    record_type = clean_text(
        item.get("record_type")
    ) or "未知类型"

    return f"id::{record_type}::{record_id}"


def make_title_key(
    item: Dict[str, Any]
) -> Optional[str]:

    title = normalize_text(
        item.get("question")
    )

    if not title:
        return None

    record_type = clean_text(
        item.get("record_type")
    ) or "未知类型"

    return f"title::{record_type}::{title}"


# =========================================================
# 10. RRF 混合检索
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

        top_k = 5
        recall_k = 10

    print("\n========== 混合检索开始 ==========")

    print(f"[Hybrid] 用户问题：{user_query}")

    # =====================================================
    # A. 向量检索
    # =====================================================

    try:

        vector_results = search_faq_vector(
            user_query,
            top_k=recall_k,
        ) or []

    except Exception as exc:

        vector_results = []

        print(f"[Hybrid] 向量检索失败：{exc}")

    print(
        f"[Hybrid] 向量检索召回：{len(vector_results)} 条"
    )

    # =====================================================
    # B. 关键词检索
    # =====================================================

    try:

        keyword_results = search_knowledge(
            user_query,
            top_k=recall_k,
        ) or []

    except Exception as exc:

        keyword_results = []

        print(f"[Hybrid] 关键词检索失败：{exc}")

    print(
        f"[Hybrid] 关键词检索召回：{len(keyword_results)} 条"
    )

    # =====================================================
    # C. RRF 融合
    # =====================================================

    rrf_k = 60

    merged: Dict[str, Dict[str, Any]] = {}

    question_index: Dict[str, str] = {}

    def add_results(
        results: List[Any],
        source_name: str,
    ) -> None:

        for rank, raw_item in enumerate(
            results,
            start=1,
        ):

            item = normalize_item(raw_item)

            if not item:
                continue

            id_key = make_id_key(item)

            title_key = make_title_key(item)

            key = (
                id_key
                if id_key and id_key in merged
                else None
            )

            if key is None and title_key:
                key = question_index.get(title_key)

            if key is None:
                key = id_key or title_key

            if key is None:
                continue

            if key not in merged:

                merged[key] = item.copy()

                merged[key]["retrieval_sources"] = []

                merged[key]["rrf_score"] = 0.0

            target = merged[key]

            # RRF 排名融合
            target["rrf_score"] += (
                1.0 / (rrf_k + rank)
            )

            if source_name not in target["retrieval_sources"]:

                target["retrieval_sources"].append(
                    source_name
                )

            if title_key:

                question_index[title_key] = key

            # 补充缺失字段
            for field in (
                "record_id",
                "id",
                "record_type",
                "question",
                "answer",
                "category",
                "aliases",
                "document",
                "source",
                "original_link",
                "image_url",
                "image_alt",
                "excerpt",
                "verify",
                "distance",
                "similarity",
            ):

                if not target.get(field) and item.get(field):

                    target[field] = item[field]

            # 合并 metadata
            target_meta = target.get("metadata")

            item_meta = item.get("metadata")

            if (
                isinstance(target_meta, dict)
                and isinstance(item_meta, dict)
            ):

                for meta_key, meta_value in item_meta.items():

                    if (
                        meta_key not in target_meta
                        or target_meta[meta_key] in ("", None)
                    ):

                        target_meta[meta_key] = meta_value

            # 合并 raw_data
            target_raw = target.get("raw_data")

            item_raw = item.get("raw_data")

            if (
                isinstance(target_raw, dict)
                and isinstance(item_raw, dict)
            ):

                for raw_key, raw_value in item_raw.items():

                    if (
                        raw_key not in target_raw
                        or target_raw[raw_key] in ("", None)
                    ):

                        target_raw[raw_key] = raw_value

    add_results(vector_results, "vector")

    add_results(keyword_results, "keyword")

    print(
        f"[Hybrid] 合并去重后：{len(merged)} 条"
    )

    # =====================================================
    # D. 查询意图识别（只执行一次）
    # =====================================================

    query_intent = detect_query_intent(
        user_query
    )

    print(
        f"[Hybrid] 识别查询意图：{query_intent}"
    )

    # 提取具体查询条件
    conditions = extract_query_conditions(
        user_query
    )

    print(
        f"[Hybrid] 查询条件：{conditions}"
    )

    # =====================================================
    # E. 数据类型加权 + 精细化匹配
    # =====================================================

    for item in merged.values():

        record_type = item.get(
            "record_type",
            "未知类型",
        )

        # 数据类型权重
        type_weight = get_type_weight(
            query_intent,
            record_type,
        )

        # 查询条件匹配权重
        match_adjustment = get_match_adjustment(
            user_query,
            item,
            query_intent,
            conditions,
        )

        item["type_weight"] = type_weight

        item["match_adjustment"] = match_adjustment

        # 最终得分
        item["final_score"] = (
            item.get("rrf_score", 0.0)
            * type_weight
            * match_adjustment
        )

    # =====================================================
    # F. 排序
    # =====================================================

    final_results = sorted(
        merged.values(),
        key=lambda x: x.get(
            "final_score",
            0.0,
        ),
        reverse=True,
    )[:top_k]

    print(
        f"[Hybrid] 最终返回：{len(final_results)} 条"
    )

    for index, item in enumerate(
        final_results,
        start=1,
    ):

        print(
            f"[Hybrid] Top{index} "
            f"| 类型：{item.get('record_type')} "
            f"| ID：{item.get('record_id')} "
            f"| RRF：{item.get('rrf_score', 0):.5f} "
            f"| 类型权重：{item.get('type_weight', 1.0):.2f} "
            f"| 条件权重：{item.get('match_adjustment', 1.0):.2f} "
            f"| 最终得分：{item.get('final_score', 0):.5f}"
        )

    print("========== 混合检索结束 ==========\n")

    return final_results


# =========================================================
# 11. 独立测试
# =========================================================

if __name__ == "__main__":

    test_questions = [

        "钟楼到兵马俑怎么走？",

        "西安有哪些值得去的景点？",

        "兵马俑门票多少钱？",

        "兵马俑附近还有什么景点？",

        "西安两天怎么玩比较合理？",

        "西安有哪些交通方式？",

    ]

    for question in test_questions:

        print("\n\n测试问题：", question)

        results = hybrid_search(
            question,
            top_k=5,
            recall_k=10,
        )

        for index, item in enumerate(
            results,
            start=1,
        ):

            print(f"\n第 {index} 条")

            print("类型：", item.get("record_type"))

            print("记录 ID：", item.get("record_id"))

            print("问题/名称：", item.get("question"))

            print("答案：", item.get("answer"))

            print("类别：", item.get("category"))

            print("来源：", item.get("source"))

            print(
                "检索方式：",
                item.get("retrieval_sources"),
            )

            print(
                "RRF：",
                item.get("rrf_score"),
            )

            print(
                "最终得分：",
                item.get("final_score"),
            )