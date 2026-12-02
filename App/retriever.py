"""
检索模块：根据用户问题，从本地 Chroma 向量库召回相关素材片段。
供 llm_client.py 调用。

先运行 build_knowledge.py 建好向量库，再使用本模块。
"""
import os
from pathlib import Path

import chromadb
import dashscope
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
CHROMA_DIR = BASE_DIR / "chroma_db"
COLLECTION_NAME = "xian_guide"
EMBED_MODEL = "text-embedding-v3"

load_dotenv(BASE_DIR / ".env")
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

_collection = None


def _get_collection():
    global _collection
    if _collection is None:
        client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        _collection = client.get_collection(COLLECTION_NAME)
    return _collection


def retrieve(query: str, top_k: int = 4):
    """
    检索相关素材。
    返回 (context, sources)：
      context  可直接拼进 Prompt 的素材文本；
      sources  命中片段的标题列表，便于前端展示来源。
    检索失败或向量库未建时返回空结果，不影响主流程。
    """
    if not dashscope.api_key:
        return "", []

    try:
        collection = _get_collection()
        resp = dashscope.TextEmbedding.call(model=EMBED_MODEL, input=[query])
        if resp.status_code != 200:
            return "", []
        qvec = resp.output["embeddings"][0]["embedding"]

        result = collection.query(query_embeddings=[qvec], n_results=top_k)
        docs = result.get("documents", [[]])[0]
        metas = result.get("metadatas", [[]])[0]

        sources = [m.get("title", "") for m in metas]
        context = "\n\n".join(
            f"【素材 {idx + 1}｜{meta.get('title', '')}｜来源：{meta.get('source', '')}】\n{doc}"
            for idx, (doc, meta) in enumerate(zip(docs, metas))
        )
        return context, sources
    except Exception as e:
        print(f"[retriever] 检索失败：{e}")
        return "", []
