import json
import os
import re
import jieba


# =========================================================
# 1. 路径配置
# =========================================================

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

KNOWLEDGE_PATH = os.path.join(
    BASE_DIR,
    "App",
    "knowledge",
    "faq.json"
)


# =========================================================
# 2. 停用词
# =========================================================

STOP_WORDS = {
    "我", "的", "了", "啊", "呀", "是", "在", "有",
    "咋整", "怎么", "如何", "请问", "想问", "一下",
    "今天", "好", "选", "和", "去", "能", "不",
    "里", "个", "什么", "哪些", "哪个", "一个",
    "可以", "有没有", "请", "帮", "推荐", "一下",
    "想", "要", "吗", "呢", "吧", "比较", "适合"
}


# =========================================================
# 3. 可能包含核心问题或名称的字段
# =========================================================

QUESTION_FIELDS = [
    "问题",
    "question",
    "标准问题",
    "标题",
    "景点名称",
    "景区名称",
    "地点名称",
    "美食",
    "街区",
    "街区名称",
    "店铺名称",
    "推荐店铺",
    "名称"
]


# =========================================================
# 4. 需要参与关键词检索的字段
# =========================================================

SEARCH_FIELDS = [
    # 问题与名称
    "问题",
    "question",
    "标准问题",
    "标题",
    "景点名称",
    "景区名称",
    "地点名称",
    "美食",
    "街区",
    "街区名称",
    "店铺名称",
    "推荐店铺",
    "名称",

    # 别名
    "别名（用户可能的问法）",
    "别名",
    "aliases",

    # 内容
    "答案（基于真实帖子的总结）",
    "答案",
    "answer",
    "内容",
    "景点介绍",
    "介绍",
    "简介",
    "推荐理由",
    "类型与特点",

    # 分类与位置
    "类别",
    "类型",
    "分类",
    "区域",
    "区域/商圈",
    "行政区",
    "位置",
    "地址",

    # 实用信息
    "交通",
    "门票",
    "价格",
    "人均",
    "人均消费",
    "营业时间",
    "适合人群",
    "特色"
]


# =========================================================
# 5. 加载知识库
# =========================================================

def load_knowledge(filepath=None):
    """
    加载 JSON 知识库。

    默认读取：
    项目根目录/App/knowledge/faq.json

    兼容：
    1. JSON 列表
    2. 包含 data 或 records 的 JSON 字典
    """

    if filepath is None:
        filepath = KNOWLEDGE_PATH

    if not os.path.exists(filepath):

        print(f"[Keyword] 找不到知识库文件：{filepath}")

        return []

    try:

        with open(
            filepath,
            "r",
            encoding="utf-8"
        ) as f:

            data = json.load(f)

        if isinstance(data, list):

            knowledge_base = data

        elif isinstance(data, dict):

            knowledge_base = (
                data.get("data")
                or data.get("records")
                or data.get("items")
                or []
            )

        else:

            print("[Keyword] JSON 数据格式不正确")

            return []

        if not isinstance(knowledge_base, list):

            print("[Keyword] 知识库内容不是列表")

            return []

        knowledge_base = [
            item
            for item in knowledge_base
            if isinstance(item, dict)
        ]

        print(
            f"[Keyword] 知识库加载成功："
            f"{len(knowledge_base)} 条"
        )

        return knowledge_base

    except Exception as e:

        print(f"[Keyword] 知识库加载失败：{e}")

        return []


# =========================================================
# 6. 统一文本处理
# =========================================================

def value_to_text(value):
    """把不同类型的字段转换为可检索文本"""

    if value is None:
        return ""

    if isinstance(value, str):
        return value.strip()

    if isinstance(value, (int, float)):
        return str(value)

    if isinstance(value, list):

        return " ".join(
            value_to_text(x)
            for x in value
            if x is not None
        )

    if isinstance(value, dict):

        return " ".join(
            value_to_text(v)
            for v in value.values()
            if v is not None
        )

    return str(value)


def clean_text(text):
    """分词并去除停用词"""

    if not text:
        return []

    text = str(text).lower()

    text = re.sub(
        r"[^\w\s\u4e00-\u9fa5]",
        " ",
        text
    )

    words = jieba.cut(text)

    return [
        word.strip()
        for word in words
        if word.strip()
        and word.strip() not in STOP_WORDS
        and len(word.strip()) > 1
    ]


# =========================================================
# 7. 获取记录核心名称
# =========================================================

def get_question_text(item):
    """兼容不同类型记录的名称字段"""

    for field in QUESTION_FIELDS:

        value = item.get(field)

        text = value_to_text(value)

        if text:
            return text

    return ""


# =========================================================
# 8. 获取记录全部检索文本
# =========================================================

def get_searchable_text(item):
    """
    提取一条记录中参与关键词检索的字段。

    不再局限于问题和别名。
    """

    parts = []

    for field in SEARCH_FIELDS:

        value = item.get(field)

        text = value_to_text(value)

        if text:
            parts.append(text)

    return " ".join(parts)


# =========================================================
# 9. 关键词匹配评分
# =========================================================

def calculate_score(user_query, item):
    """
    关键词评分。

    评分考虑：
    1. 分词交集
    2. 核心名称命中
    3. 完整短语命中
    4. 别名命中
    """

    if not isinstance(item, dict):
        return 0

    query = str(user_query).strip()

    if not query:
        return 0

    question_text = get_question_text(item)

    searchable_text = get_searchable_text(item)

    if not searchable_text:
        return 0

    # 用户问题分词
    query_words = set(
        clean_text(query)
    )

    # 知识库记录分词
    target_words = set(
        clean_text(searchable_text)
    )

    # 基础分：关键词交集
    score = len(
        query_words.intersection(target_words)
    )

    # 核心名称命中加权
    normalized_query = re.sub(
        r"\s+",
        "",
        query.lower()
    )

    normalized_question = re.sub(
        r"\s+",
        "",
        question_text.lower()
    )

    if normalized_question:

        if normalized_question in normalized_query:

            score += 5

        elif normalized_query in normalized_question:

            score += 3

    # 别名命中
    aliases = (
        item.get("别名（用户可能的问法）")
        or item.get("别名")
        or item.get("aliases")
        or ""
    )

    aliases_text = value_to_text(aliases)

    if aliases_text:

        alias_words = set(
            clean_text(aliases_text)
        )

        alias_match = len(
            query_words.intersection(alias_words)
        )

        score += alias_match * 2

    return score


# =========================================================
# 10. 关键词检索
# =========================================================

def search_knowledge(
    user_query,
    top_k=3,
    min_score=1
):
    """
    关键词检索入口。

    参数：
    user_query：用户问题
    top_k：返回数量
    min_score：最低匹配分数
    """

    if not user_query or not str(user_query).strip():

        return []

    knowledge_base = load_knowledge()

    if not knowledge_base:

        print("[Keyword] 知识库为空，无法检索")

        return []

    results = []

    for item in knowledge_base:

        score = calculate_score(
            user_query,
            item
        )

        if score >= min_score:

            results.append({
                "score": score,
                "item": item
            })

    # 按匹配分数从高到低排序
    results.sort(
        key=lambda x: x["score"],
        reverse=True
    )

    final_results = [
        result["item"]
        for result in results[:top_k]
    ]

    print(
        f"[Keyword] 问题：{user_query} | "
        f"匹配数量：{len(results)} | "
        f"返回数量：{len(final_results)}"
    )

    return final_results


# =========================================================
# 11. 独立测试
# =========================================================

if __name__ == "__main__":

    test_questions = [
        "西安两天旅游怎么安排比较省钱？",
        "兵马俑学生票怎么买？",
        "西安有哪些适合晚上逛的地方？",
        "西安有什么便宜又好吃的美食？",
        "洒金桥有什么特色？",
        "大雁塔附近有什么景点？"
    ]

    for question in test_questions:

        print("\n" + "=" * 50)

        print("测试问题：", question)

        results = search_knowledge(
            question,
            top_k=5,
            min_score=1
        )

        for index, item in enumerate(results, 1):

            print(f"\nTop {index}")

            print(
                "名称：",
                get_question_text(item)
            )

            print(
                "类别：",
                item.get(
                    "类别",
                    item.get("类型", "未分类")
                )
            )

            print(
                "内容：",
                get_searchable_text(item)[:200]
            )