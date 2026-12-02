# init_my_db.py
import sqlite3
import json

# 1. 连接或创建 C 同学需要的 app.db
conn = sqlite3.connect('app.db')
cursor = conn.cursor()

# 2. 建表（专门存你的 FAQ）
cursor.execute('''
    CREATE TABLE IF NOT EXISTS faq (
        id TEXT PRIMARY KEY,
        question TEXT,
        aliases TEXT,
        answer TEXT,
        source TEXT,
        image_url TEXT
    )
''')

# 3. 读取你的 faq.json
with open('knowledge/faq.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

# 4. 写进数据库
for item in data:
    # 考虑到你 JSON 里的键名可能是中文，这里做了兼容处理
    item_id = item.get("id") or item.get("序号") or ""
    question = item.get("question") or item.get("问题") or ""
    # 别名如果是字符串，转成列表再拼接，如果是列表直接拼
    aliases_raw = item.get("aliases") or item.get("别名（用户可能的问法）") or []
    aliases = " ".join(aliases_raw) if isinstance(aliases_raw, list) else str(aliases_raw)
    answer = item.get("answer") or item.get("答案（基于真实帖子的总结）") or ""
    source = item.get("source") or item.get("真实来源（平台 | 帖子标题）") or ""
    image_url = item.get("image_url") or item.get("配图链接") or ""

    # 把问题和答案拼在一起，变成一个大文本，方便向量化
    content_text = f"问题：{question}\n答案：{answer}"
    
    cursor.execute('''
        INSERT OR REPLACE INTO faq (id, question, aliases, answer, source, image_url) 
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (item_id, question, aliases, answer, source, image_url))

conn.commit()
conn.close()
print("✅ 你的 100 条数据已经成功存入 app.db 的 faq 表中！")