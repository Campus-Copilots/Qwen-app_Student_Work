import os
import re
import traceback
import dashscope
import chromadb
from dotenv import load_dotenv

# ==================================================
# 1. 基础配置
# ==================================================
load_dotenv()
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

# 🌟 核心修复 1：动态获取绝对路径，无论在哪个文件夹运行，都能准确找到根目录的数据库！
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(CURRENT_DIR)
CHROMA_DIR = os.path.join(ROOT_DIR, "chroma_db")

EMBEDDING_MODEL = "text-embedding-v4"
COLLECTION_NAME = "campus_explore"

BUSINESS_TYPES = [
    "旅游问答",
    "旅游地点",
    "地点关联",
    "消费信息",
    "交通信息",
]


# ==================================================
# 2. 通用字段处理函数
# ==================================================
def first_value(*values):
    for value in values:
        if value is None:
            continue
        if isinstance(value, str):
            value = value.strip()
            if value and value.lower() != "nan":
                return value
        elif value != "":
            return value
    return ""


def parse_document(doc_text):
    if not isinstance(doc_text, str):
        return {}
    parsed = {}
    for line in doc_text.splitlines():
        line = line.strip()
        if not line or "：" not in line:
            continue
        key, value = line.split("：", 1)
        key = key.strip()
        value = value.strip()
        if value:
            parsed[key] = value
    return parsed


def split_aliases(value):
    if isinstance(value, list):
        raw_aliases = value
    elif isinstance(value, str):
        raw_aliases = re.split(r"[；;、\n]", value)
    else:
        return []

    aliases = []
    excluded_prefixes = (
        "一级分类：", "二级分类：", "所属区域：", "具体地址：", "地点介绍：",
        "主要特色：", "主要体验：", "场景标签：", "适合人群：", "推荐游玩时长：",
        "推荐时段：", "消费水平：", "门票信息：", "预约要求：", "交通便利程度：",
        "是否适合学生党：", "是否适合周末短途游：", "备注：", "序号：",
    )

    for item in raw_aliases:
        item = str(item).strip()
        if not item: continue
        if any(item.startswith(prefix) for prefix in excluded_prefixes): continue
        if "：" in item: continue
        if item not in aliases: aliases.append(item)
    return aliases


# ==================================================
# 3. 向量检索主函数
# ==================================================
def search_faq_vector(user_query, top_k=3):
    if not user_query or not str(user_query).strip():
        return []

    print("\n[1/4] 正在连接本地向量数据库...")
    try:
        client = chromadb.PersistentClient(path=CHROMA_DIR)
        collection = client.get_collection(name=COLLECTION_NAME)
        total_count = collection.count()
        print(f"成功连接数据库，当前共有 {total_count} 条数据。")
    except Exception as e:
        print(f"连接数据库失败：{e}")
        return []

    if total_count == 0: return []

    print("\n[2/4] 正在将用户问题转换为向量...")
    try:
        response = dashscope.TextEmbedding.call(
            model=EMBEDDING_MODEL,
            input=[str(user_query)],
            text_type="query",
        )
        if response.status_code != 200: return []
        query_vector = response.output["embeddings"][0]["embedding"]
    except Exception as e:
        print(f"向量化异常：{e}")
        return []

    print("\n[3/4] 正在检索旅游业务数据...")
    try:
        # 🌟 核心修复 2：去掉 where 过滤条件，直接把最相关的全捞出来！
        results = collection.query(
            query_embeddings=[query_vector],
            n_results=min(max(top_k * 3, top_k), total_count),
            include=["documents", "metadatas", "distances"],
        )
        print("检索完成。")
    except Exception as e:
        print(f"数据库查询失败：{e}")
        return []

    print("\n[4/4] 正在整理检索结果...")
    ids = results.get("ids", [[]])[0]
    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    formatted_results = []
    for index, doc_text in enumerate(documents):
        chroma_id = ids[index] if index < len(ids) else ""
        metadata = metadatas[index] if index < len(metadatas) and metadatas[index] else {}
        distance = distances[index] if index < len(distances) else None

        if not isinstance(doc_text, str): doc_text = ""
        parsed = parse_document(doc_text)

        record_type = first_value(metadata.get("record_type"), parsed.get("数据类型"), "未知")

        # 🌟 核心修复 3：把之前的那个 if 过滤全部删了，只要查出来，统统留下！

        record_id = first_value(metadata.get("record_id"), metadata.get("序号"), chroma_id)
        question = first_value(
            metadata.get("question"), metadata.get("问题"), parsed.get("问题"),
            metadata.get("地点名称"), parsed.get("地点名称"), parsed.get("消费项目"), "未知标题"
        )
        answer = first_value(
            metadata.get("answer"), metadata.get("答案"), parsed.get("答案"),
            parsed.get("地点介绍"), parsed.get("关联原因"), parsed.get("具体路线"), doc_text  # 兜底直接用文档全文
        )

        aliases = split_aliases(first_value(metadata.get("aliases"), parsed.get("别名")))
        source = first_value(metadata.get("source"), parsed.get("真实来源"), "未知来源")
        original_link = first_value(metadata.get("original_link"), parsed.get("原文链接"))
        image_url = first_value(metadata.get("image_url"), parsed.get("图片链接"))
        verify = first_value(metadata.get("verify"), parsed.get("核实程度"))

        formatted_results.append({
            "id": chroma_id, "record_id": record_id, "record_type": record_type,
            "question": question, "answer": answer, "aliases": aliases,
            "document": doc_text, "metadata": metadata.copy(), "distance": distance,
            "source": source, "original_link": original_link, "image_url": image_url, "verify": verify,
        })

    print(f"成功整理 {len(formatted_results)} 条有效旅游资料。")
    return formatted_results[:top_k]


# ==================================================
# 4. 独立测试
# ==================================================
if __name__ == "__main__":
    test_questions = [
        "去西安玩两天大概要花多少钱？",
        "西安有哪些值得去的景点？",
        "兵马俑怎么去？",
    ]
    for question in test_questions:
        print("\n" + "=" * 60)
        print("测试问题：", question)
        results = search_faq_vector(question, top_k=5)
        if not results:
            print("❌ 没有检索到有效结果。")
            continue
        for index, item in enumerate(results, 1):
            print(f"第 {index} 条 | 类型: {item['record_type']} | 问题: {item['question']}")