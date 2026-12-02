"""
知识库入库脚本：读取 knowledge_base 下的 md 素材，按 ### 标题切分，
调用 DashScope embedding 向量化，存入本地 Chroma 向量库。

运行方式（在项目根目录）：
    python App/build_knowledge.py

素材更新后，重新跑一次本脚本即可重建向量库。
"""
import os
from pathlib import Path

import chromadb
import dashscope
from dotenv import load_dotenv

# 本脚本位于 App/ 目录，BASE_DIR 即 App 目录
BASE_DIR = Path(__file__).resolve().parent
KB_DIR = BASE_DIR / "knowledge_base"
CHROMA_DIR = BASE_DIR / "chroma_db"
COLLECTION_NAME = "xian_guide"
EMBED_MODEL = "text-embedding-v3"
BATCH_SIZE = 10

load_dotenv(BASE_DIR / ".env")
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")


def split_sections(md_text: str, source_file: str):
    """按 ### 标题把 md 切成独立片段，返回 (标题, 正文, 来源文件) 列表。"""
    sections = []
    current_title = None
    current_lines = []

    for line in md_text.splitlines():
        if line.strip().startswith("###"):
            if current_title is not None:
                body = "\n".join(current_lines).strip()
                if body:
                    sections.append((current_title, body, source_file))
            current_title = line.strip().lstrip("#").strip()
            current_lines = []
        else:
            current_lines.append(line)

    if current_title is not None:
        body = "\n".join(current_lines).strip()
        if body:
            sections.append((current_title, body, source_file))

    return sections


def embed_texts(texts: list):
    """调用 DashScope 文本向量接口，返回与输入等长的向量列表。"""
    resp = dashscope.TextEmbedding.call(model=EMBED_MODEL, input=texts)
    if resp.status_code != 200:
        raise RuntimeError(f"embedding 调用失败：{resp.message}")
    return [item["embedding"] for item in resp.output["embeddings"]]


def main():
    if not dashscope.api_key:
        raise SystemExit("未读取到 DASHSCOPE_API_KEY，请检查 App/.env 文件")

    md_files = sorted(KB_DIR.glob("*.md"))
    if not md_files:
        raise SystemExit(f"未在 {KB_DIR} 找到 .md 素材文件")

    sections = []
    for f in md_files:
        text = f.read_text(encoding="utf-8")
        sections.extend(split_sections(text, f.name))
    print(f"共切分出 {len(sections)} 条素材")

    # 重建向量库，避免旧数据残留
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(COLLECTION_NAME)

    for i in range(0, len(sections), BATCH_SIZE):
        batch = sections[i:i + BATCH_SIZE]
        bodies = [f"{title}\n{body}" for title, body, _ in batch]
        embeddings = embed_texts(bodies)
        ids = [f"sec_{i + j}" for j in range(len(batch))]
        metadatas = [
            {"title": title, "source": source, "body": body}
            for title, body, source in batch
        ]
        collection.add(
            ids=ids,
            documents=bodies,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        print(f"已入库 {min(i + BATCH_SIZE, len(sections))}/{len(sections)}")

    print(f"完成，向量库保存于：{CHROMA_DIR}")


if __name__ == "__main__":
    main()
