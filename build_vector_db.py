# -*- coding: utf-8 -*-
"""
将 App/knowledge/faq.json 中的六类数据写入 Chroma 向量库。

默认行为：增量 upsert，不删除旧数据。
首次切换到本脚本、或需要清理旧索引时：
    python build_vector_db.py --reset

检查 JSON 结构、不调用 Embedding API：
    python build_vector_db.py --check-only
"""

import os
import sys
import json
import time
import hashlib
import argparse
from typing import Any, Dict, List, Tuple

import dashscope
import chromadb
from dotenv import load_dotenv


# -------------------- 路径与参数 --------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
JSON_PATH = os.path.join(BASE_DIR, "App", "knowledge", "faq.json")
CHROMA_DIR = os.path.join(BASE_DIR, "chroma_db")

COLLECTION_NAME = "campus_explore"
EMBEDDING_MODEL = "text-embedding-v4"
EMBEDDING_DIMENSION = 1024

# 千问 Embedding 每批最多按 10 条发送
EMBED_BATCH_SIZE = 10
CHROMA_UPSERT_BATCH_SIZE = 100
MAX_RETRIES = 3
RETRY_WAIT_SECONDS = 2
MAX_DOCUMENT_CHARS = 6000

# 六类数据对应的主键字段
TYPE_CONFIG = {
    "旅游问答": {
        "id_field": "序号",
        "id_prefix": "Q",
    },
    "旅游地点": {
        "id_field": "序号",
        "id_prefix": "L",
    },
    "地点关联": {
        "id_field": "序号",
        "id_prefix": "R",
    },
    "消费信息": {
        "id_field": "消费记录ID",
        "id_prefix": "C",
    },
    "交通信息": {
        "id_field": "交通记录ID",
        "id_prefix": "T",
    },
    "来源信息": {
        "id_field": "来源记录ID",
        "id_prefix": "S",
    },
}


# -------------------- 通用工具 --------------------

def to_text(value: Any) -> str:
    """把 JSON 字段安全转换为可读文本。"""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def detect_record_type(item: Dict[str, Any]) -> str:
    """根据用户当前 faq.json 的实际字段识别六类记录。"""
    if "问题" in item and "答案（基于真实帖子的总结）" in item:
        return "旅游问答"
    if "地点名称" in item and "地点介绍" in item:
        return "旅游地点"
    if "地点A_ID" in item and "地点B_ID" in item:
        return "地点关联"
    if "消费记录ID" in item and "消费项目名称" in item:
        return "消费信息"
    if "交通记录ID" in item and "出发地点名称" in item:
        return "交通信息"
    if "来源记录ID" in item and "关联数据表" in item:
        return "来源信息"
    return "未知类型"


def get_record_id(record_type: str, item: Dict[str, Any]) -> str:
    config = TYPE_CONFIG.get(record_type, {})
    id_field = config.get("id_field", "")
    raw_id = to_text(item.get(id_field))
    if raw_id:
        return raw_id

    # 缺少业务主键时使用内容哈希兜底，避免随机 UUID 导致每次重复入库
    raw = json.dumps(item, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]
    return f"{record_type}_{digest}"


def make_chroma_id(record_type: str, record_id: str) -> str:
    """用数据类型+原始主键构造稳定 ID。"""
    raw = f"{record_type}::{record_id}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_document(record_type: str, item: Dict[str, Any]) -> str:
    """
    构建供向量检索使用的文本。
    保留原始 JSON 不变；这里仅生成索引文本，不回写 faq.json。
    """
    if record_type == "旅游问答":
        fields = [
            ("问题", "问题"),
            ("别名", "别名（用户可能的问法）"),
            ("答案", "答案（基于真实帖子的总结）"),
            ("真实来源", "真实来源（平台｜帖子标题）"),
            ("原文摘录", "原文摘录（佐证）"),
            ("核实程度", "核实程度"),
        ]
    elif record_type == "旅游地点":
        fields = [
            ("地点名称", "地点名称"),
            ("别名", "别名"),
            ("一级分类", "一级分类"),
            ("二级分类", "二级分类"),
            ("所属区域", "所属区域"),
            ("具体地址", "具体地址"),
            ("地点介绍", "地点介绍"),
            ("主要特色", "主要特色"),
            ("主要体验", "主要体验"),
            ("场景标签", "场景标签"),
            ("适合人群", "适合人群"),
            ("推荐游玩时长", "推荐游玩时长"),
            ("推荐时段", "推荐时段"),
            ("消费水平", "消费水平"),
            ("门票信息", "门票信息"),
            ("预约要求", "预约要求"),
            ("交通便利程度", "交通便利程度"),
            ("是否适合学生党", "是否适合学生党"),
            ("是否适合周末短途游", "是否适合周末短途游"),
            ("备注", "备注"),
        ]
    elif record_type == "地点关联":
        fields = [
            ("地点A", "地点A名称"),
            ("地点B", "地点B名称"),
            ("关联类型", "关联类型"),
            ("关联强度", "关联强度"),
            ("推荐价值评分", "推荐价值评分"),
            ("关联原因", "关联原因"),
            ("距离", "距离"),
            ("推荐交通方式", "推荐交通方式"),
            ("预计交通时间", "预计交通时间"),
            ("建议组合游览时长", "建议组合游览时长"),
            ("推荐游览顺序", "推荐游览顺序"),
            ("适用场景", "适用场景"),
            ("适合人群", "适合人群"),
            ("注意事项", "注意事项"),
        ]
    elif record_type == "消费信息":
        fields = [
            ("消费类别", "消费类别"),
            ("消费子类别", "消费子类别"),
            ("关联地点", "关联地点名称"),
            ("消费项目", "消费项目名称"),
            ("项目描述", "消费项目描述"),
            ("消费档次", "消费档次"),
            ("最低价格", "最低价格"),
            ("最高价格", "最高价格"),
            ("参考价格", "参考价格"),
            ("计价单位", "计价单位"),
            ("价格性质", "价格性质"),
            ("适用对象", "适用对象"),
            ("优惠条件", "优惠条件"),
            ("是否需要预约", "是否需要预约"),
            ("消费时间", "消费时间"),
            ("适用场景", "适用场景"),
            ("备注", "备注"),
        ]
    elif record_type == "交通信息":
        fields = [
            ("出发地点", "出发地点名称"),
            ("目的地点", "目的地点名称"),
            ("交通方式", "交通方式"),
            ("推荐程度", "推荐程度"),
            ("推荐理由", "推荐理由"),
            ("具体路线", "具体路线"),
            ("上车地点或起点站", "上车地点或起点站"),
            ("下车地点或终点站", "下车地点或终点站"),
            ("换乘信息", "换乘信息"),
            ("步行距离", "步行距离"),
            ("预计交通时间", "预计交通时间"),
            ("预计交通费用", "预计交通费用"),
            ("费用性质", "费用性质"),
            ("适合人群", "适合人群"),
            ("适用场景", "适用场景"),
            ("注意事项", "注意事项"),
        ]
    elif record_type == "来源信息":
        fields = [
            ("关联数据表", "关联数据表"),
            ("关联记录ID", "关联记录ID"),
            ("关联字段", "关联字段"),
            ("来源类型", "来源类型"),
            ("来源平台", "来源平台"),
            ("来源名称", "来源名称"),
            ("发布机构或作者", "发布机构或作者"),
            ("发布时间", "发布时间"),
            ("核验日期", "核验日期"),
            ("核验方式", "核验方式"),
            ("核验状态", "核验状态"),
            ("可信度等级", "可信度等级"),
            ("信息有效性", "信息有效性"),
            ("信息摘要", "信息摘要"),
            ("适用范围", "适用范围"),
            ("数据问题说明", "数据问题说明"),
            ("备注", "备注"),
        ]
    else:
        fields = [(key, key) for key in item.keys()]

    lines = [f"数据类型：{record_type}"]
    for label, key in fields:
        value = to_text(item.get(key))
        if value:
            lines.append(f"{label}：{value}")

    # 关联 ID 有助于后续把记录与来源、地点连接起来
    for key in (
        "序号", "消费记录ID", "交通记录ID", "来源记录ID",
        "地点A_ID", "地点B_ID", "关联地点ID",
        "出发地点ID", "目的地点ID", "关联记录ID",
    ):
        value = to_text(item.get(key))
        if value:
            lines.append(f"{key}：{value}")

    return "\n".join(lines)[:MAX_DOCUMENT_CHARS]


def build_metadata(record_type: str, item: Dict[str, Any], record_id: str) -> Dict[str, Any]:
    """Chroma metadata 只放标量，复杂原始内容放在 document 中。"""
    metadata = {
        "record_type": record_type,
        "record_id": record_id,
    }

    # 常用字段统一成元数据，便于后续 where 条件筛选
    candidate_fields = [
        "序号", "问题", "地点名称", "地点A名称", "地点B名称",
        "消费项目名称", "出发地点名称", "目的地点名称",
        "关联数据表", "关联记录ID", "核实程度", "核验状态",
        "所属区域", "一级分类", "二级分类", "消费类别",
        "交通方式", "最低价格", "最高价格", "参考价格",
        "原文链接", "真实来源（平台｜帖子标题）",
        "信息来源", "来源平台",
        "地点A_ID", "地点B_ID", "关联地点ID",
        "出发地点ID", "目的地点ID",
    ]

    for key in candidate_fields:
        value = to_text(item.get(key))
        if value:
            # Chroma metadata value 只允许 str/int/float/bool
            metadata[key] = value[:1000]

    # 给现有 vector_retriever / llm_client 留下统一字段
    if record_type == "旅游问答":
        metadata["question"] = to_text(item.get("问题"))
        metadata["answer"] = to_text(item.get("答案（基于真实帖子的总结）"))
        metadata["source"] = to_text(item.get("真实来源（平台｜帖子标题）"))
        metadata["original_link"] = to_text(item.get("原文链接"))
        metadata["image_url"] = to_text(item.get("配图链接"))
    elif record_type == "旅游地点":
        metadata["question"] = to_text(item.get("地点名称"))
        metadata["answer"] = to_text(item.get("地点介绍"))
        metadata["source"] = to_text(item.get("真实来源"))
        metadata["original_link"] = to_text(item.get("原文链接"))
    elif record_type == "地点关联":
        metadata["question"] = (
            to_text(item.get("地点A名称")) + " 与 " + to_text(item.get("地点B名称"))
        )
        metadata["answer"] = to_text(item.get("关联原因"))
        metadata["source"] = to_text(item.get("真实来源"))
        metadata["original_link"] = to_text(item.get("原文链接"))
    elif record_type == "消费信息":
        metadata["question"] = to_text(item.get("消费项目名称"))
        metadata["answer"] = to_text(item.get("消费项目描述"))
        metadata["source"] = to_text(item.get("信息来源"))
        metadata["original_link"] = to_text(item.get("原文链接"))
    elif record_type == "交通信息":
        metadata["question"] = (
            to_text(item.get("出发地点名称")) + " 到 " + to_text(item.get("目的地点名称"))
        )
        metadata["answer"] = to_text(item.get("具体路线"))
        metadata["source"] = to_text(item.get("信息来源"))
        metadata["original_link"] = to_text(item.get("原文链接"))
    else:
        metadata["question"] = to_text(item.get("来源名称"))
        metadata["answer"] = to_text(item.get("信息摘要"))
        metadata["source"] = to_text(item.get("来源平台"))
        metadata["original_link"] = to_text(item.get("原文链接"))

    return metadata


# -------------------- JSON 读取与校验 --------------------

def load_records() -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    if not os.path.exists(JSON_PATH):
        raise FileNotFoundError(
            f"找不到知识库文件：{JSON_PATH}\n"
            "请确认 faq.json 位于项目根目录/App/knowledge/faq.json"
        )

    with open(JSON_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError("当前脚本要求 faq.json 最外层为 JSON 数组（[ ... ]）。")

    records = []
    counts = {name: 0 for name in TYPE_CONFIG}
    unknown = []

    seen_ids = set()
    for index, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            print(f"⚠️ 第 {index} 条不是对象，跳过。")
            continue

        record_type = detect_record_type(item)
        if record_type == "未知类型":
            unknown.append(index)
            continue

        record_id = get_record_id(record_type, item)
        unique_key = (record_type, record_id)
        if unique_key in seen_ids:
            raise ValueError(
                f"发现重复主键：类型={record_type}，主键={record_id}。"
                "请先检查 faq.json，避免覆盖记录。"
            )
        seen_ids.add(unique_key)

        document = build_document(record_type, item)
        if not document.strip():
            print(f"⚠️ 第 {index} 条内容为空，跳过：{record_type}/{record_id}")
            continue

        records.append({
            "id": make_chroma_id(record_type, record_id),
            "record_type": record_type,
            "record_id": record_id,
            "document": document,
            "metadata": build_metadata(record_type, item, record_id),
        })
        counts[record_type] += 1

    if unknown:
        print(f"⚠️ 有 {len(unknown)} 条记录无法识别，数组位置：{unknown[:20]}")
        print("   本次不会把未知类型数据写入向量库，请先检查字段。")

    return records, counts


# -------------------- Embedding --------------------

def embed_batch(texts: List[str]) -> List[List[float]]:
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = dashscope.TextEmbedding.call(
                model=EMBEDDING_MODEL,
                input=texts,
                text_type="document",
                dimension=EMBEDDING_DIMENSION,
            )

            status_code = getattr(response, "status_code", None)
            if status_code != 200:
                raise RuntimeError(
                    f"Embedding API 返回非 200 状态：{status_code}；"
                    f"响应内容：{response}"
                )

            output = getattr(response, "output", None)
            if output is None and isinstance(response, dict):
                output = response.get("output")

            if not isinstance(output, dict):
                raise RuntimeError(f"Embedding 响应格式异常：{response}")

            embeddings_data = output.get("embeddings")
            if not isinstance(embeddings_data, list) or len(embeddings_data) != len(texts):
                raise RuntimeError(
                    f"Embedding 数量不匹配：输入 {len(texts)} 条，"
                    f"返回 {len(embeddings_data) if isinstance(embeddings_data, list) else '无'} 条"
                )

            vectors = []
            for row in embeddings_data:
                vector = row.get("embedding") if isinstance(row, dict) else None
                if not isinstance(vector, list):
                    raise RuntimeError("Embedding 向量字段缺失。")
                if len(vector) != EMBEDDING_DIMENSION:
                    raise RuntimeError(
                        f"向量维度错误：预期 {EMBEDDING_DIMENSION}，实际 {len(vector)}"
                    )
                vectors.append(vector)

            return vectors

        except Exception as exc:
            last_error = exc
            print(f"⚠️ Embedding 第 {attempt}/{MAX_RETRIES} 次失败：{exc}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_WAIT_SECONDS * attempt)

    raise RuntimeError(f"Embedding 多次重试仍失败：{last_error}")


# -------------------- Chroma 入库 --------------------

def get_collection(reset: bool = False):
    client = chromadb.PersistentClient(path=CHROMA_DIR)

    existing = [c.name for c in client.list_collections()]
    if reset and COLLECTION_NAME in existing:
        print(f"🧹 正在删除旧集合：{COLLECTION_NAME}")
        client.delete_collection(name=COLLECTION_NAME)

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={
            "description": "西安大学生旅游知识库，包含六类结构化数据",
            "hnsw:space": "cosine",
        },
    )
    return collection


def upsert_records(collection, records: List[Dict[str, Any]]) -> None:
    total = len(records)

    for start in range(0, total, CHROMA_UPSERT_BATCH_SIZE):
        batch = records[start:start + CHROMA_UPSERT_BATCH_SIZE]

        ids = [row["id"] for row in batch]
        documents = [row["document"] for row in batch]
        metadatas = [row["metadata"] for row in batch]

        print(
            f"\n📦 正在处理第 {start + 1}—{start + len(batch)} 条，"
            f"共 {total} 条记录"
        )

        all_vectors = []
        for emb_start in range(0, len(documents), EMBED_BATCH_SIZE):
            emb_texts = documents[emb_start:emb_start + EMBED_BATCH_SIZE]
            vectors = embed_batch(emb_texts)
            all_vectors.extend(vectors)
            print(
                f"   Embedding：{min(emb_start + len(emb_texts), len(documents))}"
                f"/{len(documents)}"
            )

        collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
            embeddings=all_vectors,
        )

        print(f"✅ 已写入 {len(batch)} 条。")


# -------------------- 主程序 --------------------

def main():
    parser = argparse.ArgumentParser(
        description="将 faq.json 六类旅游数据建立 Chroma 向量索引"
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="删除并重建 campus_explore 集合（会清除该集合旧索引）",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="只检查 JSON 结构和记录数量，不调用 API、不写入向量库",
    )
    args = parser.parse_args()

    load_dotenv(os.path.join(BASE_DIR, ".env"))
    api_key = os.getenv("DASHSCOPE_API_KEY")
    if not args.check_only and not api_key:
        print("❌ 未读取到 DASHSCOPE_API_KEY，请检查项目根目录下的 .env 文件。")
        sys.exit(1)

    if api_key:
        dashscope.api_key = api_key

    print("=" * 65)
    print("西安大学生旅游知识库 · Chroma 向量索引构建")
    print("=" * 65)
    print(f"JSON 文件：{JSON_PATH}")
    print(f"Chroma 目录：{CHROMA_DIR}")
    print(f"集合名称：{COLLECTION_NAME}")

    records, counts = load_records()

    print("\n📊 JSON 数据检查结果：")
    for record_type, count in counts.items():
        print(f"   {record_type}: {count} 条")
    print(f"   总计：{sum(counts.values())} 条")

    expected = {
        "旅游问答": 100,
        "旅游地点": 100,
        "地点关联": 87,
        "消费信息": 85,
        "交通信息": 50,
        "来源信息": 448,
    }

    if counts != expected:
        print("\n⚠️ 当前数量与本次检查时的预期数量不一致。")
        print("   预期：", expected)
        print("   实际：", counts)
        print("   请确认是否有意增删数据；脚本不会擅自修改 JSON。")
    else:
        print("\n✅ 六类数据数量与当前文件检查结果一致。")

    if args.check_only:
        print("\n✅ 检查完成，没有调用 API，也没有修改向量库。")
        return

    if args.reset:
        print("\n⚠️ 你选择了 --reset：旧的 campus_explore 集合将被删除并重建。")
        print("   如果需要保留旧库，请先备份项目根目录下的 chroma_db 文件夹。")
        confirm = input("确认继续请输入 YES：").strip()
        if confirm != "YES":
            print("已取消，未修改向量库。")
            return

    collection = get_collection(reset=args.reset)
    print(f"\n当前集合已有 {collection.count()} 条记录。")

    upsert_records(collection, records)

    print("\n" + "=" * 65)
    print("🎉 向量索引构建完成！")
    print(f"本次识别记录：{len(records)} 条")
    print(f"当前集合总记录：{collection.count()} 条")
    print(f"集合路径：{CHROMA_DIR}")
    print("=" * 65)


if __name__ == "__main__":
    main()
