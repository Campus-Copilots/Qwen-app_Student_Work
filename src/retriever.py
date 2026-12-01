import json
import os
import jieba
import re

def load_knowledge(filepath="knowledge/faq.json"):
    if not os.path.exists(filepath):
        print(f"❌ 找不到文件: {filepath}")
        return []
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)

def clean_text(text):
    if not text:
        return []
    text = str(text).lower()
    text = re.sub(r"[^\w\s\u4e00-\u9fa5]", "", text)
    stop_words = ["我", "的", "了", "啊", "呀", "是", "在", "有", "咋整", "怎么", "如何", "请问", "想问", "一下", "今天", "好", "选", "和", "去", "能", "不", "里", "个"]
    words = jieba.cut(text)
    return [w for w in words if w not in stop_words]

def calculate_score(user_query, item):
    # 【关键改动】适配你 JSON 里的中文键名
    q_text = item.get("问题", item.get("question", ""))
    aliases_raw = item.get("别名（用户可能的问法）", item.get("aliases", ""))
    
    # 你的别名是连在一起的长字符串（用分号隔开的），代码需要把它拆开
    if isinstance(aliases_raw, str):
        # 把中文分号和英文分号都替换成空格，方便分词
        aliases_text = aliases_raw.replace("；", " ").replace(";", " ")
    else:
        aliases_text = " ".join(aliases_raw)

    target_text = q_text + " " + aliases_text
    query_words = set(clean_text(user_query))
    target_words = set(clean_text(target_text))
    
    return len(query_words.intersection(target_words))

def search_knowledge(user_query, top_k=3, min_score=1): # 注意这里我先把 min_score 降到 1 测试
    knowledge_base = load_knowledge()
    results = []
    for item in knowledge_base:
        score = calculate_score(user_query, item)
        if score >= min_score:
            results.append((score, item))
    
    results.sort(key=lambda x: x[0], reverse=True)
    return [item for score, item in results[:top_k]]