# build_faq_vector.py
import os
import json
import time
import uuid
import dashscope
import chromadb
from dotenv import load_dotenv

# 1. 加载环境变量并强制给 dashscope 设置 Key
load_dotenv()
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

# 配置
FAQ_PATH = "knowledge/faq.json"  # 你的数据文件路径
CHROMA_DIR = "./chroma_db"       # 向量数据库存放的文件夹
EMBEDDING_MODEL = "text-embedding-v4"

def get_chroma_collection(name: str = "faq_collection"):
    """连接本地向量数据库"""
    client = chromadb.PersistentClient(path=CHROMA_DIR)
    return client.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )

def load_faq_data(filepath):
    """读取你的 JSON 文件，并兼容中英文字段"""
    if not os.path.exists(filepath):
        print(f"❌ 找不到文件: {filepath}")
        return []

    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)

    parsed_data = []
    for item in data:
        # 兼容中英文字段名（你之前截图里的中文字段）
        q_text = item.get("question") or item.get("问题") or ""
        
        # 处理别名（把分号替换成空格）
        aliases_raw = item.get("aliases") or item.get("别名（用户可能的问法）") or ""
        if isinstance(aliases_raw, list):
            aliases_str = " ".join(aliases_raw)
        else:
            aliases_str = str(aliases_raw).replace("；", " ").replace(";", " ")
            
        a_text = item.get("answer") or item.get("答案（基于真实帖子的总结）") or ""
        img_url = item.get("image_url") or item.get("配图链接") or ""

        # 把问题、别名、答案拼成一段长文本用于生成向量
        content_text = f"问题：{q_text}\n别名：{aliases_str}\n答案：{a_text}"

        parsed_data.append({
            "id": str(item.get("id") or item.get("序号") or uuid.uuid4().hex),
            "question": q_text,
            "text": content_text,
            "image_url": img_url
        })
    return parsed_data

def main():
    # 1. 连接数据库
    collection = get_chroma_collection()
    
    # 2. 读取数据
    print("📖 正在读取 faq.json ...")
    faq_rows = load_faq_data(FAQ_PATH)
    print(f"✅ 成功解析 {len(faq_rows)} 条数据。")

    if not faq_rows:
        return

    # 3. 提取需要向量化的文本
    texts = [row["text"] for row in faq_rows]
    ids = [row["id"] for row in faq_rows]
    metadatas = [{"question": row["question"], "image_url": row["image_url"], "source": "faq"} for row in faq_rows]

    # 4. 调用千问 Embedding 生成向量（千问一次最多10条）
    print("🧠 正在调用千问大模型生成向量，请稍候...")
    all_vectors = []
    BATCH_SIZE = 10
    for i in range(0, len(texts), BATCH_SIZE):
        batch_texts = texts[i:i+BATCH_SIZE]
        print(f"   -> 正在处理第 {i+1} 到 {i+len(batch_texts)} 条...")
        
        resp = dashscope.TextEmbedding.call(
            model=EMBEDDING_MODEL,
            input=batch_texts,
            text_type="document",
        )
        if resp.status_code == 200:
            batch_vectors = [item["embedding"] for item in resp.output["embeddings"]]
            all_vectors.extend(batch_vectors)
        else:
            print(f"❌ API 报错: {resp}")
            return
        time.sleep(0.5) # 稍微停一下，防止触发限流

    # 5. 存入 Chroma 向量数据库
    print("💾 正在写入向量数据库 ...")
    collection.upsert(
        ids=ids,
        embeddings=all_vectors,
        documents=texts,
        metadatas=metadatas
    )
    
    print(f"🎉 全部完成！你的向量库当前共有 {collection.count()} 条数据。")

if __name__ == "__main__":
    main()