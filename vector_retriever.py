import os
import dashscope
import chromadb
from dotenv import load_dotenv

load_dotenv()
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

CHROMA_DIR = "./chroma_db"
EMBEDDING_MODEL = "text-embedding-v4"
COLLECTION_NAME = "campus_explore" # 注意这里！改成了你刚建库用的名字

def search_faq_vector(user_query, top_k=3):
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


# ================= 这里是测试区 =================
if __name__ == "__main__":
    test_question = "我和室友想去西安玩两天，大概要准备多少钱？"
    
    print("=" * 60)
    print(f"❓ 准备测试的问题：{test_question}")
    print("=" * 60)
    
    docs = search_faq_vector(test_question)
    
    if not docs:
        print("⚠️ 结果：未命中任何资料，返回空列表。")
    else:
        print(f"🎉 成功！检索到了 {len(docs)} 条资料：\n")
        for i, doc in enumerate(docs, 1):
            print(f"--- 📄 资料 {i} ---")
            print(f"【匹配问题】{doc['question']}")
            print(f"【原文来源】{doc['source']}")
            print(f"【原文链接】{doc['original_link']}")
            print(f"【配图链接】{doc['image_url']}")
            answer_preview = doc['answer'].replace('\n', ' ')
            print(f"【答案预览】{answer_preview[:150]}...\n")