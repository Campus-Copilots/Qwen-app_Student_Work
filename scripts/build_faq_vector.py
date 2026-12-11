# build_faq_vector.py (全量提取 · 对齐真实表头版)
import os
import json
import time
import uuid
import dashscope
import chromadb
from dotenv import load_dotenv

load_dotenv()
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

# 🌟 核心修复：自动定位当前脚本所在的文件夹
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))

# 尝试 1：假设 faq.json 和 scripts 在同一级目录下的 knowledge 文件夹里
path_1 = os.path.join(os.path.dirname(CURRENT_DIR), "knowledge", "faq.json")
# 尝试 2：假设 faq.json 就在 scripts 目录里面
path_2 = os.path.join(CURRENT_DIR, "knowledge", "faq.json")

if os.path.exists(path_1):
    FAQ_PATH = path_1
elif os.path.exists(path_2):
    FAQ_PATH = path_2
else:
    # 如果都没找到，默认指向尝试1（方便排错）
    FAQ_PATH = path_1

# 数据库依然建在当前脚本同级目录
CHROMA_DIR = os.path.join(CURRENT_DIR, "chroma_db")

print(f"🔍 [调试] 脚本当前所在目录: {CURRENT_DIR}")
print(f"🔍 [调试] 正在尝试读取的 FAQ 路径: {FAQ_PATH}")
EMBEDDING_MODEL = "text-embedding-v4"     # v4 默认 1024 维；v3 也可用
BATCH_SIZE = 10                            # dashscope 单次上限 10 条
MAX_CHARS = 4000                           # 单条文本安全上限（v4 约 8192 token）
RETRY = 3


# ---------- 基础工具 ----------
def _clean(v):
    """统一清洗：None / NaN / 'nan' / 占位符 '—' 全部变空串。
    表里 26 条无配图的行填的是 '—'，不清洗会被当成图片 URL 存进 metadata。"""
    if v is None:
        return ""
    if isinstance(v, float) and v != v:      # NaN
        return ""
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat", "—", "-", "null") else s


def _aliases(raw):
    """别名列用中文分号/英文分号/顿号分隔，统一成空格。"""
    s = _clean(raw)
    for sep in ("；", ";", "、", "|"):
        s = s.replace(sep, " ")
    return " ".join(s.split())


def _to_meta(d):
    """chroma 的 metadata 只接受 str/int/float/bool，None 会直接抛异常。"""
    return {k: (v if isinstance(v, (str, int, float, bool)) else _clean(v))
            for k, v in d.items()}


def get_chroma_collection(name: str = "faq_collection"):
    client = chromadb.PersistentClient(path=CHROMA_DIR)
    return client.get_or_create_collection(name=name, metadata={"hnsw:space": "cosine"})


# ---------- 读数据 ----------
def load_faq_data(filepath):
    if not os.path.exists(filepath):
        print(f"❌ 找不到文件: {filepath}")
        return []
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):                  # 兼容 {"items": [...]} 结构
        data = data.get("items", [])

    parsed_data = []
    for item in data:
        # 1. 核心字段（键名 = 01 表真实表头，保留英文兜底）
        q_text = _clean(item.get("问题") or item.get("question"))
        a_text = _clean(item.get("答案（基于真实帖子的总结）")
                        or item.get("答案") or item.get("answer"))
        aliases_str = _aliases(item.get("别名（用户可能的问法）")
                               or item.get("别名") or item.get("aliases"))
        source_text = _clean(item.get("真实来源（平台｜帖子标题）")
                             or item.get("来源") or item.get("source"))
        img_url = _clean(item.get("配图链接") or item.get("图片") or item.get("image_url"))

        # 2. 增强回答细节的字段
        author_date = _clean(item.get("作者 / 日期"))
        original_link = _clean(item.get("原文链接"))
        excerpt = _clean(item.get("原文摘录（佐证）"))
        img_alt = _clean(item.get("图片说明"))
        verify = _clean(item.get("核实程度"))          # 已读原文 / 仅检索摘要

        if not q_text or not a_text:
            continue

        # 3. 拼接长上下文（原文摘录 + 出处一起喂给模型）
        parts = [f"问题：{q_text}"]
        if aliases_str:
            parts.append(f"别名：{aliases_str}")
        parts.append(f"答案：{a_text}")
        if source_text:
            parts.append(f"来源：{source_text}" + (f"（{author_date}）" if author_date else ""))
        if excerpt:
            parts.append(f"原文摘录：{excerpt}")
        content_text = "\n".join(parts)[:MAX_CHARS]

        parsed_data.append({
            "id": _clean(item.get("序号")) or _clean(item.get("id")) or uuid.uuid4().hex,
            "question": q_text,
            "text": content_text,
            "metadata": {
                "question": q_text,
                "aliases": aliases_str,
                "source": source_text,
                "author_date": author_date,
                "image_url": img_url,          # '—' 已被清洗成空串
                "image_alt": img_alt,
                "original_link": original_link,
                "verify": verify,              # 用于回答时标注可信度
            },
        })
    return parsed_data


# ---------- 向量化 ----------
def embed_batch(texts):
    """单批向量化，失败重试；按 text_index 排序防止错位。"""
    for attempt in range(RETRY):
        try:
            resp = dashscope.TextEmbedding.call(
                model=EMBEDDING_MODEL,
                input=texts,
                text_type="document",
            )
            if resp.status_code == 200:
                emb = sorted(resp.output["embeddings"], key=lambda e: e["text_index"])
                return [e["embedding"] for e in emb]
            print(f"  ⚠ API 返回 {resp.status_code}: {getattr(resp, 'message', resp)}")
        except Exception as e:
            print(f"  ⚠ 调用异常: {e}")
        time.sleep(2 * (attempt + 1))
    raise RuntimeError("向量化连续失败，已中止")


def main():
    collection = get_chroma_collection()
    print("📖 正在读取 faq.json ...")
    faq_rows = load_faq_data(FAQ_PATH)
    print(f"✅ 成功解析 {len(faq_rows)} 条数据。")
    if not faq_rows:
        return

    total = len(faq_rows)
    ok = 0
    print("🧠 正在调用千问大模型生成向量，请稍候...")

    # 逐批 upsert：中途失败也不会丢掉已完成的批次（原版是一次性 upsert，失败即全丢）
    for i in range(0, total, BATCH_SIZE):
        chunk = faq_rows[i:i + BATCH_SIZE]
        print(f"   -> 第 {i + 1} 到 {i + len(chunk)} 条 / 共 {total} 条")
        vectors = embed_batch([r["text"] for r in chunk])
        if len(vectors) != len(chunk):
            print(f"  ⚠ 向量数({len(vectors)}) 与文本数({len(chunk)}) 不一致，跳过该批")
            continue
        collection.upsert(
            ids=[r["id"] for r in chunk],
            embeddings=vectors,
            documents=[r["text"] for r in chunk],
            metadatas=[_to_meta(r["metadata"]) for r in chunk],
        )
        ok += len(chunk)
        time.sleep(0.5)

    print(f"🎉 完成：本次写入 {ok}/{total} 条，向量库当前共 {collection.count()} 条。")

    # 入库后自检：抽一条看字段是否干净
    sample = faq_rows[0]
    print("🔍 样例校验：", sample["id"],
          "| 图片:", sample["metadata"]["image_url"][:60] or "(空)",
          "| 核实:", sample["metadata"]["verify"] or "(空)")


if __name__ == "__main__":
    main()