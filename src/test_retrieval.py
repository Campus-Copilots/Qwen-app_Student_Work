# src/test_retrieval.py
import sys
import os

# 确保能找到 src 目录下的模块
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.retriever import search_knowledge

def run_tests():
    # 准备测试用例，这里模拟了真实的、不同风格的学生提问
    test_queries = [
        "我和室友想周末出去玩，预算只有三百，去哪比较好？",  # 1. 口语化长句
        "大学生特种兵旅游怎么规划路线？",                  # 2. 包含核心关键词
        "学生证门票半价吗？",                              # 3. 简短提问
        "酒店太贵了，有没有便宜的住宿推荐？",              # 4. 同义词替换（酒店->住宿）
        "旅游遇到黑车司机强制消费怎么办？",                # 5. 具体场景
        "今天食堂的饭好难吃啊",                            # 6. 知识库外的无关问题
        "Python里列表和字典怎么选？"                       # 7. 跨领域问题（测试会不会串台）
    ]

    print("🚀 开始测试知识库检索模块...\n")
    print("=" * 50)

    for i, query in enumerate(test_queries, 1):
        print(f"【测试 {i}】")
        print(f"❓ 用户提问: {query}")
        
        # 调用你的检索函数
        results = search_knowledge(query)
        
        if not results:
            print("⚠️ 结果: 未命中知识库（返回空）")
        else:
            print(f"✅ 结果: 命中了 {len(results)} 条资料")
            for j, doc in enumerate(results, 1):
                # 改成这样，代码会先找中文"问题"，找不到再找英文"question"
                print(f"   {j}. 匹配到: [{doc.get('问题', doc.get('question', '未知'))}]")
                # 顺便测试一下有没有把图片带出来
            if "image_url" in doc and doc["image_url"]:
                    print(f"      🖼️ 包含图片: {doc['image_url']}")
        
        print("-" * 50)

if __name__ == "__main__":
    run_tests()