import os
import json
import time
import uuid
from typing import List, Dict
import dashscope
import chromadb
from dotenv import load_dotenv

load_dotenv()
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

CHROMA_DIR = os.getenv("CHROMA_DIR", "./chroma_db")
EMBEDDING_MODEL = "text-embedding-v4"
DIMENSION = 1024
BATCH_SIZE = 10                     # 千问硬限制：单次最多 10 条
MAX_RETRIES = 3

# ====== C 同学的高级 Embedding 函数（保留了他的防报错重试机制） ======
def embed_texts(texts: List[str], text_type: str = "document") -> List[List[float]]:
    all_vectors = []
    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i:i + BATCH_SIZE]
        for attempt in range(MAX_RETRIES):
            try:
                resp = dashscope.TextEmbedding.call(
                    model=EMBEDDING_MODEL,
                    input=batch,
                    dimension=DIMENSION,
                    text_type=text_type,
                )
                if resp.status_code == 200:
                    all_vectors.extend([item["embedding"] for item in resp.output["embeddings"]])
                    break
                elif resp.status_code in (429, 500, 503):
                    time.sleep(2 ** attempt)
                else:
                    raise RuntimeError(f"Embedding 失败: {resp}")
            except Exception as e:
                if attempt == MAX_RETRIES - 1:
                    raise
                time.sleep(1.5 * (attempt + 1))
        time.sleep(0.2)             # 轻微间隔，避免触发 RPM 限流
    return all_vectors

def get_chroma_collection(name: str = "campus_explore"):
    client = chromadb.PersistentClient(path=CHROMA_DIR)
    return client.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )

# ====== E同学的万能 JSON 读取逻辑（替换掉了 C 同学的 SQLite 读取） ======
def load_faq_data(filepath="knowledge/faq.json") -> List[Dict]:
    if not os.path.exists(filepath):
        print(f"❌ 找不到文件: {filepath}")
        return []
        
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)

    rows = []
    for item in data:
        # 万能兼容读取
        q_text = item.get("问题") or item.get("question") or item.get("标题") or item.get("景点名称") or item.get("美食") or ""
        a_text = item.get("答案（基于真实帖子的总结）") or item.get("答案") or item.get("answer") or item.get("内容") or ""
        
        # 针对美食表特殊处理
        if not a_text:
            shop = item.get("推荐店铺", "")
            price = item.get("人均", item.get("人均消费", ""))
            if shop or price:
                a_text = f"推荐：{shop}，人均：{price}"
                
        aliases_raw = item.get("别名（用户可能的问法）") or item.get("别名") or ""
        if isinstance(aliases_raw, str):
            aliases_str = aliases_raw.replace("；", " ").replace(";", " ")
        else:
            aliases_str = ""

        source_text = item.get("真实来源（平台｜帖子标题）") or item.get("来源") or "本地知识库"
        img_url = item.get("配图链接") or item.get("图片") or ""
        original_link = item.get("原文链接") or ""

        if not q_text or not a_text:
            continue

        content_text = f"问题：{q_text}\n别名：{aliases_str}\n答案：{a_text}\n来源：{source_text}"

        rows.append({
            "id": str(item.get("序号") or item.get("id") or uuid.uuid4().hex),
            "text": content_text,
            "metadata": {
                "source": source_text,
                "question": q_text,
                "image_url": img_url,
                "original_link": original_link
            }
        })
    return rows

def upsert_to_chroma(rows: List[Dict], collection):
    texts = [r["text"] for r in rows]
    ids = [r["id"] for r in rows]
    metadatas = [r["metadata"] for r in rows]

    print(f"共 {len(rows)} 条待向量化，开始分批调用千问 Embedding...")
    vectors = embed_texts(texts, text_type="document")

    collection.upsert(
        ids=ids,
        embeddings=vectors,
        documents=texts,
        metadatas=metadatas,
    )
    print(f"写入 Chroma 完成，collection 当前总数：{collection.count()}")

def main():
    collection = get_chroma_collection()

    print("🚀 开始读取 E同学的终极 faq.json ...")
    faq_rows = load_faq_data("knowledge/faq.json")
    
    if faq_rows:
        upsert_to_chroma(faq_rows, collection)
    else:
        print("❌ 没有读取到数据，请检查 JSON。")

    print("全部完成。")

if __name__ == "__main__":
    main()