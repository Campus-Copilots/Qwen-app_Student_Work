# build_vector_db.py
import os
import sqlite3
import time
import uuid
from typing import List, Dict
import dashscope
import chromadb
from dotenv import load_dotenv

load_dotenv()

DB_PATH = os.getenv("SQLITE_PATH", "app.db")
CHROMA_DIR = os.getenv("CHROMA_DIR", "./chroma_db")
EMBEDDING_MODEL = "text-embedding-v4"
DIMENSION = 1024
BATCH_SIZE = 10                     # 千问硬限制：单次最多 10 条
MAX_RETRIES = 3


def embed_texts(texts: List[str], text_type: str = "document") -> List[List[float]]:
    """
    千问 Embedding，自动分批（每批 10 条），带重试。
    text_type: 'document' 用于入库，'query' 用于检索。
    """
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


def load_rows_from_sqlite(table: str, text_column: str = "content_text") -> List[Dict]:
    """从 SQLite 读取指定表，返回包含 id、text 和 metadata 的列表。"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(f"SELECT * FROM {table}")
    rows = []
    for row in cursor.fetchall():
        row_dict = dict(row)
        text = row_dict.get(text_column) or ""
        if not text.strip():
            continue
            
        # 根据表结构构造轻量 metadata
        if table == "universities":
            meta = {
                "source": "university",
                "name": row_dict.get("name", ""),
                "city": row_dict.get("city", ""),
                "province": row_dict.get("province", ""),
                "level": row_dict.get("level", ""),
            }
        elif table == "city_pois":
            meta = {
                "source": "city_poi",
                "name": row_dict.get("name", ""),
                "city": row_dict.get("city", ""),
                "type_name": row_dict.get("type_name", ""),
            }
        else:
            meta = {"source": table}
            
        rows.append({
            "id": str(row_dict.get("id") or row_dict.get("poi_id") or uuid.uuid4().hex),
            "text": text,
            "metadata": meta,
        })
    conn.close()
    return rows


def upsert_to_chroma(rows: List[Dict], collection):
    """分批生成向量并写入 Chroma。"""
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

    print("读取 universities ...")
    uni_rows = load_rows_from_sqlite("universities")
    if uni_rows:
        upsert_to_chroma(uni_rows, collection)

    print("读取 city_pois ...")
    poi_rows = load_rows_from_sqlite("city_pois")
    if poi_rows:
        upsert_to_chroma(poi_rows, collection)

    print("全部完成。")


if __name__ == "__main__":
    main()