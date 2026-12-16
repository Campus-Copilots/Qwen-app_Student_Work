# -*- coding: utf-8 -*-
"""意图感知的向量+关键词 RRF 混合检索与条件重排序。"""
import re
from typing import Any, Dict, List, Optional

from src.vector_retriever import search_faq_vector
from src.retriever import search_knowledge

BUSINESS_TYPES = {"旅游问答", "旅游地点", "地点关联", "消费信息", "交通信息"}

# 若 top_k 全是无图记录，是否从候选池补一条带图问答（可关）
ENSURE_IMAGE = True


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return "；".join(clean_text(x) for x in value if clean_text(x))
    if isinstance(value, dict):
        return str(value)
    return str(value).strip()


def first_value(item: Dict[str, Any], *keys: str, default: str = "") -> str:
    for key in keys:
        value = clean_text(item.get(key))
        if value and value.lower() not in {"nan", "none", "null", "—", "-"}:
            return value
    return default


def normalize_text(value: Any) -> str:
    text = clean_text(value).lower()
    return re.sub(r"[\s，。！？、；：,.!?;:'\"（）()【】\[\]《》〈〉·\-—_]", "", text)


def contains_any(text: str, keywords: List[str]) -> bool:
    return any(k in text for k in keywords)


def infer_record_type(item: Dict[str, Any]) -> str:
    explicit = first_value(item, "record_type", "数据类型", "类型", "类别")
    if explicit in BUSINESS_TYPES:
        return explicit
    if any(k in item for k in ("消费记录ID", "消费项目名称", "参考价格", "最低价格")):
        return "消费信息"
    if any(k in item for k in ("交通记录ID", "出发地点名称", "目的地点名称", "具体路线")):
        return "交通信息"
    if any(k in item for k in ("地点A_ID", "地点B_ID", "地点A名称", "地点B名称", "关联类型")):
        return "地点关联"
    if any(k in item for k in ("地点名称", "具体地址", "主要特色", "主要体验")):
        return "旅游地点"
    if any(k in item for k in ("问题", "答案（基于真实帖子的总结）", "别名（用户可能的问法）")):
        return "旅游问答"
    return "未知类型"


def normalize_item(item: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    raw = {**meta, **item}
    record_type = infer_record_type(raw)
    rid = first_value(raw, "record_id", "id", "序号", "消费记录ID", "交通记录ID", "地点ID", "ID")
    question = first_value(raw, "question", "问题", "标准问题", "标题", "地点名称", "地点A名称", "地点A", "消费项目名称", "消费项目", "出发地点名称", "出发地点", "街区名称", "名称", default="未知标题")
    aliases = first_value(raw, "aliases", "别名（用户可能的问法）", "别名")
    answer = first_value(raw, "answer", "答案（基于真实帖子的总结）", "答案", "地点介绍", "主要特色", "关联原因", "消费项目描述", "项目描述", "推荐理由", "具体路线", "信息摘要", "内容")
    if not answer:
        fields = {
            "交通信息": ("出发地点名称", "出发地点", "目的地点名称", "目的地点", "交通方式", "具体路线", "预计交通时间", "预计交通费用", "注意事项"),
            "消费信息": ("消费项目名称", "消费项目", "消费项目描述", "项目描述", "参考价格", "最低价格", "最高价格", "计价单位", "价格性质", "优惠条件", "关联地点名称"),
            "地点关联": ("地点A名称", "地点A", "地点B名称", "地点B", "关联类型", "关联原因", "距离", "推荐交通方式", "预计交通时间", "推荐游览顺序"),
            "旅游地点": ("地点介绍", "主要特色", "主要体验", "所属区域", "具体地址", "门票信息", "推荐游玩时长"),
        }.get(record_type, ())
        answer = "；".join(first_value(raw, f) for f in fields if first_value(raw, f))
    document = first_value(raw, "document", "text")
    answer = answer or document
    return {
        **raw, "id": rid, "record_id": rid, "record_type": record_type,
        "question": question, "answer": answer, "aliases": aliases,
        "document": document, "category": first_value(raw, "category", "一级分类", "二级分类", "消费类别", "交通方式", "关联类型", default=record_type),
        "source": first_value(raw, "source", "真实来源（平台｜帖子标题）", "真实来源", "信息来源", "来源平台", "来源", default="未知来源"),
        "original_link": first_value(raw, "original_link", "原文链接", "来源链接"),
        "image_url": first_value(raw, "image_url", "配图链接", "图片链接"),
        "image_alt": first_value(raw, "image_alt", "图片说明", "图片描述"),
        "excerpt": first_value(raw, "excerpt", "原文摘录（佐证）", "原文摘录"),
        "verify": first_value(raw, "verify", "核实程度", "核验状态"),
        "metadata": meta.copy(), "raw_data": raw.copy(),
        "retrieval_sources": item.get("retrieval_sources", []),
        "distance": item.get("distance"), "similarity": item.get("similarity"),
    }


def detect_query_intent(query: str) -> str:
    q = normalize_text(query)
    if contains_any(q, ["怎么去", "怎么走", "如何去", "如何走", "从哪里到", "路线", "乘车", "换乘", "坐几号线", "公交路线", "地铁路线"]):
        return "具体路线"
    if contains_any(q, ["有哪些交通方式", "交通方式有哪些", "交通工具", "公交地铁", "西安交通", "交通出行", "出行方式", "公共交通", "交通便利"]):
        return "交通概览"
    if contains_any(q, ["多少钱", "价格", "费用", "消费", "预算", "花费", "门票", "票价", "学生票", "优惠", "收费"]):
        return "消费价格"
    if contains_any(q, ["附近有什么", "周边有什么", "附近的景点", "周边景点", "附近还有", "顺路", "一起玩", "组合游览", "相邻景点"]):
        return "地点关联"
    if contains_any(q, ["怎么安排", "行程安排", "几天怎么玩", "一日游", "两日游", "三日游", "游玩顺序", "旅游攻略"]):
        return "行程规划"
    if contains_any(q, ["有哪些景点", "值得去的景点", "推荐景点", "有什么好玩的", "适合玩的地方", "值得游玩的地方", "景点推荐", "有哪些地方可以玩"]):
        return "景点推荐"
    return "综合查询"


def get_type_weight(intent: str, record_type: str) -> float:
    table = {
        "具体路线": {"交通信息": 1.40, "旅游问答": 1.15, "地点关联": 1.00, "旅游地点": .85, "消费信息": .65},
        "交通概览": {"交通信息": 1.25, "旅游问答": 1.15, "旅游地点": .85, "地点关联": .80, "消费信息": .65},
        "消费价格": {"消费信息": 1.35, "旅游问答": 1.15, "旅游地点": .85, "交通信息": .75, "地点关联": .65},
        "地点关联": {"地点关联": 1.40, "旅游地点": 1.10, "旅游问答": .95, "交通信息": .85, "消费信息": .65},
        "行程规划": {"旅游问答": 1.25, "旅游地点": 1.20, "地点关联": 1.10, "交通信息": 1.00, "消费信息": .85},
        "景点推荐": {"旅游地点": 1.35, "旅游问答": 1.15, "地点关联": 1.00, "交通信息": .75, "消费信息": .65},
        "综合查询": {"旅游问答": 1.10, "旅游地点": 1.05, "地点关联": 1.00, "交通信息": 1.00, "消费信息": 1.00},
    }
    return table.get(intent, {}).get(record_type, .85)


def _chinese_num(value: str) -> int:
    mapping = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    return int(value) if value.isdigit() else mapping.get(value, 0)


def extract_query_conditions(query: str) -> Dict[str, Any]:
    q = normalize_text(query)
    conditions = {"start": "", "end": "", "days": 0, "price_type": "", "positive_attraction": False, "negative_attraction": False, "broad_transport": False}
    # 先匹配“从A到B”，再匹配“A到B”，避免把“从”混入起点。
    patterns = [r"从(.+?)到(.+?)(?:怎么走|怎么去|如何走|如何去|路线|$)", r"(.+?)到(.+?)(?:怎么走|怎么去|如何走|如何去|路线|$)"]
    for pattern in patterns:
        m = re.search(pattern, q)
        if m:
            conditions["start"], conditions["end"] = m.group(1), m.group(2)
            break
    m = re.search(r"([一二三四五六七八九十两\d]+)[天日]", q)
    if m:
        conditions["days"] = _chinese_num(m.group(1))
    # 学生票必须先判断，避免被普通门票关键词抢先命中。
    if contains_any(q, ["学生票", "学生优惠"]):
        conditions["price_type"] = "学生票"
    elif contains_any(q, ["门票", "票价", "景区票", "成人票"]):
        conditions["price_type"] = "门票"
    elif contains_any(q, ["住宿", "酒店", "民宿"]):
        conditions["price_type"] = "住宿"
    elif contains_any(q, ["打车", "出租车", "网约车"]):
        conditions["price_type"] = "交通费用"
    elif contains_any(q, ["吃饭", "餐饮", "美食", "吃什么"]):
        conditions["price_type"] = "餐饮"
    negative = ["不值得去", "不推荐", "避雷", "不建议去", "千万别去", "踩坑"]
    positive = ["值得去", "推荐", "好玩的", "值得游玩", "必去"]
    conditions["negative_attraction"] = contains_any(q, negative)
    conditions["positive_attraction"] = (not conditions["negative_attraction"]) and contains_any(q, positive)
    conditions["broad_transport"] = detect_query_intent(query) == "交通概览"
    return conditions


def _item_text(item: Dict[str, Any]) -> str:
    raw = item.get("raw_data", {})
    vals = [item.get("question", ""), item.get("answer", ""), item.get("aliases", ""), item.get("category", "")]
    if isinstance(raw, dict):
        vals.extend(str(v) for v in raw.values() if isinstance(v, (str, int, float)))
    return normalize_text(" ".join(map(clean_text, vals)))


def _route_ends(item: Dict[str, Any]):
    raw = item.get("raw_data", {})
    if not isinstance(raw, dict):
        raw = {}
    return (
        normalize_text(first_value(raw, "出发地点名称", "出发地点", "上车地点或起点站")),
        normalize_text(first_value(raw, "目的地点名称", "目的地点", "下车地点或终点站")),
    )


def get_match_adjustment(query: str, item: Dict[str, Any], intent: str, conditions: Dict[str, Any]) -> float:
    adj = 1.0
    typ = item.get("record_type", "未知类型")
    text = _item_text(item)
    question = normalize_text(item.get("question", ""))
    answer = normalize_text(item.get("answer", ""))

    if intent == "具体路线":
        start, end = conditions["start"], conditions["end"]
        if start and end:
            a, b = _route_ends(item)
            if a and b and start in a and end in b:
                adj *= 1.65
            elif a and b and start in b and end in a:
                adj *= .80
            elif start in text and end in text:
                adj *= 1.15
            elif start in text or end in text:
                adj *= .70
            else:
                adj *= .55
        if typ == "交通信息":
            adj *= 1.10

    if intent == "景点推荐":
        negative_words = ["不值得去", "不推荐", "避雷", "不建议去", "千万别去", "踩坑"]
        item_negative = contains_any(question + answer, negative_words)
        if conditions["negative_attraction"]:
            adj *= 1.35 if item_negative else .85
        elif conditions["positive_attraction"]:
            adj *= .45 if item_negative else (1.20 if typ == "旅游地点" else 1.0)

    if intent == "消费价格":
        price_type = conditions["price_type"]
        if price_type == "学生票":
            adj *= 1.50 if "学生票" in text else (.65 if "成人票" in text else 1.0)
        elif price_type == "门票":
            if contains_any(text, ["门票", "成人票", "学生票", "景区票", "票价"]):
                adj *= 1.35
            elif contains_any(text, ["电瓶车", "讲解", "导游", "停车", "餐饮", "住宿"]):
                adj *= .55
        elif price_type == "住宿":
            adj *= 1.35 if contains_any(text, ["酒店", "住宿", "民宿"]) else 1.0
        elif price_type == "交通费用":
            adj *= 1.35 if contains_any(text, ["打车", "出租车", "网约车", "交通费用"]) else 1.0
        elif price_type == "餐饮":
            adj *= 1.35 if contains_any(text, ["餐饮", "美食", "吃饭", "小吃"]) else 1.0
        if typ == "消费信息":
            adj *= 1.10

    if intent == "行程规划" and conditions["days"]:
        m = re.search(r"([一二三四五六七八九十两\d]+)天", text)
        item_days = _chinese_num(m.group(1)) if m else 0
        if item_days == conditions["days"]:
            adj *= 1.40
        elif item_days:
            adj *= .65
        if contains_any(question, ["多少钱", "预算", "花费", "人均", "费用"]) and not contains_any(question, ["怎么玩", "怎么安排", "行程", "路线"]):
            adj *= .65

    if intent == "交通概览":
        if typ == "交通信息":
            # 交通记录若内容偏单条线路，降低其对概览问题的干扰。
            adj *= .75
        if typ == "旅游问答":
            if contains_any(question + answer, ["交通方式", "公交", "地铁", "出租车", "交通出行", "公共交通"]):
                adj *= 1.25
            if contains_any(question, ["多少钱", "预算", "花费", "人均"]):
                adj *= .45

    if intent == "地点关联":
        if typ == "地点关联":
            adj *= 1.25
        elif typ in {"旅游地点", "旅游问答"}:
            adj *= .85

    return max(.30, min(adj, 2.0))


def _id_key(item: Dict[str, Any]) -> Optional[str]:
    rid = clean_text(item.get("record_id") or item.get("id"))
    if not rid:
        return None
    return f"{item.get('record_type', '未知类型')}::{rid}"


def _title_key(item: Dict[str, Any]) -> Optional[str]:
    title = normalize_text(item.get("question"))
    return f"{item.get('record_type', '未知类型')}::{title}" if title else None


def hybrid_search(user_query: str, top_k: int = 5, recall_k: int = 10) -> List[Dict[str, Any]]:
    if not str(user_query or "").strip():
        return []
    try:
        top_k, recall_k = max(1, int(top_k)), max(1, int(recall_k))
        recall_k = max(top_k, recall_k)
    except (TypeError, ValueError):
        top_k, recall_k = 5, 10

    print("\\n========== 混合检索开始 ==========")
    print(f"[Hybrid] 用户问题：{user_query}")
    try:
        vector_results = search_faq_vector(user_query, top_k=recall_k, recall_k=recall_k) or []
    except Exception as exc:
        print(f"[Hybrid] 向量检索失败：{exc}")
        vector_results = []
    try:
        keyword_results = search_knowledge(user_query, top_k=recall_k) or []
    except Exception as exc:
        print(f"[Hybrid] 关键词检索失败：{exc}")
        keyword_results = []
    print(f"[Hybrid] 向量召回 {len(vector_results)} 条；关键词召回 {len(keyword_results)} 条")

    rrf_k = 60
    merged: Dict[str, Dict[str, Any]] = {}
    title_index: Dict[str, str] = {}

    for source_name, results in (("vector", vector_results), ("keyword", keyword_results)):
        for rank, raw in enumerate(results, start=1):
            item = normalize_item(raw)
            if not item:
                continue
            # 来源信息会被推断成“未知类型”，这里统一挡掉（06表是核验记录，不是旅游答案）
            if item.get("record_type") not in BUSINESS_TYPES:
                continue
            ikey, tkey = _id_key(item), _title_key(item)
            key = ikey if ikey in merged else (title_index.get(tkey) if tkey else None)
            key = key or ikey or tkey
            if not key:
                continue
            if key not in merged:
                merged[key] = item.copy()
                merged[key]["rrf_score"] = 0.0
                merged[key]["retrieval_sources"] = []
            target = merged[key]
            target["rrf_score"] += 1.0 / (rrf_k + rank)
            if source_name not in target["retrieval_sources"]:
                target["retrieval_sources"].append(source_name)
            if tkey:
                title_index[tkey] = key
            # 以非空字段补齐，但不覆盖已有值。
            for field, value in item.items():
                if field not in target or target[field] in ("", None, [], {}):
                    target[field] = value
            for dict_field in ("metadata", "raw_data"):
                if isinstance(target.get(dict_field), dict) and isinstance(item.get(dict_field), dict):
                    for k, v in item[dict_field].items():
                        if target[dict_field].get(k) in ("", None, [], {}):
                            target[dict_field][k] = v

    intent = detect_query_intent(user_query)
    conditions = extract_query_conditions(user_query)
    print(f"[Hybrid] 意图={intent}；条件={conditions}；融合候选={len(merged)}")

    for item in merged.values():
        typ = item.get("record_type", "未知类型")
        tw = get_type_weight(intent, typ)
        ma = get_match_adjustment(user_query, item, intent, conditions)
        item["query_intent"] = intent
        item["query_conditions"] = conditions
        item["type_weight"] = tw
        item["match_adjustment"] = ma
        item["final_score"] = item["rrf_score"] * tw * ma

    final = sorted(merged.values(), key=lambda x: x.get("final_score", 0), reverse=True)[:top_k]

    # 配图保底：新版重排会把“消费/交通/地点”顶上来，而这些表没有配图字段，
    # top_k 可能一条图都没有。从候选池补一条带图问答（分数不低于末位的一半才补）。
    if ENSURE_IMAGE and final and not any(item.get("image_url") for item in final):
        pool = sorted(merged.values(), key=lambda x: x.get("final_score", 0), reverse=True)
        last_score = final[-1].get("final_score", 0)
        pick = next((x for x in pool
                     if x.get("image_url") and x not in final
                     and x.get("final_score", 0) >= last_score * 0.5), None)
        if pick is not None:
            final[-1] = pick
            print(f"[Hybrid] 配图保底：补入带图问答 {pick.get('record_id')}")

    for i, item in enumerate(final, 1):
        print(f"[Hybrid] Top{i} {item.get('record_type')} {item.get('record_id')} "
              f"RRF={item.get('rrf_score', 0):.5f} 类型权重={item.get('type_weight', 1):.2f} "
              f"条件权重={item.get('match_adjustment', 1):.2f} 最终={item.get('final_score', 0):.5f}")
    print("========== 混合检索结束 ==========\\n")
    return final


if __name__ == "__main__":
    tests = [
        "钟楼到兵马俑怎么走？",
        "西安有哪些值得去的景点？",
        "兵马俑门票多少钱？",
        "兵马俑附近还有什么景点？",
        "西安两天怎么玩比较合理？",
        "西安有哪些交通方式？",
    ]
    for q in tests:
        print("\\n测试问题：", q)
        for n, item in enumerate(hybrid_search(q, top_k=5, recall_k=10), 1):
            print(n, item.get("record_type"), item.get("record_id"), item.get("question"))
