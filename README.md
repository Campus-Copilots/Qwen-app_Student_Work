# LLM Assistant for University Student with Qwen API

## 🚀 本地部署指南 (How to Run)

如果你想在本地运行此项目，请按照以下步骤操作：

### 1. 克隆仓库
```bash
git clone https://github.com/Campus-Copilots/Qwen-app_Student_Work.git
cd Qwen-app_Student_Work
```

### 2. 安装依赖
建议使用虚拟环境运行。在终端中执行：
```bash
pip install -r requirements.txt
```

### 3. 配置 API Key (重要！)
由于安全原因，本项目未包含真实 API Key。请在 App 目录下新建一个名为 .env 的文件，并填入你自己的阿里云百炼 API Key：
```.env文件
DASHSCOPE_API_KEY=sk-你的真实API_KEY
```

### 4. 启动程序
在终端中运行主程序：
```bash
python App/main.py
```
# LLM Assistant for University Student with Qwen API

## 📖 项目简介
本项目基于千问大模型（Qwen API），为大学生打造专属的私人问答助手（主打大学生旅游规划与避坑）。

## 🚀 核心架构 (RAG)
本项目采用了企业级的 RAG（检索增强生成）架构：
1. **本地知识库**：包含 100 条精选的大学生旅游问答数据。
2. **向量检索**：使用 Qwen Embedding 模型与 ChromaDB，实现语义级精准匹配。
3. **大模型生成**：结合检索到的资料与系统提示词，输出带配图的精准回答。

## 📂 目录结构
* `App/`：后端 API 与前端界面主程序
* `src/`：核心检索模块 (`vector_retriever.py` 等)
* `knowledge/`：本地知识库数据 (`faq.json`)
* `build_faq_vector.py`：向量数据库一键生成脚本
* `requirements.txt`：环境依赖清单

## 🛠️ 快速开始
1. 安装依赖：`pip install -r requirements.txt`
2. 配置密钥：在根目录创建 `.env` 文件，填入 `DASHSCOPE_API_KEY=你的密钥`
3. 初始化向量库：`python build_faq_vector.py`
4. 启动应用：`python App/main.py`
