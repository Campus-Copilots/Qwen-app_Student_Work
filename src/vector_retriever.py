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
CHROMA_DIR = "./chroma_db"
EMBEDDING_MODEL = "text-embedding-v4"
COLLECTION_NAME = "campus_explore"
# 正常旅游检索需要覆盖的五类业务数据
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
    """从多个候选值中提取第一个有效值。"""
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
    """
    按照六类数据的实际字段结构解析 Chroma 文档。
    每个字段独立提取，避免别名与其他字段混淆。
    """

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
    """
    只提取真正的别名，不将分类、地址等字段混入别名。
    """

    if isinstance(value, list):
        raw_aliases = value

    elif isinstance(value, str):
        raw_aliases = re.split(r"[；;、\n]", value)

    else:
        return []

    aliases = []

    # 这些内容不属于别名
    excluded_prefixes = (
        "一级分类：",
        "二级分类：",
        "所属区域：",
        "具体地址：",
        "地点介绍：",
        "主要特色：",
        "主要体验：",
        "场景标签：",
        "适合人群：",
        "推荐游玩时长：",
        "推荐时段：",
        "消费水平：",
        "门票信息：",
        "预约要求：",
        "交通便利程度：",
        "是否适合学生党：",
        "是否适合周末短途游：",
        "备注：",
        "序号：",
    )

    for item in raw_aliases:
        item = str(item).strip()

        if not item:
            continue

        if any(item.startswith(prefix) for prefix in excluded_prefixes):
            continue

        if "：" in item:
            continue

        if item not in aliases:
            aliases.append(item)

    return aliases
# ==================================================
# 3. 向量检索主函数
# ==================================================
def search_faq_vector(user_query, top_k=3):
    """
    从 Chroma 向量数据库检索旅游资料。
    返回统一结构：
    id、record_id、record_type、question、answer、
    aliases、document、metadata、distance、
    source、original_link、image_url、verify。
    """
    if not user_query or not str(user_query).strip():
        return []
    # ----------------------------------------------
    # 连接数据库
    # ----------------------------------------------
    print("\n[1/4] 正在连接本地向量数据库...")
    try:
        client = chromadb.PersistentClient(
            path=CHROMA_DIR
        )
        collection = client.get_collection(
            name=COLLECTION_NAME
        )
        total_count = collection.count()
        print(
            f"成功连接数据库，当前共有 {total_count} 条数据。"
        )
    except Exception as e:
        print(f"连接数据库失败：{e}")
        traceback.print_exc()
        return []
    if total_count == 0:
        print("数据库为空。")
        return []
    # ----------------------------------------------
    # 生成查询向量
    # ----------------------------------------------
    print("\n[2/4] 正在将用户问题转换为向量...")
    try:
        response = dashscope.TextEmbedding.call(
            model=EMBEDDING_MODEL,
            input=[str(user_query)],
            text_type="query",
        )
        if response.status_code != 200:
            print(f"千问 Embedding API 调用失败：{response}")
            return []
        query_vector = (
            response.output["embeddings"][0]["embedding"]
        )
        print("问题向量化成功。")
    except Exception as e:
        print(f"向量化异常：{e}")
        traceback.print_exc()
        return []
    # ----------------------------------------------
    # 执行向量检索
    # ----------------------------------------------
    print("\n[3/4] 正在检索旅游业务数据...")
    results = None
    try:
        results = collection.query(
            query_embeddings=[query_vector],
            n_results=min(max(top_k * 3, top_k), total_count),
            where={
                "record_type": {
                    "$in": BUSINESS_TYPES
                }
            },
            include=[
                "documents",
                "metadatas",
                "distances",
            ],
        )
        print("五类业务数据检索完成。")
    except Exception as e:
        print(f"条件检索失败，尝试兼容模式：{e}")
        try:
            results = collection.query(
                query_embeddings=[query_vector],
                n_results=min(top_k * 5, total_count),
                include=[
                    "documents",
                    "metadatas",
                    "distances",
                ],
            )
        except Exception as fallback_error:
            print(f"数据库查询失败：{fallback_error}")
            traceback.print_exc()
            return []
    # ----------------------------------------------
    # 整理检索结果
    # ----------------------------------------------
    print("\n[4/4] 正在整理检索结果...")
    if not results:
        return []
    ids = results.get("ids", [[]])[0]
    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]
    formatted_results = []
    for index, doc_text in enumerate(documents):
        # 获取 Chroma 内部 ID
        chroma_id = (
            ids[index]
            if index < len(ids)
            else ""
        )
        # 获取 metadata
        metadata = (
            metadatas[index]
            if index < len(metadatas)
            and metadatas[index]
            else {}
        )
        if not isinstance(metadata, dict):
            metadata = {}
        # 获取距离
        distance = (
            distances[index]
            if index < len(distances)
            else None
        )
        if not isinstance(doc_text, str):
            doc_text = ""
        # 从文档正文中解析字段
        parsed = parse_document(doc_text)
        # ------------------------------------------
        # 提取数据类型
        # ------------------------------------------
        record_type = first_value(
            metadata.get("record_type"),
            metadata.get("数据类型"),
            parsed.get("数据类型"),
        )
        # 排除来源信息
        if record_type == "来源信息":
            continue
        # 如果类型不在五类业务数据中，也不作为普通旅游结果
        if record_type not in BUSINESS_TYPES:
            continue
        # ------------------------------------------
        # 提取记录编号
        # ------------------------------------------
        record_id = first_value(
            metadata.get("record_id"),
            metadata.get("序号"),
            metadata.get("id"),
            chroma_id,
        )
        # ------------------------------------------
        # 提取问题或地点名称
        # ------------------------------------------
        question = first_value(
    metadata.get("question"),
    metadata.get("问题"),
    metadata.get("地点名称"),
    metadata.get("消费项目"),
    metadata.get("消费项目名称"),
    metadata.get("出发地点"),
    parsed.get("问题"),
    parsed.get("地点名称"),
    parsed.get("消费项目"),
    parsed.get("出发地点"),
)
        # ------------------------------------------
        # 提取答案
        # ------------------------------------------
        answer = first_value(
    metadata.get("answer"),
    metadata.get("答案"),
    parsed.get("答案"),
    parsed.get("地点介绍"),
    parsed.get("关联原因"),
    parsed.get("项目描述"),
    parsed.get("具体路线"),
    parsed.get("交通方式"),
)
        # ------------------------------------------
        # 提取别名
        # ------------------------------------------
        aliases_value = first_value(
            metadata.get("aliases"),
            metadata.get("别名"),
            parsed.get("别名"),
        )
        aliases = split_aliases(aliases_value)
        # ------------------------------------------
        # 提取来源
        # ------------------------------------------
        source = first_value(
            metadata.get("source"),
            metadata.get("真实来源"),
            parsed.get("真实来源"),
            parsed.get("来源"),
            "未知来源",
        )
        # ------------------------------------------
        # 提取原文链接
        # ------------------------------------------
        original_link = first_value(
            metadata.get("original_link"),
            metadata.get("原文链接"),
        )
        # ------------------------------------------
        # 提取图片
        # ------------------------------------------
        image_url = first_value(
            metadata.get("image_url"),
            metadata.get("图片链接"),
        )
        # ------------------------------------------
        # 提取核实程度
        # ------------------------------------------
        verify = first_value(
            metadata.get("verify"),
            metadata.get("核实程度"),
            parsed.get("核实程度"),
        )
        # ------------------------------------------
        # 统一返回结构
        # ------------------------------------------
        formatted_results.append({
            "id": chroma_id,
            "record_id": record_id,
            "record_type": record_type,
            "question": question,
            "answer": answer,
            "aliases": aliases,
            "document": doc_text,
            "metadata": metadata.copy(),
            "raw_data": metadata.copy(),
            "distance": distance,
            "source": source,
            "original_link": original_link,
            "image_url": image_url,
            "verify": verify,
        })
    print(
        f"成功整理 {len(formatted_results)} 条有效旅游资料。"
    )
    return formatted_results[:top_k]
# ==================================================
# 4. 独立测试
# ==================================================
if __name__ == "__main__":
    test_questions = [
        "去西安玩两天大概要花多少钱？",
        "西安有哪些值得去的景点？",
        "兵马俑怎么去？",
        "西安晚上有什么好玩的地方？",
        "西安旅游有哪些交通方式？",
    ]
    for question in test_questions:
        print("\n" + "=" * 60)
        print("测试问题：", question)
        results = search_faq_vector(
            question,
            top_k=5,
        )
        if not results:
            print("没有检索到有效结果。")
            continue
        for index, item in enumerate(results, 1):
            print(f"\n第 {index} 条结果")
            print("数据类型：", item["record_type"])
            print("记录编号：", item["record_id"])
            print("问题/名称：", item["question"])
            print("别名：", item["aliases"])
            print("答案：", item["answer"][:200])
            print("来源：", item["source"])
            print("距离：", item["distance"])