# src/vector_retriever.py
import os
import dashscope
import chromadb
from dotenv import load_dotenv

load_dotenv()
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

CHROMA_DIR = "./chroma_db"
EMBEDDING_MODEL = "text-embedding-v4"

def search_faq_vector(user_query, top_k=3):
    """
    向量检索函数：输入学生的问题，去向量库里找最相关的 top_k 条资料
    """
    # 1. 连接你的向量数据库
    client = chromadb.PersistentClient(path=CHROMA_DIR)
    try:
        collection = client.get_collection(name="faq_collection")
    except Exception:
        print("❌ 错误：找不到向量数据库，请先运行 build_faq_vector.py")
        return []

    # 2. 把学生的提问也变成向量（注意：这里的 text_type 必须是 "query"）
    resp = dashscope.TextEmbedding.call(
        model=EMBEDDING_MODEL,
        input=[user_query],
        text_type="query",
    )
    
    if resp.status_code != 200:
        print("❌ 向量化提问失败：", resp)
        return []
        
    query_vector = resp.output["embeddings"][0]["embedding"]

    # 3. 去向量库里比对，找出最相似的 3 条
    results = collection.query(
        query_embeddings=[query_vector],
        n_results=top_k
    )

    # 4. 把结果整理成咱们之前习惯的格式返回
    formatted_results = []
    if results and results["documents"] and len(results["documents"]) > 0:
        for i in range(len(results["documents"][0])):
            # 取出对应的文档内容和元数据
            doc_text = results["documents"][0][i]
            meta = results["metadatas"][0][i]
            
            formatted_results.append({
                "question": meta.get("question", ""),
                "answer": doc_text, # 这里其实包含了问题和答案，直接扔给大模型就行
                "image_url": meta.get("image_url", ""),
                "source": "本地向量知识库"
            })
            
    return formatted_results

# ====== 测试一下 ======
if __name__ == "__main__":
    test_question = "我和室友想去西安玩两天，大概要准备多少钱？"
    print(f"❓ 用户提问：{test_question}\n")
    
    docs = search_faq_vector(test_question)
    
    if not docs:
        print("⚠️ 没有找到相关资料。")
    else:
        print(f"✅ 向量检索到了 {len(docs)} 条资料：\n")
        for i, doc in enumerate(docs, 1):
            print(f"--- 资料 {i} ---")
            print(doc["answer"])
            print(f"配图: {doc['image_url']}\n")