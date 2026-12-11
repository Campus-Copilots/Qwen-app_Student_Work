## 核心文件
*   `main.py`：程序主入口（包含 UI 界面、文件上传、打断生成逻辑）。
*   `llm_client.py`：调用千问 API，并处理 RAG 检索结果与提示词拼接。
*   `skills.py`：天气查询等辅助工具。

## 🚀 快速运行 (在项目根目录操作)

**⚠️ 前提**：必须先运行 `python build_vector_db.py` 生成好本地向量库！

# 使用前须知
- 在拉取代码之后，在终端输入`pip install -r requirements.txt`来保证运行顺利
- 在同目录下建立 “.env” 文件，输入自己申请到的Key即可，格式为：`sk-ws-...(后面为你的Key代码)`
