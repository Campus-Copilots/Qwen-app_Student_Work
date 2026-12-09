import os
import dashscope
import chromadb
from dotenv import load_dotenv

load_dotenv()
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

# 1. 强行获取项目根目录（无论你在哪运行，这个路径都是死的）
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROMA_DIR = os.path.join(BASE_DIR, "chroma_db")

EMBEDDING_MODEL = "text-embedding-v4"
COLLECTION_NAME = "faq_collection"

def search_faq_vector(user_query, top_k=3):
    """
    向量检索函数：输入学生的问题，去向量库里找最相关的 top_k 条资料
    """
    print(f"\n🔍 [1/4] 正在连接本地向量数据库...")
    try:
        client = chromadb.PersistentClient(path=CHROMA_DIR)
        collection = client.get_collection(name=COLLECTION_NAME)
        print(f"✅ 成功连接数据库，当前库里有 {collection.count()} 条数据。")
    except Exception as e:
        print(f"❌ 连接数据库失败，请检查是否跑了 build 脚本！报错：{e}")
        return []

    print(f"🧠 [2/4] 正在把提问发给千问生成向量...")
    try:
        resp = dashscope.TextEmbedding.call(
            model=EMBEDDING_MODEL,
            input=[user_query],
            text_type="query",
        )
        if resp.status_code != 200:
            print(f"❌ 千问 API 报错: {resp}")
            return []
        query_vector = resp.output["embeddings"][0]["embedding"]
        print(f"✅ 提问向量化成功！")
    except Exception as e:
        print(f"❌ 向量化异常: {e}")
        return []

    print(f"🔎 [3/4] 正在去数据库里找最匹配的 3 条资料...")
    try:
        results = collection.query(
            query_embeddings=[query_vector],
            n_results=top_k
        )
        print(f"✅ 匹配完成！")
    except Exception as e:
        print(f"❌ 数据库查询报错: {e}")
        return []

    print(f"📦 [4/4] 正在整理返回结果...\n")
    formatted_results = []
    if results and results.get("documents") and len(results["documents"]) > 0:
        docs = results["documents"][0]
        metas = results["metadatas"][0] if results.get("metadatas") else [{}] * len(docs)
        
        for i in range(len(docs)):
            doc_text = docs[i]
            meta = metas[i] if metas[i] else {}
            
            formatted_results.append({
                "question": meta.get("question", ""),
                "answer": doc_text,  
                "image_url": meta.get("image_url", ""),
                "source": meta.get("source", "未知来源"),
                "original_link": meta.get("original_link", "")
            })

    return formatted_results