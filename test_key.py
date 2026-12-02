import os
import dashscope
from dotenv import load_dotenv

load_dotenv()

# 【加这一行！强制把 Key 塞给 dashscope】
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

print("正在读取 API Key...")
print("你的 Key 是:", os.getenv("DASHSCOPE_API_KEY"))

# 试着发一条最简单的请求给千问
try:
    resp = dashscope.TextEmbedding.call(
        model="text-embedding-v4",
        input=["测试一下API通不通"],
        text_type="query"
    )
    if resp.status_code == 200:
        print("✅ 大功告成！API 连上了！")
    else:
        print("❌ 连不上，报错信息：", resp)
except Exception as e:
    print("❌ 运行报错：", e)